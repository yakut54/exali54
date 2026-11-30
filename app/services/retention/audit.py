from db import get_db_pool


async def start_retention_run() -> int:
    async with get_db_pool().acquire() as conn:
        return int(await conn.fetchval("INSERT INTO retention_runs (outcome) VALUES ('running') RETURNING id"))


async def finish_retention_success(run_id: int, changed_rows: dict[str, int]) -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            "UPDATE retention_runs SET outcome = 'success', finished_at = NOW(), changed_rows = $2::jsonb "
            "WHERE id = $1 AND outcome = 'running'",
            run_id,
            changed_rows,
        )


async def finish_retention_failure(run_id: int, error_code: str) -> None:
    async with get_db_pool().acquire() as conn:
        await conn.execute(
            "UPDATE retention_runs SET outcome = 'failure', finished_at = NOW(), error_code = $2 "
            "WHERE id = $1 AND outcome = 'running'",
            run_id,
            error_code[:200],
        )
