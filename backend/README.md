# TravelCore
Стек: FAST API,Pydantic,Starlette,SQL Alchemy
База данных: MS SQL Server (pyodbc)

Установка виртуального окружения:
python -m venv venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1

Сохранение зависимостей:
pip freeze > requirements.txt

Запуск:
fastapi dev --entrypoint app.main:app
uv run fastapi dev
uvicorn app.main:app --reload

Документация:
http://127.0.0.1:8000/docs — Swagger UI
http://127.0.0.1:8000/redoc — ReDoc
http://127.0.0.1:8000/openapi.json — «сырая» спецификация OpenAPI

Каталог туров и отелей:
- `GET /tours` и `GET /hotels` — фильтруемые и постраничные списки; доступны администратору и менеджеру.
- `GET /tours/{id}` и `GET /hotels/{id}` — получение записи по идентификатору.
- `POST`, `PUT` и `DELETE` доступны администраторам и менеджерам. Удаление отеля — мягкая деактивация (`is_active = false`).
- При создании и изменении страна должна существовать в `/countries`.
- Тур имеет неизменяемый после создания тип `hot` или `custom`: горячий тур задаёт квоту мест и `hot_until`, произвольный — владельца-клиента. Для этих типов обязательны `start_date` и `end_date`, конец не может быть раньше начала.
- `GET /tours` поддерживает фильтры `type`, `client_id`, `hot_only` и параметры `offset`/`limit`. `GET /tours/{id}` возвращает доступные места горячего тура; черновики места не занимают.
- `PUT /tours/{id}/legs` целиком заменяет упорядоченные остановки тура. Остановки должны укладываться в даты тура и идти без временного пересечения. Список нельзя менять, если у тура есть бронирование не в статусе `cancelled`.

Бронирования:
- `GET/POST /bookings`, `GET/PUT /bookings/{id}` — список, черновик и его разрешённое обновление.
- `POST /bookings/{id}/travelers`, `DELETE /bookings/{id}/travelers/{client_id}` — изменение состава путешественников.
- `GET /bookings/{id}/history`, `POST /bookings/{id}/suspend`, `/resume` и `/cancel` — история статусов и ограниченные сервером переходы.
- Создавать и изменять бронирования могут только авторизованные администраторы и менеджеры. Цена рассчитывается на сервере из актуальной цены тура и числа путешественников; в запросе нельзя задавать сумму или статус.
- Возобновление приостанавливается до интеграции доверенного визового процесса: API не считает визу одобренной автоматически. При изменении серверной цены ответ содержит `409` с прежней и новой суммой; продолжить можно только с подтверждением точной актуальной суммы.
- Произвольный тур может бронировать только его владелец. Горящий тур после `hot_until` недоступен; при добавлении путешественников выполняется мягкая проверка мест по бронированиям в статусах `awaiting_payment`, `confirmed` и `completed`. Это не резервирование и не жёсткая проверка при checkout.
- `POST /bookings/{id}/hotels` добавляет гостиничную позицию по серверной цене каталога; `DELETE /bookings/{id}/hotels/{item_id}` удаляет её. Обе операции доступны только для черновика, пересчитывают сумму и сохраняют действие в истории. Даты проживания должны входить в даты поездки, пересечения запрещены, а промежутки между заселениями возвращаются в `warnings`. Доступность отелей не резервируется и не проверяется.
- Если у тура заданы остановки, расхождение места отеля со страной/городом остановок, приходящихся на период проживания, добавляется в `warnings` и не блокирует бронирование. Без остановок сохраняется прежнее поведение.

