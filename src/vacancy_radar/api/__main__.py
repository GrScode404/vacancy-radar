"""Запуск: uv run --env-file .env python -m vacancy_radar.api"""

import uvicorn

from vacancy_radar.api.app import app
from vacancy_radar.log_config import setup_logging

if __name__ == "__main__":
    setup_logging()
    # log_config=None: uvicorn пишет через наши настройки, формат один
    uvicorn.run(app, host="127.0.0.1", port=8000, log_config=None)
