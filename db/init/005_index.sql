-- Этап 3: индекс для поиска.
-- vacancy_groups — вакансии, склеенные по телу (правила D2), источник истины;
-- chunks_whole / chunks_sections — два варианта индекса (A и B2b), по таблице
-- на вариант (Т2), в формате, который понимает PGVectorStore;
-- index_state — отпечатки проиндексированных групп (Р1).

-- Группы: одна строка = одна вакансия после склейки копий.
-- Заполняет код на Python (normalize_stack, WARNING при конфликте полей).
-- Обновлять только upsert'ом: DELETE каскадом снесёт чанки и отпечатки группы.
CREATE TABLE IF NOT EXISTS vacancy_groups (
    group_key       text    PRIMARY KEY,     -- sha256 тела (body_hash)

    -- Копии: у каждой свой город и ссылка; порядок в массивах общий
    raw_vacancy_ids bigint[] NOT NULL,       -- raw_vacancies.id
    urls            text[]   NOT NULL,

    -- Поля группы, свёрнутые по правилам D2
    title           text    NOT NULL,
    company         text,
    grade           text    CHECK (grade IN ('junior', 'middle', 'senior', 'lead', 'unknown')),
    work_format     text    CHECK (work_format IN ('remote', 'hybrid', 'office', 'unknown')),
    stack           text[],
    salary_from     integer,
    salary_to       integer,
    currency        text,
    location        text[],                  -- объединение городов копий
    published_at    date,                    -- max по копиям

    CONSTRAINT vacancy_groups_key_format
        CHECK (group_key ~ '^[0-9a-f]{64}$'),
    CONSTRAINT vacancy_groups_has_copies
        CHECK (cardinality(raw_vacancy_ids) >= 1),
    CONSTRAINT vacancy_groups_urls_match_ids
        CHECK (cardinality(urls) = cardinality(raw_vacancy_ids))
);

-- Вариант A: одна группа = один чанк (section = 'whole').
-- Колонки — как у chunks_sections; при подключении PGVectorStore указать
-- id_column='id', content_column='content', embedding_column='embedding',
-- metadata_json_column='metadata' и metadata_columns (всё остальное).
CREATE TABLE IF NOT EXISTS chunks_whole (
    id              text    PRIMARY KEY,     -- '<group_key>:<chunk_index>'
    content         text    NOT NULL,        -- Ш1: должность + компания + текст
    embedding       vector(1024) NOT NULL,   -- bge-m3-8k
    metadata        jsonb   NOT NULL DEFAULT '{}',  -- ключи без своей колонки; ждём '{}'

    group_key       text    NOT NULL
        REFERENCES vacancy_groups (group_key) ON DELETE CASCADE,
    section         text    NOT NULL,
    chunk_index     integer NOT NULL,

    -- Копия полей группы (М1) — для фильтров одним запросом к чанкам
    raw_vacancy_ids bigint[] NOT NULL,
    urls            text[]   NOT NULL,
    title           text    NOT NULL,
    company         text,
    grade           text,
    work_format     text,
    stack           text[],
    salary_from     integer,
    salary_to       integer,
    currency        text,
    location        text[],
    published_at    date,

    CONSTRAINT chunks_whole_id_format
        CHECK (id = group_key || ':' || chunk_index),
    CONSTRAINT chunks_whole_one_chunk
        CHECK (section = 'whole' AND chunk_index = 0),
    -- Заодно индекс по group_key: для delete(filter) и каскада
    CONSTRAINT chunks_whole_group_chunk_key
        UNIQUE (group_key, chunk_index)
);

-- Вариант B2b: смысловые разделы по словарю заголовков.
CREATE TABLE IF NOT EXISTS chunks_sections (
    id              text    PRIMARY KEY,
    content         text    NOT NULL,
    embedding       vector(1024) NOT NULL,
    metadata        jsonb   NOT NULL DEFAULT '{}',

    group_key       text    NOT NULL
        REFERENCES vacancy_groups (group_key) ON DELETE CASCADE,
    section         text    NOT NULL,
    chunk_index     integer NOT NULL,

    raw_vacancy_ids bigint[] NOT NULL,
    urls            text[]   NOT NULL,
    title           text    NOT NULL,
    company         text,
    grade           text,
    work_format     text,
    stack           text[],
    salary_from     integer,
    salary_to       integer,
    currency        text,
    location        text[],
    published_at    date,

    CONSTRAINT chunks_sections_id_format
        CHECK (id = group_key || ':' || chunk_index),
    CONSTRAINT chunks_sections_section
        CHECK (section IN ('duties', 'requirements', 'nice_to_have', 'conditions',
                           'intro', 'other', 'whole')),
    CONSTRAINT chunks_sections_chunk_index
        CHECK (chunk_index >= 0),
    CONSTRAINT chunks_sections_group_chunk_key
        UNIQUE (group_key, chunk_index)
);

-- Отпечатки (Р1): строка есть = чанки группы в этом индексе записаны полностью.
-- Порядок для группы: удалить чанки → записать новые → записать отпечаток.
CREATE TABLE IF NOT EXISTS index_state (
    index_name  text NOT NULL CHECK (index_name IN ('whole', 'sections')),
    group_key   text NOT NULL
        REFERENCES vacancy_groups (group_key) ON DELETE CASCADE,
    fingerprint text NOT NULL,               -- sha256 текстов и метаданных чанков + модель
    indexed_at  timestamptz NOT NULL DEFAULT now(),

    PRIMARY KEY (index_name, group_key)
);
