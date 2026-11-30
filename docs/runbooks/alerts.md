# Runbook алертов exali54

Все действия выполняются на сервере. Не публикуй payload, телефоны, токены и сырые ошибки в тикетах.

## TargetDown

1. Проверить `docker compose ps`.
2. Посмотреть логи конкретного сервиса.
3. Проверить, что метрики не проксируются Caddy наружу.
4. Перезапускать только после остановки старого процесса.

## BotNotReady

1. Проверить `curl -fsS https://exali54.ru/readyz`.
2. Проверить логи registration loop.
3. Проверить `MAX_BOT_TOKEN`, `MAX_WEBHOOK_URL`, `MAX_WEBHOOK_SECRET`.
4. Не публиковать секрет в логи и тикеты.

## WorkerHeartbeatStale

1. Проверить `docker compose logs --tail=200 worker`.
2. Проверить PostgreSQL и блокировки.
3. Проверить обе петли: inbox и outbox.
4. Не запускать второй worker параллельно со старым.

## InboxFailed / InboxPendingOld / InboxProcessingStuck

1. Проверить безопасные `last_error` через SQL без вывода payload.
2. Найти update по безопасному префиксу ключа.
3. Проверить poison update, DB locks и внешние API.
4. Не удалять failed update до окончания расследования.

## OutboxUncertain

1. **Не переводить в pending и не повторять публикацию.**
2. Проверить канал MAX вручную.
3. Определить `operation`: `publish`, `edit` или `delete`.
4. Для `publish`: если пост есть, записать `mid/url` и выполнить `resolve-sent`; если поста точно нет — `resolve-absent`, затем при необходимости `retry`.
5. Для `edit`/`delete`: выполнить `reconcile <outbox_id>`. Он проверит `GET /messages/{target_mid}` и повторит идемпотентный `PUT`/`DELETE`.
6. Если `reconcile` оставил `uncertain` (404 или ошибка MAX), проверить канал вручную и подтвердить отсутствие через `resolve-absent`. Если установить наличие нельзя, оставить `uncertain` и эскалировать.
7. `resolve-sent` для `edit`/`delete` запрещён: он предназначен только для `publish`.

## OutboxSendingStuck

1. Подождать recovery lease 120 секунд.
2. Убедиться, что строка стала `uncertain`, а не `pending`.
3. Дальше следовать runbook `OutboxUncertain`.

## OutboxPendingOld / OutboxMissingAudit

1. Проверить worker и MAX API.
2. Для missing audit проверить канал и `channel_mid`.
3. Не создавать audit-пост вручную без подтверждённого `mid`.

## MaxApiAuthErrors / MaxApiServerErrors / MaxApiRateLimited

1. Проверить token и права бота.
2. При 429 уменьшить нагрузку и проверить retry/backoff.
3. При 5xx не включать слепой retry для неопределённого результата.

## DeepSeekErrorRate

1. Проверить ключ, лимиты и доступность API.
2. Проверить долю unrecognized.
3. Не отправлять телефон в LLM и не логировать сырой ответ.

## DbMetricsStale

1. Проверить worker и PostgreSQL.
2. Проверить `exali54_db_metrics_collection_errors_total`.
3. Не обнулять gauges вручную.

## RetentionStale / RetentionFailure

1. Проверить backup.
2. Запустить `retention_cli.py stats`.
3. Запустить dry-run.
4. Только после проверки запускать apply с реальным `--backup-id`.
