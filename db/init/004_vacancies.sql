CREATE TABLE IF NOT EXISTS vacancies (
    raw_vacancy_id bigint PRIMARY KEY
        REFERENCES raw_vacancies (id) ON DELETE CASCADE,

    -- Итоговые поля (вариант C: title, company, зарплата из JSON-LD — кодом)
    title         text    NOT NULL,
    company       text,
    grade         text    CHECK (grade IN ('junior', 'middle', 'senior', 'lead', 'unknown')),
    stack         text[],
    salary_from   integer,
    salary_to     integer,
    currency      text,
    salary_source text    CHECK (salary_source IN ('json_ld', 'llm')),
    work_format   text    CHECK (work_format IN ('remote', 'hybrid', 'office', 'unknown')),
    location      text[],
    -- Сырой ответ модели и цена
    llm_answer    jsonb,                     -- Vacancy как есть, до нормализации
    error         text,                      -- repr исключения разбора
    thinking      text    NOT NULL,          -- '' без reasoning
    input_tokens  integer,
    output_tokens integer,
    seconds       real    NOT NULL,

    -- Версия: по ней видно, что строка устарела
    model         text    NOT NULL,
    prompt_sha256 text    NOT NULL,          -- полный хеш, 64 символа
    reasoning     boolean NOT NULL,
    raw_hash      text    NOT NULL,          -- raw_vacancies.hash на момент разбора
    extracted_at  timestamptz NOT NULL DEFAULT now(),

    -- Ровно одно из двух: ответ или ошибка
    CONSTRAINT vacancies_answer_xor_error
        CHECK ((llm_answer IS NULL) <> (error IS NULL)),
    -- Поля модели пусты только при ошибке
    CONSTRAINT vacancies_llm_fields_present
        CHECK (error IS NOT NULL
               OR (grade IS NOT NULL AND stack IS NOT NULL AND work_format IS NOT NULL)),
    -- Есть число зарплаты — есть и источник, и наоборот
    CONSTRAINT vacancies_salary_source
        CHECK ((salary_source IS NULL) = (salary_from IS NULL AND salary_to IS NULL))
);
