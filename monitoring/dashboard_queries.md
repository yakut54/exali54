# Сохранённые запросы dashboard

## Availability

```promql
up
exali54_bot_ready
exali54_bot_webhook_ready
time() - exali54_worker_heartbeat_timestamp_seconds
```

## Webhook

```promql
sum(rate(exali54_webhook_requests_total[5m])) by (status)
histogram_quantile(0.95, sum(rate(exali54_webhook_request_duration_seconds_bucket[5m])) by (le, status))
sum(rate(exali54_webhook_results_total[5m])) by (result)
```

## Inbox

```promql
exali54_inbox_updates
exali54_inbox_oldest_seconds
sum(rate(exali54_inbox_updates_processed_total[5m])) by (outcome)
```

## Outbox

```promql
exali54_outbox_publications
exali54_outbox_oldest_seconds
exali54_outbox_unnotified
exali54_outbox_sent_missing_audit
sum(rate(exali54_publication_attempts_total[5m])) by (kind, outcome)
histogram_quantile(0.95, sum(rate(exali54_publication_latency_seconds_bucket[5m])) by (le, kind))
```

## External APIs

```promql
sum(rate(exali54_max_api_requests_total[5m])) by (operation, status_code)
sum(rate(exali54_deepseek_requests_total[5m])) by (outcome)
sum(rate(exali54_distance_results_total[5m])) by (result)
```

## Database and retention

```promql
exali54_db_pool_connections
time() - exali54_db_metrics_last_success_timestamp_seconds
time() - exali54_retention_last_success_timestamp_seconds
exali54_retention_changed_rows
```