Поиск авиаперелётов:
- `POST /flights/search` — поиск у `duffel`, `travelpayouts` или обоих провайдеров; доступен admin и manager.
- Пример тела запроса: `{"origin":"LHR","destination":"JFK","departure_date":"2030-01-15","adults":1,"provider":"all"}`. `provider` принимает `duffel`, `travelpayouts` или `all`; `limit` ограничивает общий список после объединения и сортировки.
- Тело запроса принимает аэропорты IATA `origin`/`destination`, `departure_date`, необязательную `return_date`, количество `adults`/`children`/`infants`, `cabin_class`, `currency`, `limit`, провайдера и фильтры `max_price`, `max_stops`, `max_duration_minutes`, `sort_by`. Пассажиров не более 9; младенцев не больше взрослых.
- Ответ содержит нормализованные предложения и отдельный статус каждого провайдера. `total_price` — сумма для всех пассажиров запроса у Duffel; Travelpayouts разрешён здесь только для одного взрослого и возвращает цену одного взрослого (`price_scope: single_adult`). Запросы с неподдерживаемым пассажирским составом или классом Travelpayouts отмечаются `unsupported_parameters`, а не отправляются как будто фильтр применён.
- Результаты Travelpayouts помечаются `is_cached: true` и снабжаются предупреждением: это ориентировочная кэшированная цена, не подтверждающая наличие и текущую стоимость. API может вернуть `actual: false`; такие предложения имеют `price_check_status: stale`. Для этого ответа API срок `expires_at` обычно отсутствует.
- Duffel возвращает цену и валюту самого предложения; передать ему валюту из параметра `currency` не удалось подтвердить по используемой операции поиска. Несовпадение явно указано в `warnings`. Конвертация валют не производится; цена сортируется группами валют. Для Travelpayouts запрашивается валюта из запроса.
- `POST /flights/offers/{provider}/{offer_id}/recheck` — сообщает, поддерживается ли безопасная проверка цены. Сейчас возвращается `unsupported` для обоих провайдеров: для Travelpayouts результаты кэшированные; безопасная отдельная операция перепроверки Duffel не реализована. Выполните новый поиск, чтобы получить актуальные предложения. Endpoint не создаёт бронирование или заказ.
- `GET /flights/providers` — сообщает, заданы ли переменные секретов, без раскрытия значений. Проверка не выполняет сетевую авторизацию у провайдера.
- Параметры перевозчика, класс и багаж отображаются только если данные присутствуют в ответе поставщика. Поиск не использует остановки `TourLeg`: в модели нет аэропортов или IATA-кодов, поэтому запрос требует явные IATA-коды. В ответе поиска возвращается краткоживущий (15 минут) `selection_token`, подписанный существующим `TRAVELCORE_JWT_SECRET_KEY`; он удостоверяет серверный снимок предложения, а не актуальность цены.
- Для включения интеграций задайте переменные окружения `DUFFEL_ACCESS_TOKEN` и/или `TRAVELPAYOUTS_TOKEN`. В репозитории нет `.env.example`; секреты не следует добавлять в код, тесты или логи. Проверенные ранее скрипты `tests/duffle_flights.py` и `tests/travelpayoputs_flights.py` очищены от встроенных токенов и используют эти же переменные. Если исходные значения были действующими, отзовите их и выпустите новые.
- Поиск реализован на Duffel `POST /air/offer_requests` (`Duffel-Version: v2`) и документированном Travelpayouts Data API `GET /v2/prices/latest`. Travelpayouts endpoint возвращает кешированные цены по месяцу и маршруту, а сервис отбирает запись с точной датой поездки; расписание, время, перевозчик или конкретная доступность могут отсутствовать. Endpoint документирует коды города/направления; предупреждение явно указывает, что точное соответствие кода аэропорта не подтверждено. Ориентиры документации: [Duffel Offer Requests](https://duffel.com/docs/api/offer-requests), [Travelpayouts Data API](https://travelpayouts.github.io/slate/).
- Внешние вызовы ограничены таймаутом и одной повторной попыткой при сетевой ошибке, HTTP 429 или 5xx. Ошибки авторизации, конфигурации и формата ответа не маскируются под отсутствие предложений. При частичном отказе успешные результаты другого провайдера сохраняются.
- Тесты поиска выполняются без реальных ключей и сетевых вызовов: `cd backend; .\venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests`.

Перелёты в бронировании:
- `POST /bookings/{id}/flights` добавляет подписанный снимок предложения из поиска в черновик. Пример тела: `{"selection_token":"<selection_token из /flights/search>"}`. Для подтверждения изменившейся цены отправьте новый токен повторного поиска с `"confirm_price_change":true`; сервер вернёт `409` и старую/новую цену до явного подтверждения. Запросы с ценой, валютой, сегментами или статусом в теле запрещены.
- `GET /bookings/{id}/flights` возвращает сохранённые снимки; полный список также находится в `GET /bookings/{id}`. `DELETE /bookings/{id}/flights/{item_id}` удаляет рейс из черновика. Добавление/удаление и подтверждение новой цены блокируют строку брони, пересчитывают итог и записывают событие в историю бронирования. Пока выбран перелёт, изменение путешественников, тура или дат поездки запрещено; сначала удалите перелёт и выберите его повторно после изменений.
- `BookingItem.flight_snapshot` сохраняет провайдера и ID предложения, маршрут, сегменты, перевозчика/номера рейсов, время получения, количество пассажиров, валюту, сумму и признаки кэша/актуальности. Идентификатор предложения не используется вместо снимка. Цена в `line_total` — полный `total_price` предложения; `quantity=1`, поэтому общая цена не умножается на пассажиров повторно. Для Duffel цена относится ко всему указанному в поиске составу, для Travelpayouts — к одному взрослому. Количество пассажиров должно совпасть с числом путешественников брони.
- Конвертации нет: валюта перелёта обязана совпадать с валютой брони, иначе операция возвращает `409`. В обычном режиме непроверенные предложения, включая `unsupported`, `not_checked` и `stale`, не допускаются к оплате. Для сквозных учебных проверок можно явно установить `TRAVELCORE_FLIGHTS_TEST_MODE=true`: сервер всё равно требует неповреждённый, подписанный `TRAVELCORE_JWT_SECRET_KEY` токен поиска, проверяет его срок действия, срок предложения, цену, валюту, количество пассажиров и состояние бронирования, но не вызывает внешний endpoint перепроверки цены. В сохранённом снимке выставляется `is_test=true`; это не означает, что цена или наличие подтверждены поставщиком. По умолчанию флаг выключен. Не включайте его для production/реальных продаж.
- Для локального сквозного сценария поиска рейса и его тестовой оплаты задайте оба флага `TRAVELCORE_FLIGHTS_TEST_MODE=true` и `TRAVELCORE_PAYMENTS_TEST_MODE=true` в окружении backend или его `.env` (при запуске из `backend`). Также требуются рабочий ключ подписи `TRAVELCORE_JWT_SECRET_KEY` и настроенный провайдер для самого поиска. Если любой тестовый флаг выключен, соответствующий этап будет отклонён; автоматического включения нет. Настоящие заказы и денежные переводы не выполняются.

Визовые дела и документы:
- `POST /visa-cases` создаёт дело для существующего `booking_traveler_id` и страны маршрута тура; один и тот же путешественник брони не может иметь два дела для одной страны. `GET /visa-cases` фильтрует по `booking_id`, `booking_traveler_id`, `country_id`, `status`, `offset` и `limit`; также доступны `GET/PATCH /visa-cases/{case_id}`.
- `PATCH` разрешает только `visa_required` (явное `true`/`false`) и `manager_comment`. Значение визового требования изначально `NULL`: система его не выводит автоматически. Переход из `not_started` к обработке документов требует, чтобы сотрудник сначала отметил, что виза нужна.
- `POST /visa-cases/{case_id}/status` принимает новый статус и необязательный комментарий. Переходы на сервере: `not_started → documents_required → documents_review → ready_to_submit → appointment_scheduled → submitted → under_review → approved|rejected`; `documents_review` также может вернуться в `documents_required`, `ready_to_submit` — перейти сразу в `submitted`. Из рабочих статусов разрешена отмена. `approved`, `rejected` и `cancelled` — конечные. История статусов, обновлений и действий с документами доступна через `GET /visa-cases/{case_id}/history`.
- `POST/GET /visa-cases/{case_id}/documents` — загрузка multipart-полей `document_type` и `upload`, список метаданных. `GET/DELETE /visa-cases/{case_id}/documents/{document_id}` — проверяемое скачивание/удаление. Допустимы PDF, JPEG и PNG с согласованными расширением, MIME и сигнатурой; максимальный размер — 10 MiB. В БД сохраняются только метаданные и случайный внутренний ключ. Документы выдаются только как attachment через авторизованный endpoint с `Cache-Control: private, no-store` и `X-Content-Type-Options: nosniff`.
- Локальное хранилище находится вне проекта в `~/.travelcore/visa-documents` (на Windows внутри профиля пользователя) либо в каталоге `TRAVELCORE_VISA_DOCUMENTS_DIR`. Каталог не обслуживается как статика; имена файлов случайные, исходное имя никогда не используется как путь. На POSIX выставляются права файла `0600` и каталога `0700`; Windows ACL отдельно не настраивается и должна ограничиваться правами учётной записи приложения.
- Содержимое не шифруется приложением и не проверяется антивирусом; изоляция зависит от хоста, ОС и прав учётной записи. Проверка сигнатуры — базовая проверка типа, а не антивирусная проверка или гарантия безопасности файла.
- Все visa endpoints требуют существующий `require_role("admin", "manager")`. В проекте нет разграничения по организации или персональному владельцу дела, поэтому менеджеры имеют общий доступ ко всем делам; обычные пользователи доступа не получают.
- При возобновлении `visa_pending` брони для каждого путешественника и каждой страны маршрута требуется дело с явным решением; `visa_required=false` не блокирует возобновление, а при `true` требуется статус `approved`. Незакрытые/отсутствующие решения блокируют возобновление. Переход на шаг оплаты блокируется только если существующее дело прямо отмечено как требующее визу и ещё не одобрено; одно лишь существование дела, отсутствие дела или неопределённое требование не считается автоматическим требованием визы. Отказ не отменяет бронь и не инициирует возврат.

Схема БД:
`app.main` вызывает `register_models()` и затем `Base.metadata.create_all()` при импорте приложения. Alembic и файлы миграций в проекте не настроены. `create_all()` создаёт отсутствующие таблицы, но не добавляет колонки и CHECK-ограничения к уже существующим таблицам. Вручную пересоздайте БД по вашей процедуре, чтобы применить новые поля и ограничения `tours` и создать таблицу `tour_legs`; сохраните/перенесите необходимые данные перед этим. Затем создайте БД штатной утилитой `python -m app.utils.create_database`. Эта утилита только создаёт БД, если она отсутствует; запуск против существующей БД не обновит схему. Разрушающие операции кодом не выполняются.

Для уже существующей `booking_items` нужно вручную применить `flight_snapshot NVARCHAR(MAX) NULL` и CHECK `ck_booking_items_flight_snapshot` (flight требует непустой снимок; tour/hotel обязаны иметь NULL). Сначала проверьте существующие `item_type='flight'`: CHECK нельзя добавлять, пока старые строки не удовлетворяют ему. Не запускайте `create_all()` как замену ALTER для обновления таблицы. Для чистой БД поле и ограничение создаются из ORM-модели.

Визовый модуль добавляет только новые таблицы и не требует ALTER для существующих таблиц. `register_models()` включает их в текущий `Base.metadata`; существующий вызов `create_all()` создаст отсутствующие таблицы при запуске приложения. Для контролируемого ручного применения вместо автосоздания можно выполнить приведённый ниже DDL, предварительно проверив отсутствие этих таблиц и индексов; выполнить после наличия `booking_travelers`, `countries` и `users`. Команды `CREATE` не изменяют существующие строки или таблицы. Рабочая БД этой задачей не изменялась:

```sql
CREATE TABLE visa_cases (
    id INT IDENTITY NOT NULL PRIMARY KEY,
    booking_traveler_id INT NOT NULL,
    country_id INT NOT NULL,
    status VARCHAR(30) NOT NULL,
    visa_required BIT NULL,
    manager_comment NVARCHAR(MAX) NULL,
    created_by_user_id INT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT ck_visa_cases_status CHECK (
        status IN ('not_started', 'documents_required', 'documents_review',
        'ready_to_submit', 'appointment_scheduled', 'submitted', 'under_review',
        'approved', 'rejected', 'cancelled')
    ),
    CONSTRAINT uq_visa_cases_traveler_country
        UNIQUE (booking_traveler_id, country_id),
    CONSTRAINT fk_visa_cases_booking_traveler
        FOREIGN KEY (booking_traveler_id) REFERENCES booking_travelers(id),
    CONSTRAINT fk_visa_cases_country
        FOREIGN KEY (country_id) REFERENCES countries(id),
    CONSTRAINT fk_visa_cases_created_by
        FOREIGN KEY (created_by_user_id) REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX ix_visa_cases_booking_traveler_id
    ON visa_cases(booking_traveler_id);
CREATE INDEX ix_visa_cases_country_id ON visa_cases(country_id);
CREATE INDEX ix_visa_cases_status ON visa_cases(status);

CREATE TABLE visa_documents (
    id INT IDENTITY NOT NULL PRIMARY KEY,
    visa_case_id INT NOT NULL,
    document_type VARCHAR(30) NOT NULL,
    original_filename NVARCHAR(255) NOT NULL,
    storage_key VARCHAR(64) NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    size_bytes INT NOT NULL,
    uploaded_at DATETIME NOT NULL,
    uploaded_by_user_id INT NULL,
    CONSTRAINT ck_visa_documents_size_positive CHECK (size_bytes > 0),
    CONSTRAINT ck_visa_documents_type CHECK (
        document_type IN ('passport', 'photo', 'application', 'financial',
        'itinerary', 'other')
    ),
    CONSTRAINT uq_visa_documents_storage_key UNIQUE (storage_key),
    CONSTRAINT fk_visa_documents_case
        FOREIGN KEY (visa_case_id) REFERENCES visa_cases(id),
    CONSTRAINT fk_visa_documents_uploaded_by
        FOREIGN KEY (uploaded_by_user_id) REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX ix_visa_documents_visa_case_id ON visa_documents(visa_case_id);

CREATE TABLE visa_case_history (
    id INT IDENTITY NOT NULL PRIMARY KEY,
    visa_case_id INT NOT NULL,
    old_status VARCHAR(30) NULL,
    new_status VARCHAR(30) NULL,
    action VARCHAR(40) NOT NULL,
    user_id INT NULL,
    changed_at DATETIME NOT NULL,
    comment NVARCHAR(MAX) NULL,
    CONSTRAINT ck_visa_history_old_status CHECK (
        old_status IS NULL OR old_status IN ('not_started', 'documents_required',
        'documents_review', 'ready_to_submit', 'appointment_scheduled',
        'submitted', 'under_review', 'approved', 'rejected', 'cancelled')
    ),
    CONSTRAINT ck_visa_history_new_status CHECK (
        new_status IS NULL OR new_status IN ('not_started', 'documents_required',
        'documents_review', 'ready_to_submit', 'appointment_scheduled',
        'submitted', 'under_review', 'approved', 'rejected', 'cancelled')
    ),
    CONSTRAINT fk_visa_case_history_case
        FOREIGN KEY (visa_case_id) REFERENCES visa_cases(id),
    CONSTRAINT fk_visa_case_history_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX ix_visa_case_history_visa_case_id
    ON visa_case_history(visa_case_id);
```

`create_all()` создаёт отсутствующие таблицы, но не обновляет их, если существуют. Новая схема не требует изменений существующих booking tables.

Тесты выполняются без реальных ключей и сетевых вызовов; SQL Server не подключается. Реальные заказы авиапровайдерам и платежи не выполняются.

Тестовые платежи:
- `POST /bookings/{booking_id}/payments` создаёт или возвращает идемпотентную попытку только при включённом тестовом режиме; тело принимает только необязательный `idempotency_key`. Сумма и валюта читаются с сервера, а booking должен быть в статусе `draft` на шаге `payment`.
- `GET /bookings/{booking_id}/payments` и `GET /payments/{payment_id}` возвращают попытки. `POST /payments/{payment_id}/expire` помечает истёкшую попытку и повторный вызов безопасен.
- `POST /payments/{payment_id}/test-result` принимает `{"event_id":"demo-1","outcome":"succeeded"}` или `{"event_id":"demo-2","outcome":"failed","reason":"declined"}`. Результат симуляции доступен только при `TRAVELCORE_PAYMENTS_TEST_MODE=true`; значение по умолчанию — `false`. Это исключительно тестовый endpoint: он не связывается с платёжными системами и не выполняет списания.
- Успех переводит бронь в `confirmed` только при неизменившейся серверной цене, допустимом статусе брони, пройденном визовом условии и допустимом состоянии каждого рейса. Обычный режим требует проверенный снимок рейса; тестовый режим допускает только подписанный снимок с `is_test=true`, если `TRAVELCORE_FLIGHTS_TEST_MODE=true`. При позднем успехе или изменении цены платёж помечается `requires_manual_review`, бронь автоматически не подтверждается. Цена на бронировании всегда охватывает всех путешественников ровно один раз; суммы в разных валютах запрещены, конвертации нет.
- Повторное использование того же `event_id` идемпотентно; на одну бронь допускается только одна `pending` попытка. Операции блокируют строку брони/платежа через SQL Server `UPDLOCK, ROWLOCK`, сохраняют статус брони и запись истории в одной транзакции.
- Доступ admin/manager. Тестовый результат нельзя трактовать как подтверждение реального расчёта или оплаты.

Для уже существующей БД нужно вручную создать новые таблицы `payments` и `payment_webhook_events` вместе с ограничениями/индексами ниже; `create_all()` не обновляет существующие таблицы. Изменений существующих таблиц для этого этапа нет. Не выполняйте DDL в рабочей БД без согласования:

```sql
CREATE TABLE payments (
    id INT IDENTITY NOT NULL PRIMARY KEY,
    booking_id INT NOT NULL,
    public_id VARCHAR(36) NOT NULL,
    idempotency_key VARCHAR(128) NULL,
    amount NUMERIC(12, 2) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    status VARCHAR(30) NOT NULL,
    is_test BIT NOT NULL,
    requires_manual_review BIT NOT NULL,
    test_operation_id VARCHAR(36) NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    expires_at DATETIME NOT NULL,
    completed_at DATETIME NULL,
    CONSTRAINT ck_payments_status CHECK (status IN (
        'pending', 'succeeded', 'failed', 'expired', 'cancelled',
        'refund_pending', 'refunded', 'partially_refunded'
    )),
    CONSTRAINT ck_payments_amount_positive CHECK (amount > 0),
    CONSTRAINT uq_payments_public_id UNIQUE (public_id),
    CONSTRAINT fk_payments_booking_id FOREIGN KEY (booking_id) REFERENCES bookings(id),
    CONSTRAINT uq_payments_test_operation_id UNIQUE (test_operation_id)
);
CREATE INDEX ix_payments_booking_id ON payments(booking_id);
CREATE INDEX ix_payments_status ON payments(status);
CREATE UNIQUE INDEX uq_payments_pending_booking ON payments(booking_id)
    WHERE status = 'pending';
CREATE UNIQUE INDEX uq_payments_booking_idempotency_key
    ON payments(booking_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE TABLE payment_webhook_events (
    id INT IDENTITY NOT NULL PRIMARY KEY,
    source VARCHAR(30) NOT NULL,
    source_event_id VARCHAR(128) NOT NULL,
    event_type VARCHAR(40) NOT NULL,
    payment_id INT NOT NULL,
    received_at DATETIME NOT NULL,
    processing_result VARCHAR(40) NOT NULL,
    safe_metadata NVARCHAR(1000) NULL,
    CONSTRAINT uq_payment_events_source_event UNIQUE (source, source_event_id),
    CONSTRAINT ck_payment_events_result CHECK (processing_result IN (
        'processed', 'duplicate', 'late_success_manual_review', 'rejected'
    )),
    CONSTRAINT fk_payment_webhook_events_payment_id
        FOREIGN KEY (payment_id) REFERENCES payments(id)
);
CREATE INDEX ix_payment_webhook_events_payment_id
    ON payment_webhook_events(payment_id);
```

Отмена бронирований и внутренний учёт возвратов:
- `POST /bookings/{booking_id}/cancel` принимает необязательный `{"reason":"Customer request"}`. Отменить можно `draft`, `visa_pending`, `awaiting_payment` без незавершённой попытки оплаты и `confirmed`. `completed` и `expired` не отменяются. Уже отменённая бронь с записью отмены возвращается повторно без дополнительных изменений.
- Отмена конфликтует с платежом `pending`, платежом `requires_manual_review`, возвратными статусами платежа и успешным платежом, несогласованным со статусом брони. Подтверждённую оплаченную бронь можно отменить, но автоматический возврат не создаётся. Успешная оплата без применимого правила помечает отмену как требующую отдельной проверки менеджером.
- `GET /bookings/{booking_id}/cancellation` возвращает запись отмены, исходный статус, правило (если оно применено), инициатора и признак необходимости ручной проверки.
- `POST /payments/{payment_id}/refunds` принимает только `idempotency_key` и необязательную причину, никогда сумму. Операция создаётся после отмены брони и успешного платежа. Сумма рассчитывается сервером из платежа и применимого правила. Без правила сумма — лишь верхняя граница-кандидат, `requires_manual_review=true`; она не является обещанным или гарантированным возвратом и требует решения менеджера.
- `GET /payments/{payment_id}/refunds` и `GET /refunds/{refund_id}` возвращают учётные операции. `POST /refunds/{refund_id}/decision` принимает `{"decision":"approve","reason":"...","approved_amount":"100.00"}` либо `{"decision":"reject","reason":"..."}`. `approved_amount` требуется только при ручной проверке без правила; это явное решение менеджера, проверяемое сервером против верхней границы оплаченной суммы, а не расчёт из пользовательского запроса. Для суммы, вычисленной правилом, поле запрещено. После одобрения `POST /refunds/{refund_id}/record` переводит операцию в `recorded` — это только внутренняя бухгалтерская запись, не перевод денег. Ответ явно содержит `actual_transfer_performed: false`.
- Поддерживается не более одной операции возврата на успешный платёж. Сумма операции может быть частичной: её вычисляет правило или явно выбирает менеджер в ручном решении. Последующие дополнительные возвраты/частичные транши по тому же платежу не поддерживаются. Уникальный `payment_id` не даёт вернуть одну оплату повторно; `idempotency_key` обеспечивает воспроизведение того же запроса. Удержание вычисляется один раз для фиксированного правила, распределяясь по платежам по возрастанию ID. Смешанные валюты и удержание сверх суммы оплаченных платежей отклоняются.
- `CancellationRule` не имеет предустановленных коммерческих значений. Правило привязывается ровно к брони или туру, ограничивается календарными датами и/или числом дней до отправления и задаёт разрешение на отмену и удержание в процентах либо фиксированной сумме/валюте. Правила вводятся только после подтверждения реальных условий; при отсутствии правила автоматическая гарантия/оценка суммы возврата не выдаётся, решение менеджера обязательно.
- Изменение брони и платежных операций использует транзакции и SQL Server `UPDLOCK, ROWLOCK` в порядке блокировки «бронь → платежи → возврат». Запись отмены, статус брони и история статуса сохраняются атомарно. Операция возврата хранит пользователя, причину, решение, временные метки и признак внутреннего учёта.

Для существующей БД нужно вручную создать таблицы `cancellation_rules`, `booking_cancellations` и `payment_refunds` (платёжные таблицы `payments` и `payment_webhook_events` описаны выше). `create_all()` создаст их только в новой/пустой схеме и не обновит существующую. Никакой DDL не запускается приложением в рабочей БД:

```sql
CREATE TABLE cancellation_rules (
    id INT IDENTITY NOT NULL PRIMARY KEY,
    booking_id INT NULL,
    tour_id INT NULL,
    valid_from DATE NULL,
    valid_until DATE NULL,
    days_before_departure_min INT NULL,
    days_before_departure_max INT NULL,
    is_cancellation_allowed BIT NOT NULL,
    retention_percent NUMERIC(5, 2) NULL,
    fixed_retention_amount NUMERIC(12, 2) NULL,
    fixed_currency VARCHAR(3) NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT ck_cancellation_rules_single_target CHECK (
        (booking_id IS NOT NULL AND tour_id IS NULL) OR
        (booking_id IS NULL AND tour_id IS NOT NULL)
    ),
    CONSTRAINT ck_cancellation_rules_validity_dates CHECK (
        valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from
    ),
    CONSTRAINT ck_cancellation_rules_min_days CHECK (
        days_before_departure_min IS NULL OR days_before_departure_min >= 0
    ),
    CONSTRAINT ck_cancellation_rules_max_days CHECK (
        days_before_departure_max IS NULL OR days_before_departure_max >= 0
    ),
    CONSTRAINT ck_cancellation_rules_days_order CHECK (
        days_before_departure_max IS NULL OR days_before_departure_min IS NULL OR
        days_before_departure_max >= days_before_departure_min
    ),
    CONSTRAINT ck_cancellation_rules_retention_percent CHECK (
        retention_percent IS NULL OR retention_percent BETWEEN 0 AND 100
    ),
    CONSTRAINT ck_cancellation_rules_retention_amount CHECK (
        fixed_retention_amount IS NULL OR fixed_retention_amount >= 0
    ),
    CONSTRAINT ck_cancellation_rules_single_retention CHECK (
        retention_percent IS NULL OR fixed_retention_amount IS NULL
    ),
    CONSTRAINT ck_cancellation_rules_fixed_currency CHECK (
        (fixed_retention_amount IS NULL AND fixed_currency IS NULL) OR
        (fixed_retention_amount IS NOT NULL AND fixed_currency IS NOT NULL)
    ),
    CONSTRAINT fk_cancellation_rules_booking_id
        FOREIGN KEY (booking_id) REFERENCES bookings(id),
    CONSTRAINT fk_cancellation_rules_tour_id
        FOREIGN KEY (tour_id) REFERENCES tours(id)
);
CREATE INDEX ix_cancellation_rules_booking_id ON cancellation_rules(booking_id);
CREATE INDEX ix_cancellation_rules_tour_id ON cancellation_rules(tour_id);

CREATE TABLE booking_cancellations (
    id INT IDENTITY NOT NULL PRIMARY KEY,
    booking_id INT NOT NULL,
    original_status VARCHAR(30) NOT NULL,
    reason NVARCHAR(2000) NULL,
    requested_by_user_id INT NULL,
    cancellation_rule_id INT NULL,
    refund_requires_manual_review BIT NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT uq_booking_cancellations_booking UNIQUE (booking_id),
    CONSTRAINT fk_booking_cancellations_booking_id
        FOREIGN KEY (booking_id) REFERENCES bookings(id),
    CONSTRAINT fk_booking_cancellations_user_id
        FOREIGN KEY (requested_by_user_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_booking_cancellations_rule_id
        FOREIGN KEY (cancellation_rule_id) REFERENCES cancellation_rules(id)
);
CREATE INDEX ix_booking_cancellations_booking_id ON booking_cancellations(booking_id);

CREATE TABLE payment_refunds (
    id INT IDENTITY NOT NULL PRIMARY KEY,
    payment_id INT NOT NULL,
    booking_id INT NOT NULL,
    cancellation_id INT NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    amount NUMERIC(12, 2) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    status VARCHAR(20) NOT NULL,
    reason NVARCHAR(1000) NULL,
    is_internal_record BIT NOT NULL,
    requires_manual_review BIT NOT NULL,
    created_by_user_id INT NULL,
    decided_by_user_id INT NULL,
    recorded_by_user_id INT NULL,
    decision_reason NVARCHAR(1000) NULL,
    created_at DATETIME NOT NULL,
    decided_at DATETIME NULL,
    completed_at DATETIME NULL,
    CONSTRAINT ck_payment_refunds_status CHECK (
        status IN ('pending', 'approved', 'rejected', 'recorded', 'cancelled')
    ),
    CONSTRAINT ck_payment_refunds_amount_positive CHECK (amount > 0),
    CONSTRAINT uq_payment_refunds_payment UNIQUE (payment_id),
    CONSTRAINT uq_payment_refunds_payment_idempotency
        UNIQUE (payment_id, idempotency_key),
    CONSTRAINT fk_payment_refunds_payment_id
        FOREIGN KEY (payment_id) REFERENCES payments(id),
    CONSTRAINT fk_payment_refunds_booking_id
        FOREIGN KEY (booking_id) REFERENCES bookings(id),
    CONSTRAINT fk_payment_refunds_cancellation_id
        FOREIGN KEY (cancellation_id) REFERENCES booking_cancellations(id),
    CONSTRAINT fk_payment_refunds_created_by
        FOREIGN KEY (created_by_user_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_payment_refunds_decided_by
        FOREIGN KEY (decided_by_user_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_payment_refunds_recorded_by
        FOREIGN KEY (recorded_by_user_id) REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX ix_payment_refunds_payment_id ON payment_refunds(payment_id);
CREATE INDEX ix_payment_refunds_booking_id ON payment_refunds(booking_id);
CREATE INDEX ix_payment_refunds_cancellation_id ON payment_refunds(cancellation_id);
CREATE INDEX ix_payment_refunds_status ON payment_refunds(status);
```

Очистка кэша:
Get-ChildItem -Recurse -Filter "__pycache__" | Remove-Item -Recurse -Force

Создание базы:
python -m app.utils.create_database
