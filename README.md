# 🚚 «Ехали!» — MAX-бот для канала грузов и транспорта

Бот принимает заявки груза и транспорта из личных диалогов, разбирает свободный текст через DeepSeek, показывает preview и публикует оформленный пост в канал MAX.

Основной цикл:

```text
Пост в канале
  → кнопка «Опубликовать заявку»
  → личный диалог с ботом
  → AI-разбор и preview
  → подтверждение
  → durable outbox
  → публикация в канал
```

Продукт работает в режиме **channel-first**. Калькулятор маржи, проверка ИНН, сбор ТТН, налоговые режимы и подписки удалены из активного продукта.

---

## Возможности

- Заявки груза и транспорта свободным текстом.
- Несколько позиций в одном объявлении.
- Для каждой позиции: расстояние, ставка, общая стоимость и ₽/км.
- Догруз, тип кузова, погрузка/выгрузка, документы, оплата, габариты.
- Нормализация городов и сокращений, включая `Н.Бестях → Нижний Бестях` и `Збк → Забайкальск`.
- Области и республики сохраняются рядом с городами: `Вятские Поляны (Кировская область)`.
- Габариты груза отличаются от габаритов машины; размеры вида `5.9×2.2×2.2` не принимаются за дату.
- Защита от подмены явно указанного города другим: маршрут сверяется с исходным текстом.
- Маскирование телефона перед отправкой в DeepSeek.
- Preview с кнопками «Опубликовать в канал» и «Написать заново».
- Админские посты: текст, фото и текст с фото.
- Фото в заявках: durable staging, preview и публикация в канал.
- «Мои заявки»: просмотр, редактирование и удаление черновиков.
- Редактирование и удаление опубликованных постов через outbox с подтверждением.
- Durable inbox и revision FSM: старые callback-кнопки не меняют новый сценарий.
- Durable publication outbox: повторный клик и replay не создают дубль поста.
- Безопасная загрузка медиа, лимиты body/text/media и redaction логов.

---

## Роли

| Роль | Возможности |
|---|---|
| Обычный пользователь | Создать и опубликовать свою заявку через кнопку под постом в канале |
| Полный админ бота | Всё выше + главное меню заявок и `/admin` |
| Админ канала | Публикация произвольных постов в канал, без полной админки |

Полный админ задаётся `ADMIN_USER_ID`. Админы канала синхронизируются через MAX API и кэшируются в PostgreSQL.

---

## Архитектура

```mermaid
flowchart LR
    User[Пользователь] -->|сообщения и callbacks| MAX[MAX Bot API]
    Admin[Админ] -->|посты и фото| MAX
    MAX -->|POST /webhook| API[FastAPI]
    API -->|быстрый ответ 200| MAX
    API -->|INSERT| Inbox[(inbox_updates)]
    Worker[Worker] -->|claim SKIP LOCKED| Inbox
    Worker -->|FSM и сценарии| Handlers[handlers.py]
    Handlers -->|AI-разбор| LLM[DeepSeek]
    Handlers -->|preview| User
    Handlers -->|publication intent| Outbox[(channel_publication_outbox)]
    Worker -->|claim publication| Outbox
    Worker -->|POST /messages| MAX
    Worker -->|аудит и статусы| DB[(PostgreSQL 16)]
    Handlers --> DB
```

### Почему два контура

- **Inbox** гарантирует, что webhook не потеряется и не будет обработан дважды.
- **Outbox** гарантирует, что логическая публикация имеет одну durable-запись до вызова MAX.
- `uncertain` означает «MAX мог принять пост»; автоматическая повторная отправка запрещена.

---

## Стек

- Python 3.12, FastAPI, Uvicorn.
- PostgreSQL 16, `asyncpg`, Alembic.
- `httpx` — MAX API, DeepSeek, DaData, OSRM.
- Pillow — проверка и нормализация админских изображений.
- Caddy — HTTPS, body limit и маршрутизация.
- Docker Compose — `db`, `bot`, `worker`, `caddy`; `migrate` запускается отдельно.
- Ruff, mypy и GitHub Actions CI.
- Prometheus + Alertmanager; приватные metrics endpoints bot/worker/Caddy/PostgreSQL.

---

## Структура проекта

