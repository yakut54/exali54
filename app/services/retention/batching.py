import time

from config import settings
from db import get_db_pool
from services.retention.models import BatchResult, CleanupAction


async def preview_action(action: CleanupAction, batch_size: int) -> BatchResult:
    started = time.monotonic()
    async with get_db_pool().acquire() as conn, conn.transaction():
        await conn.execute("SET TRANSACTION READ ONLY")
        eligible = int(await conn.fetchval(action.count_sql, *action.params) or 0)
    selected = min(eligible, batch_size)
    return BatchResult(action.name, action.group, eligible, selected, 0, int((time.monotonic() - started) * 1000))


async def apply_action(action: CleanupAction, batch_size: int) -> BatchResult:
    started = time.monotonic()
    async with get_db_pool().acquire() as conn, conn.transaction():
        await conn.execute(
            "SELECT set_config('lock_timeout', $1, true)",
            f"{settings.RETENTION_LOCK_TIMEOUT_MS}ms",
        )
        await conn.execute(
            "SELECT set_config('statement_timeout', $1, true)",
            f"{settings.RETENTION_STATEMENT_TIMEOUT_MS}ms",
        )
        changed = int(await conn.fetchval(action.apply_sql, *action.params, batch_size) or 0)
    return BatchResult(action.name, action.group, None, changed, changed, int((time.monotonic() - started) * 1000))
