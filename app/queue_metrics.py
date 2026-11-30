from prometheus_client import Counter, Gauge

DB_METRICS_LAST_SUCCESS = Gauge("exali54_db_metrics_last_success_timestamp_seconds", "DB metrics collection success", ["scope"])
DB_METRICS_ERRORS = Counter("exali54_db_metrics_collection_errors_total", "DB metrics collection errors", ["scope"])

INBOX_UPDATES = Gauge("exali54_inbox_updates", "Inbox updates", ["status"])
INBOX_OLDEST = Gauge("exali54_inbox_oldest_seconds", "Oldest inbox age", ["status"])
OUTBOX_PUBLICATIONS = Gauge("exali54_outbox_publications", "Outbox publications", ["status"])
OUTBOX_OLDEST = Gauge("exali54_outbox_oldest_seconds", "Oldest outbox age", ["status"])
OUTBOX_UNNOTIFIED = Gauge("exali54_outbox_unnotified", "Unnotified terminal publications")
OUTBOX_MISSING_AUDIT = Gauge("exali54_outbox_sent_missing_audit", "Sent publications without audit")

RETENTION_LAST_SUCCESS = Gauge("exali54_retention_last_success_timestamp_seconds", "Last successful retention")
RETENTION_LAST_FAILURE = Gauge("exali54_retention_last_failure_timestamp_seconds", "Last failed retention")
RETENTION_DURATION = Gauge("exali54_retention_last_duration_seconds", "Last retention duration", ["outcome"])
RETENTION_CHANGED = Gauge("exali54_retention_changed_rows", "Rows changed by last retention", ["group"])
RETENTION_IN_PROGRESS = Gauge("exali54_retention_in_progress", "Retention running")