```text
exali54/
├── docker-compose.yml
├── Caddyfile
├── README.md
├── PLAN.md
├── .env.example
├── .github/workflows/ci.yml
└── app/
    ├── main.py
    ├── worker.py
    ├── worker_health.py
    ├── outbox_cli.py
    ├── config.py
    ├── db.py
    ├── logging_safe.py
    ├── webhook_security.py
    ├── alembic.ini
    ├── migrations/
    │   └── versions/
    ├── prompts/channel_request_parser.txt
    ├── data/ru_cities.json
    ├── bot/
    │   ├── handlers.py
    │   ├── parsing/updates.py
    │   ├── transport/
    │   │   ├── client.py
    │   │   ├── documents.py
    │   │   └── errors.py
    │   └── ui/keyboards.py
    ├── services/
    │   ├── admin.py
    │   ├── media.py
    │   ├── distance.py
    │   ├── cities_dict.py
    │   ├── states.py
    │   ├── users.py
    │   ├── rate_limit.py
    │   └── channel/
    │       ├── request_parser.py
    │       ├── request_flow.py
    │       ├── item_parser.py
    │       ├── segmentation.py
    │       ├── validation.py
    │       ├── numbers.py
    │       ├── metrics.py
    │       ├── formatter.py
    │       ├── publisher.py
    │       ├── store.py
    │       ├── admins.py
    │       ├── outbox.py
    │       ├── outbox_enqueue.py
    │       ├── outbox_store.py
    │       ├── outbox_transitions.py
    │       ├── outbox_completion.py
    │       └── outbox_notifications.py
    └── tests/test_webhook.py
```

---

## Быстрый старт

### 1. Подготовка `.env`

```bash
cp .env.example .env
```

Заполни обязательные значения:

- `POSTGRES_PASSWORD`;
- `DATABASE_URL`;
- `MAX_BOT_TOKEN`;
- `MAX_WEBHOOK_URL`;
- `MAX_WEBHOOK_SECRET` длиной не менее 32 символов.

Секрет можно сгенерировать так:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 2. Миграции и запуск

```bash
docker compose --profile tools run --rm --build migrate
docker compose up -d --build
```

`bot` и `worker` не выполняют DDL при старте. Схема применяется только Alembic.

### 3. Обновление сервера

```bash
cd ~/exali54 && git pull && docker compose --profile tools run --rm --build migrate && docker compose up -d --build && docker compose ps && docker compose run --rm --no-deps bot alembic current
```

Текущая head-ревизия: `0007_request_media_management`.

---

## Конфигурация

| Переменная | Обязательна | Назначение |
|---|---|---|
| `POSTGRES_USER` | да | пользователь PostgreSQL |
| `POSTGRES_PASSWORD` | да | пароль PostgreSQL |
| `POSTGRES_DB` | да | имя БД |
| `DATABASE_URL` | да | DSN PostgreSQL |
| `MAX_BOT_TOKEN` | да | токен MAX-бота |
| `MAX_WEBHOOK_URL` | да | публичный HTTPS webhook |
| `MAX_WEBHOOK_SECRET` | да | секрет `X-Max-Bot-Api-Secret`, минимум 32 символа |
| `SERVICE_ADMIN_TOKEN` | нет | Bearer-токен внутреннего `/webhook/status` |
| `MAX_API_URL` | нет | по умолчанию `https://platform-api2.max.ru` |
| `MAX_BOT_USERNAME` | рекомендуется | username для deep links; может быть получен через `/me` |
| `MAX_CHANNEL_ID` | для публикаций | числовой ID канала |
| `DEEPSEEK_API_KEY` | для AI-разбора | ключ DeepSeek |
| `DEEPSEEK_API_URL` | нет | URL Chat Completions |
| `DADATA_API_KEY` | для расстояния | геокодирование городов |
| `ADMIN_USER_ID` | да | полный админ бота |
| `CHANNEL_ADMIN_CACHE_TTL` | нет | TTL кэша админов канала |
| `MEDIA_ALLOWED_HOSTS` | нет | allowlist MAX/CDN хостов |

Пустой, короткий или placeholder `MAX_WEBHOOK_SECRET` блокирует запуск `bot` и `worker`.

---

## Команды и сценарии

| Ввод | Результат |
|---|---|
| `/start` | Главное меню |
| `new_request` | Старт сценария заявки из deep link |
| «📝 Опубликовать заявку» | Тот же сценарий для полного админа |
| «🛠 Админка» | Панель публикации постов |
| «📢 Опубликовать пост в канал» | Ожидание текста или фото |
| «✅ Опубликовать в канал» | Постановка заявки в outbox |
| «✏️ Написать заново» | Удаление готового черновика и новый ввод |

### FSM

Основные состояния:

