"""Скачивание страниц Хабр Карьеры: только сеть, без кеша, базы и разбора.

`fetch_page` сам повторяет временные сбои и возвращает исход.
Что делать с исходом (кешировать, пропустить, остановить прогон),
решает вызывающий код.
"""

import logging
import random
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

logger = logging.getLogger(__name__)

_POLITE_PAUSE = (1.0, 2.0)  # случайная пауза перед запросом, с
_RETRY_DELAYS = (10.0, 30.0)  # пауза перед 1-м и 2-м повтором, с
_MAX_RETRY_AFTER = 120.0  # больше не ждём, даже если сайт просит


@dataclass(frozen=True, slots=True)
class Ok:
    """200: тело ответа как есть и charset из Content-Type (если указан)."""

    content: bytes
    charset: str | None


@dataclass(frozen=True, slots=True)
class NotFound:
    """404 / 410: вакансии нет (карта отстаёт — это нормальный исход)."""


@dataclass(frozen=True, slots=True)
class Failed:
    """Временный сбой (5xx, таймаут, обрыв), не прошедший после повторов."""

    reason: str


@dataclass(frozen=True, slots=True)
class Blocked:
    """Сайт нас не пускает: 401 / 403 или 429 после повторов. Прогон — стоп."""

    status: int


@dataclass(frozen=True, slots=True)
class Redirect:
    """3xx: редиректы не выполняем, смотрим, куда вели."""

    location: str | None


@dataclass(frozen=True, slots=True)
class Unexpected:
    """Прочие статусы (400, 451, …): пропуск без повторов."""

    status: int


type FetchOutcome = Ok | NotFound | Failed | Blocked | Redirect | Unexpected

_USER_AGENT = (
    "vacancy-radar/0.1 (learning project; +https://github.com/GrScode404/vacancy-radar)"
)
# connect 10 с, read 30 с; write и pool — те же 10 с (не важны для GET).
_TIMEOUT = httpx.Timeout(10.0, read=30.0)


def make_client(*, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """Клиент на весь прогон: честный User-Agent, таймауты, без редиректов.

    `transport` — для проверок без сети (`httpx.MockTransport`).
    """
    return httpx.Client(
        headers={"User-Agent": _USER_AGENT},
        timeout=_TIMEOUT,
        follow_redirects=False,
        transport=transport,
    )


@dataclass(frozen=True, slots=True)
class _Retry:
    """Временный сбой — попробовать ещё раз (наружу не выходит)."""

    reason: str
    status: int | None  # None — исключение сети, а не ответ
    retry_after: float | None  # секунды из Retry-After, если сайт прислал


def _parse_retry_after(value: str | None) -> float | None:
    """Retry-After → секунды. Формы: `120` или HTTP-дата; иначе None."""
    if value is None:
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        return float(value)
    try:
        moment = parsedate_to_datetime(value)
    except ValueError:
        return None
    if moment.tzinfo is None:  # дата с `-0000` разбирается без пояса
        moment = moment.replace(tzinfo=UTC)
    return max(0.0, (moment - datetime.now(UTC)).total_seconds())


def _classify(response: httpx.Response) -> FetchOutcome | _Retry:
    """Ответ → окончательный исход или «повторить». Без сети."""
    match response.status_code:
        case 200:
            return Ok(content=response.content, charset=response.charset_encoding)
        case 404 | 410:
            return NotFound()
        case 401 | 403:
            return Blocked(response.status_code)
        case status if status == 429 or status >= 500:
            return _Retry(
                reason=f"HTTP {status}",
                status=status,
                retry_after=_parse_retry_after(response.headers.get("Retry-After")),
            )
        case status if 300 <= status < 400:
            return Redirect(response.headers.get("Location"))
        case status:
            return Unexpected(status)


def _get(client: httpx.Client, url: str) -> FetchOutcome | _Retry:
    """Одна попытка: запрос → исход; сбой сети → «повторить»."""
    try:
        response = client.get(url)
    except httpx.TransportError as exc:
        return _Retry(
            reason=f"{type(exc).__name__}: {exc}", status=None, retry_after=None
        )
    return _classify(response)


def fetch_page(client: httpx.Client, url: str) -> FetchOutcome:
    """Скачать страницу: вежливая пауза, до 2 повторов при временных сбоях."""
    time.sleep(random.uniform(*_POLITE_PAUSE))
    step = _get(client, url)
    for delay in _RETRY_DELAYS:
        if not isinstance(step, _Retry):
            return step
        wait = delay
        if step.retry_after is not None:
            wait = min(step.retry_after, _MAX_RETRY_AFTER)
        logger.warning("%s: %s, повтор через %.0f с", url, step.reason, wait)
        time.sleep(wait)
        step = _get(client, url)
    if not isinstance(step, _Retry):
        return step
    if step.status == 429:
        return Blocked(429)
    return Failed(step.reason)
