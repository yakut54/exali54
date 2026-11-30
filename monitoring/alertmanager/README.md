# Alertmanager receiver

Алерты не должны отправляться в пустой receiver. Перед запуском профиля `monitoring` создай секретный файл:

```bash
mkdir -p monitoring/secrets
chmod 700 monitoring/secrets
printf '%s\n' 'https://your-webhook.example/alerts' > monitoring/secrets/webhook_url
chmod 600 monitoring/secrets/webhook_url
```

URL должен принимать JSON Alertmanager webhook. Папка `monitoring/secrets/` добавлена в `.gitignore`.

Для проверки можно временно использовать webhook.site, но production URL должен быть стабильным и защищённым.