- `idle`;
- `wait_channel_request`;
- `wait_channel_request_phone`;
- `wait_channel_request_type`;
- `wait_channel_request_preview`;
- `wait_channel_request_edit`;
- `wait_channel_request_edit_preview`;
- `wait_channel_admin_post`.

Каждый переход увеличивает `revision`. Callback привязан к активному `mid`; устаревший экран получает «Экран устарел» и не выполняет действие.

---

## AI-разбор и метрики

DeepSeek получает текст с уже заменёнными телефонами `[PHONE]`. В ответ приходит JSON:

- тип: `cargo` или `transport`;
- города;
- груз или машина;
- вес, дата, ставка, НДС;
- кузов, погрузка/выгрузка, документы, оплата;
- дополнительные позиции.

Python затем:

- нормализует города;
- сверяет явный маршрут из двух городов с исходным текстом;
- валидирует телефон и числовые bounds;
- считает метрики на `Decimal`;
- запрашивает расстояние через DaData + OSRM;
- использует `route_cache`;
- формирует preview.

Если расстояние недоступно, заявка всё равно публикуется без км и ₽/км.

---

## Публикации и outbox

Все посты в канал проходят через `channel_publication_outbox`.

| Статус | Смысл |
|---|---|
| `pending` | Ждёт отправки |
| `sending` | Идёт отправка, lease 120 секунд |
| `sent` | MAX вернул `mid`, аудит и статус сохранены |
| `uncertain` | MAX мог принять пост, автоматический retry запрещён |
| `failed` | Публикация точно не состоялась |

Ключи идемпотентности:

- `channel-request:{request_id}:v{version}` — публикация;
- `channel-request:{request_id}:edit:{pending_revision}` — редактирование;
- `channel-request:{request_id}:delete:{version}` — удаление;
- `admin-message:{chat_id}:{message_mid}` — ручной пост админа.

Сообщение «поставлено в очередь» не содержит кнопок. Worker редактирует его же в итоговый результат. Если edit невозможен, отправляется fallback и старые кнопки очищаются.

### Операции

```bash
docker compose run --rm --no-deps bot python outbox_cli.py list
docker compose run --rm --no-deps bot python outbox_cli.py list --status uncertain
docker compose run --rm --no-deps bot python outbox_cli.py retry <outbox_id>
docker compose run --rm --no-deps bot python outbox_cli.py resolve-sent <outbox_id> <mid> --url <url>
docker compose run --rm --no-deps bot python outbox_cli.py resolve-absent <outbox_id>
docker compose run --rm --no-deps bot python outbox_cli.py reconcile <outbox_id>
```

`uncertain` нельзя автоматически переводить в `pending`: оператор сначала проверяет канал.

Outbox поддерживает операции `publish`, `edit` и `delete`. Редактирование опубликованной заявки создаёт pending revision и меняет тот же `channel_mid` только после подтверждения. Удаление требует подтверждения и выполняется через `DELETE /messages`; уже отсутствующий пост считается успешно удалённым.

`resolve-sent` работает только для `publish`. Для `uncertain`-операций `edit`/`delete` используй `reconcile`: он делает `GET /messages/{target_mid}` и повторяет идемпотентный `PUT`/`DELETE`. Если MAX вернул 404, строка остаётся `uncertain` до ручного подтверждения через `resolve-absent`. Для `edit`/`delete` бот должен иметь права MAX `edit`/`delete` (legacy aliases `edit_message`/`delete_message` поддерживаются).

---

## База данных

| Таблица | Назначение |
|---|---|
| `users` | Пользователи |
| `user_states` | FSM, revision, context, активный `mid` |
| `channel_requests` | Заявки, версии, pending edits и бизнес-статусы |
| `channel_request_attachments` | Нормализованные фото, SHA-256 и MAX payloads |
| `channel_posts` | Аудит опубликованных и удалённых постов |
| `channel_publication_outbox` | Durable публикации |
| `channel_admins` | Кэш админов канала |
| `channel_admin_sync` | Состояние синхронизации админов |
| `inbox_updates` | Durable входящие updates |
| `inbox_dedup_keys` | Отдельное хранение webhook idempotency-ключей |
| `route_cache` | Кэш расстояний |
| `rate_limits` | DB-backed rate limits |
| `retention_runs` | Аудит запусков retention |
| `alembic_version` | Текущая ревизия схемы |

На существующем сервере старые legacy-таблицы могут физически оставаться, но активный код их не использует. Физическое удаление — только отдельной миграцией после backup.

### Миграции

```bash
docker compose --profile tools run --rm migrate
docker compose run --rm --no-deps bot alembic current
docker compose run --rm --no-deps bot alembic heads
```

