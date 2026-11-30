# Проверки

## Unit-тесты

```bash
docker compose exec -T bot python -m unittest discover -s tests -v
```

Сейчас unit-тесты покрывают идемпотентные ключи webhook.

## CI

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

Внешние MAX, DeepSeek и DaData в CI не вызываются.

## Внутренние smoke-сценарии

Во время разработки используются отдельные smoke-проверки:

- AI-разбор, форматирование и метрики заявок;
- FSM revision и защита от устаревших callbacks;
- JSONB и чистая схема через `alembic upgrade head`;
- outbox, дубли, retry, `uncertain` и manual resolution;
- webhook auth, body limits и rate limits;
- SSRF, media limits и upload token;
- phone masking и redaction;
- worker heartbeat и health endpoints;
- retention dry-run/apply, backup gate, dedup, FK guards и `expire-fsm`;
- bot/worker metrics endpoints, DB gauges и retention audit metrics;
- регионы/республики, габариты груза и защита дат от dimensions;
- ролевая навигация после публикации;
- durable draft, фото в preview, «Мои заявки», publish/edit/delete outbox.

## Ручная приёмка

1. `/start` открывает channel-first меню.
2. Заявка груза и транспорта проходит preview → публикацию.
3. Двойной клик не создаёт второй пост.
4. Админские текст и фото публикуются через outbox.
5. `Н.Бестях` отображается как `Нижний Бестях`, настоящий Нерюнгри не подменяется.
6. `/healthz` и `/readyz` отвечают корректно.
7. `/docs`, `/openapi.json` и `/setup-webhook` возвращают 404.
8. Неверный webhook secret возвращает 403.
