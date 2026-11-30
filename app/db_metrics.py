import logging
import time

from prometheus_client import REGISTRY
from prometheus_client.core import GaugeMetricFamily

from db import get_db_pool
from logging_safe import safe_error
from queue_metrics import (
    DB_METRICS_ERRORS,
    DB_METRICS_LAST_SUCCESS,
    INBOX_OLDEST,
    INBOX_UPDATES,
    OUTBOX_MISSING_AUDIT,
    OUTBOX_OLDEST,
    OUTBOX_PUBLICATIONS,
    OUTBOX_UNNOTIFIED,
    RETENTION_CHANGED,
    RETENTION_DURATION,
    RETENTION_IN_PROGRESS,
    RETENTION_LAST_FAILURE,
    RETENTION_LAST_SUCCESS,
)

logger = logging.getLogger("max-bot.metrics.db")
_pool_collector_registered = False


class DBPoolCollector:
    def collect(self):
        try:
            pool = get_db_pool()
            total = pool.get_size()
            idle = pool.get_idle_size()
            maximum = pool.get_max_size()
        except RuntimeError:
            total = idle = maximum = 0
        connections = GaugeMetricFamily("exali54_db_pool_connections", "asyncpg pool connections", labels=["state"])
        connections.add_metric(["total"], total)
        connections.add_metric(["idle"], idle)
        connections.add_metric(["active"], total - idle)
        yield connections
        yield GaugeMetricFamily("exali54_db_pool_max_connections", "asyncpg pool maximum", value=maximum)


def register_db_pool_collector() -> None:
    global _pool_collector_registered
    if not _pool_collector_registered:
        REGISTRY.register(DBPoolCollector())
        _pool_collector_registered = True


async def collect_db_metrics() -> None:
    try:
        async with get_db_pool().acquire() as conn:
            inbox = await conn.fetch(
                "SELECT status, COUNT(*) AS count, MIN(received_at) AS oldest FROM inbox_updates GROUP BY status"
            )
            outbox = await conn.fetch(
                """
                SELECT status, COUNT(*) AS count,
                       MIN(CASE status WHEN 'pending' THEN created_at WHEN 'sending' THEN locked_at
                           WHEN 'uncertain' THEN updated_at END) AS oldest
                FROM channel_publication_outbox GROUP BY status
                """
            )
            unnotified = await conn.fetchval(
                "SELECT COUNT(*) FROM channel_publication_outbox "
                "WHERE notified_at IS NULL AND status IN ('sent','failed','uncertain')"
            )
            missing_audit = await conn.fetchval(
                """
                SELECT COUNT(*) FROM channel_publication_outbox o WHERE o.status = 'sent' AND NOT EXISTS (
                    SELECT 1 FROM channel_posts p WHERE p.id = o.channel_post_id
                    OR (p.channel_chat_id = o.channel_chat_id AND p.channel_mid = o.channel_mid)
                )
                """
            )
            retention = await conn.fetchrow(
                """
                SELECT MAX(finished_at) FILTER (WHERE outcome = 'success') AS last_success,
                       MAX(finished_at) FILTER (WHERE outcome = 'failure') AS last_failure,
                       EXTRACT(EPOCH FROM (MAX(finished_at) FILTER (WHERE outcome = 'success') -
                           MAX(started_at) FILTER (WHERE outcome = 'success'))) AS success_duration,
                       EXTRACT(EPOCH FROM (MAX(finished_at) FILTER (WHERE outcome = 'failure') -
                           MAX(started_at) FILTER (WHERE outcome = 'failure'))) AS failure_duration,
                       COUNT(*) FILTER (WHERE outcome = 'running') AS running
                FROM retention_runs
                """
            )
            changed = await conn.fetchval(
                "SELECT changed_rows FROM retention_runs WHERE outcome = 'success' ORDER BY finished_at DESC LIMIT 1"
            )
        now = time.time()
        for status in ("pending", "processing", "done", "failed"):
            row = next((item for item in inbox if item["status"] == status), None)
            INBOX_UPDATES.labels(status).set(row["count"] if row else 0)
            age = max(0.0, now - row["oldest"].timestamp()) if row and row["oldest"] else 0.0
            INBOX_OLDEST.labels(status).set(age)
        for status in ("pending", "sending", "sent", "uncertain", "failed"):
            row = next((item for item in outbox if item["status"] == status), None)
            OUTBOX_PUBLICATIONS.labels(status).set(row["count"] if row else 0)
            age = max(0.0, now - row["oldest"].timestamp()) if row and row["oldest"] else 0.0
            OUTBOX_OLDEST.labels(status).set(age)
        OUTBOX_UNNOTIFIED.set(unnotified)
        OUTBOX_MISSING_AUDIT.set(missing_audit)
        RETENTION_LAST_SUCCESS.set(retention["last_success"].timestamp() if retention["last_success"] else 0)
        RETENTION_LAST_FAILURE.set(retention["last_failure"].timestamp() if retention["last_failure"] else 0)
        RETENTION_DURATION.labels("success").set(retention["success_duration"] or 0)
        RETENTION_DURATION.labels("failure").set(retention["failure_duration"] or 0)
        RETENTION_IN_PROGRESS.set(retention["running"])
        for group in ("caches", "inbox", "outbox", "requests", "states_users", "posts"):
            RETENTION_CHANGED.labels(group).set(int((changed or {}).get(group, 0)))
        DB_METRICS_LAST_SUCCESS.labels("queues").set(now)
    except Exception as exc:
        DB_METRICS_ERRORS.labels("queues").inc()
        logger.warning("DB metrics collection failed: %s", safe_error(exc))