Перед миграцией делай backup PostgreSQL. Baseline-миграция `0001` не поддерживает downgrade, чтобы исключить случайное удаление данных.

---

## Мониторинг

Метрики доступны только внутри Docker-сети:

- `bot:8000/metrics`;
- `worker:9101/metrics`;
- `caddy:2019/metrics`;
- `postgres-exporter:9187/metrics`.

Публичный `https://exali54.ru/metrics` возвращает 404.

### Запуск

1. Создай отдельную read-only роль PostgreSQL:

```sql
CREATE ROLE exali54_monitor LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT pg_monitor TO exali54_monitor;
GRANT CONNECT ON DATABASE botdb TO exali54_monitor;
```

2. Задай `POSTGRES_MONITOR_USER` и `POSTGRES_MONITOR_PASSWORD` в `.env`.
3. Создай `monitoring/secrets/webhook_url` по инструкции `monitoring/alertmanager/README.md`.
4. Запусти профиль:

```bash
docker compose --profile monitoring up -d prometheus alertmanager postgres-exporter
```

Prometheus и Alertmanager доступны только на loopback:

- `http://127.0.0.1:9090`;
- `http://127.0.0.1:9093`.

Наружу они не проксируются.

### Основные метрики

- webhook requests/results/latency;
- bot readiness;
- worker heartbeat;
- inbox/outbox counts и oldest age;
- publication attempts/latency;
- MAX/DeepSeek/distance provider errors;
- asyncpg pool;
- retention last success/failure.

Правила алертов: `monitoring/rules/exali54.yml`. Runbook: `docs/runbooks/alerts.md`. Сохранённые PromQL: `monitoring/dashboard_queries.md`.

---

## Retention

Cleanup не запускается при старте `bot` или `worker`. Это отдельная операция с dry-run по умолчанию и обязательным `--backup-id` для `--apply`.

### Стартовые сроки

| Данные | Срок |
|---|---:|
| Inbox `done`: scrub / delete | 1 / 7 дней |
| Inbox `failed`: scrub / delete | 30 / 90 дней |
| Dedup-ключи | 400 дней |
| Outbox `sent`: scrub / delete | 30 / 365 дней |
| Outbox `failed`: delete | 90 дней |
| Черновики заявок: scrub / delete | 7 / 30 дней |
| Опубликованные заявки: scrub / delete | 90 / 730 дней |
| Audit-посты: delete | 1095 дней |
| Idle FSM: scrub / delete | 30 / 180 дней |
| Неактивные пользователи | 365 дней |
| Route cache | 30 дней |

Сроки настраиваются через `RETENTION_*` в `.env`.

### Backup

```bash
mkdir -p backups
stamp=$(date -u +%Y%m%dT%H%M%SZ)
docker compose exec -T db sh -lc 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "backups/botdb-$stamp.dump"
sha256sum "backups/botdb-$stamp.dump"
```

### Stats и dry-run

```bash
docker compose run --rm --no-deps bot python retention_cli.py stats --json
docker compose run --rm --no-deps bot python retention_cli.py cleanup --dry-run --batch-size 500 --json
```

Dry-run работает в `READ ONLY` транзакции и не меняет данные.

### Apply

```bash
docker compose run --rm --no-deps bot python retention_cli.py cleanup \
  --apply --backup-id bkp-20261130T120000Z \
  --batch-size 500 --max-batches 20 --json
```

Без `--backup-id` команда завершится ошибкой до первого `UPDATE/DELETE`.

Частичный запуск:

```bash
docker compose run --rm --no-deps bot python retention_cli.py cleanup \
  --apply --backup-id bkp-20261130T120000Z \
  --only inbox,outbox,requests --batch-size 500 --json
```

### Защищённые данные

Автоматически не удаляются:

- `pending`, `processing` inbox;
- `pending`, `sending`, `uncertain` outbox;
- `publishing` заявки;
- активные FSM;
- unnotified terminal outbox;
- sent outbox без audit-поста;
- пользователи с любыми оставшимися ссылками;
- `ADMIN_USER_ID`.

Если активный inbox имеет `user_id IS NULL`, cleanup пользователей и idle FSM блокируется глобально.

### Ручное завершение заброшенного FSM

```bash
docker compose run --rm --no-deps bot python retention_cli.py expire-fsm \
  --user-id 123456789 --expected-revision 7 \
  --reason-code incident-2026-11-30 --confirm
```

Команда проверяет revision и отсутствие активного inbox, переводит состояние в `idle` и очищает `context`, `last_mid`, `last_text`.

