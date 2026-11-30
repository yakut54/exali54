# PLAN.md — roadmap «Ехали!»

Продукт: MAX-бот для канала грузов и транспорта.

Основной цикл:

```text
Кнопка под постом → личный диалог → AI-разбор → preview → outbox → пост в канал
```

---

## Продуктовые решения

- **Channel-first:** калькулятор, ИНН, ТТН, налоги и подписки удалены из активного продукта.
- **Самообслуживание:** пользователь публикует свою заявку.
- **Админ канала:** публикует произвольные посты, но не получает полную админку.
- **Полный админ:** `ADMIN_USER_ID`, управляет ботом и может публиковать заявки.
- **Телефон:** обязателен, виден в посте, маскируется перед DeepSeek.
- **Расстояние:** опционально; сбой DaData/OSRM не блокирует публикацию.
- **Деньги:** только `Decimal` и `NUMERIC`, без `float`.
- **LLM:** разбирает текст в JSON, но не считает и не придумывает города.
- **Инфраструктура:** модульный монолит, PostgreSQL, durable inbox/outbox, без Redis/Celery.

---

## Архитектурные инварианты

1. Webhook быстро ставит update в inbox и возвращает 200.
2. Один update обрабатывается атомарно через `update_key`.
3. FSM использует `revision` и активный `mid`; старые callbacks не выполняют действия.
4. Любая публикация в канал проходит через outbox.
5. Перед MAX-вызовом существует durable publication intent.
6. `uncertain` никогда не переводится в `pending` автоматически.
7. Audit-пост, outbox-статус и статус заявки сохраняются одной транзакцией.
8. Схема БД меняется только Alembic-миграциями.
9. Телефоны и секреты не попадают в LLM, логи и `last_error`.
10. Медиа загружается только с allowlist HTTPS-хостов.

---

## Статус этапов

- [x] **Подготовка:** channel-first cleanup, удаление legacy-модулей.
- [x] **Hotfix:** нормализация `Н.Бестях → Нижний Бестях` и source-grounding маршрута.
- [x] **Этап 1:** tooling — Ruff, mypy, constraints, CI, nonroot, healthcheck.
- [x] **Этап 2:** Alembic-миграции вместо `INIT_SQL`.
- [x] **Этап 3:** durable outbox и идемпотентность публикаций.
- [x] **Этап 4:** безопасность webhook, endpoints, redaction, media и runtime limits.
- [x] **Этап 5:** полная channel-first документация.
- [ ] **Этап 6:** retention inbox, заявок и персональных данных.
- [ ] **Этап 7:** мониторинг, метрики и алерты.

---

## Этап 6 — retention

### Задача

Ограничить хранение персональных и технических данных, не ломая аудит публикаций и расследование инцидентов.

### Объекты

- `inbox_updates`;
- `channel_requests`;
- `channel_posts`;
- `channel_publication_outbox`;
- `rate_limits`;
- `route_cache`;
- `user_states`;
- неактивные пользователи.

### Правила

- Терминальные inbox-записи хранятся ограниченное время.
- `pending/sending` и `uncertain` не удаляются автоматически.
- `sent/failed` outbox хранится по отдельной политике.
- Персональные данные в черновиках и текстах удаляются по retention policy.
- Аудит опубликованных постов сохраняется дольше черновиков.
- `rate_limits` очищаются после истечения `reset_at`.
- Перед первым запуском retention делается backup.
- Удаление выполняется отдельной миграцией/job, а не кодом при каждом старте.

### Критерии готовности

- Есть документированные сроки хранения.
- Есть безопасная команда cleanup с dry-run.
- Неудалённые `uncertain` и активные публикации защищены.
- Метрики показывают объём и возраст данных.

---

## Этап 7 — мониторинг и алерты

### Метрики

- Webhook: количество, 401/403/413/429, latency.
- Inbox: `pending`, `processing`, `failed`, возраст oldest update.
- Worker: heartbeat inbox/outbox, цикл обработки, ошибки.
- Outbox: `pending`, `sending`, `uncertain`, `failed`, возраст oldest item.
- MAX API: latency, 429, 5xx, `attachment.not.ready`.
- DeepSeek: latency, ошибки, rate limits, доля нераспознанных заявок.
- DaData/OSRM: ошибки и fallback на примерное расстояние.
- PostgreSQL: соединения, размер таблиц, медленные запросы.
- Публикации: успешные посты, дубли, время от enqueue до sent.

### Алерты

- Worker heartbeat старше 60 секунд.
- Inbox `failed` или oldest `pending` выше порога.
- Outbox `uncertain` требует ручной проверки.
- Длительный `sending` без завершения.
- Рост webhook 403/429.
- MAX API 5xx или ошибки авторизации.
- Bot не ready после завершения регистрации webhook.

### Критерии готовности

- Есть dashboard или эквивалентный набор метрик.
- Алерты имеют понятные пороги и runbook.
- `uncertain` имеет отдельный operational сценарий.
- Логи коррелируются по безопасным ID.

---

## Деплой и откат

### Деплой

```bash
cd ~/exali54 && git pull && docker compose --profile tools run --rm --build migrate && docker compose up -d --build && docker compose ps && docker compose run --rm --no-deps bot alembic current
```

Перед миграцией делается backup PostgreSQL.

### Откат

- Код можно откатить на предыдущий commit.
- Не выполнять `alembic downgrade` без backup и явного решения.
- Baseline `0001` не поддерживает downgrade.
- При проблеме с данными предпочтителен restore backup.
- Старый и новый worker не должны одновременно обрабатывать публикации во время rollout.

---

## Definition of Done

- Основной сценарий заявки работает end-to-end.
- Нет дублей при повторном клике и replay.
- `uncertain` не отправляется повторно автоматически.
- Админские текст и фото проходят через outbox.
- Webhook fail-closed, healthchecks зелёные.
- CI проходит Ruff, mypy, unit и миграции.
- Документация соответствует коду.
- Есть backup и понятный откат.