---

## Безопасность

- Обязательный webhook secret и constant-time сравнение.
- Секреты хранятся как `SecretStr`.
- `/docs`, `/openapi.json` и `/setup-webhook` отключены.
- `/webhook/status` закрыт `SERVICE_ADMIN_TOKEN` и не проксируется Caddy наружу.
- Webhook body — до 128 KiB, текст — до 4000 символов, вложений — до 10.
- Rate limits для webhook, LLM и очереди публикаций.
- Медиа только с HTTPS-хостов из allowlist, без redirects и private/loopback IP.
- Upload в MAX использует отдельный клиент без `Authorization`.
- Pillow работает в thread; изображения проверяются по формату, размеру и пикселям.
- Телефоны маскируются перед LLM.
- Логи и `last_error` проходят redaction.
- Контейнеры приложения nonroot, read-only, с `cap_drop: ALL` и `no-new-privileges`.

---

## Эксплуатация

### Состояние

```bash
docker compose ps
docker compose logs --tail=100 bot worker
```

### Health

```bash
curl -fsS https://exali54.ru/healthz
curl -fsS https://exali54.ru/readyz
```

- `/healthz` — liveness.
- `/readyz` — БД доступна и webhook зарегистрирован.
- Worker healthcheck проверяет свежие heartbeat обеих петель: inbox и outbox.

### Закрытые маршруты

```bash
for path in docs openapi.json setup-webhook; do
  curl -sS -o /dev/null -w "$path -> %{http_code}\n" "https://exali54.ru/$path"
done
```

Ожидается `404`.

### Webhook auth probe

```bash
SECRET=$(sed -n 's/^MAX_WEBHOOK_SECRET=//p' .env | tail -1)

curl -sS -w "\nHTTP %{http_code}\n" \
  -X POST https://exali54.ru/webhook \
  -H "Content-Type: application/json" \
  -H "X-Max-Bot-Api-Secret: $SECRET" \
  --data '{"update_type":"security_probe","chat_id":1}'
```

Ожидается `200` и `{"ok":true,"ignored":true}`. С неверльным секретом — `403`.

---

## Разработка

### Локально

```bash
cd app
python -m venv .venv
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql://botuser:botpassword@localhost:5432/botdb
export MAX_BOT_TOKEN=...
export MAX_WEBHOOK_SECRET=...
export MAX_WEBHOOK_URL=https://example.test/webhook
alembic upgrade head
uvicorn main:app --reload --no-access-log
```

Worker запускается отдельно:

```bash
python worker.py
```

### CI

GitHub Actions проверяет:

- Ruff;
- mypy;
- синтаксис Python;
- webhook unit-тесты;
- Alembic на чистой PostgreSQL дважды;
- Compose и Caddy config;
- Prometheus config/rules/tests через `promtool`;
- Alertmanager config через `amtool`;
- сборку Docker-образа;
- импорт `main` и `worker`.

---

## Проверки

Unit-тесты:

```bash
docker compose exec -T bot python -m unittest discover -s tests -v
```

Внутренние smoke-сценарии разработки:

- AI-разбор, форматирование и метрики;
- FSM revision и stale callbacks;
- JSONB и чистая схема;
- outbox, дубли, retry и `uncertain`;
- webhook auth, body limits и rate limits;
- SSRF/media/upload token;
- phone masking и redaction;
- worker heartbeat и health.

Внешние DeepSeek/DaData/MAX API в CI не вызываются.

---

## Известные ограничения

- MAX не поддерживает idempotency key для `POST /messages`, поэтому потерянный ответ требует ручной проверки `uncertain`.
- Сейчас worker один; горизонтальное масштабирование потребует распределённого channel rate limiter.
- При появлении новых CDN-доменов MAX нужно обновить `MEDIA_ALLOWED_HOSTS`.
- Старые сохранённые черновики не переписываются автоматически — их нужно отправить заново.
- Retention удаляет данные только из PostgreSQL; сообщения MAX, внешние uploads, логи и backup требуют отдельных политик.
- Фото черновиков хранятся в PostgreSQL как нормализованные `BYTEA`; опубликованные MAX-токены могут быть повторно использованы, но не заменяют app-owned копию.
- Alertmanager требует реальный webhook URL; без него профиль мониторинга намеренно не стартует.
- Расстояние опционально и зависит от DaData/OSRM.
- Модерация, оплата и подписки в текущий scope не входят.

Актуальный roadmap — в [PLAN.md](PLAN.md).
