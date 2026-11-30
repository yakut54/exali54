from services.retention.models import CleanupAction


def delete_action(
    name: str,
    group: str,
    table: str,
    where: str,
    params: tuple = (),
    *,
    key_column: str = "id",
) -> CleanupAction:
    batch_param = len(params) + 1
    count_sql = f"SELECT COUNT(*) FROM {table} t WHERE {where}"
    apply_sql = f"""
        WITH candidates AS (
            SELECT t.{key_column} AS row_key FROM {table} t WHERE {where}
            ORDER BY t.{key_column} FOR UPDATE SKIP LOCKED LIMIT ${batch_param}
        ), deleted AS (
            DELETE FROM {table} t USING candidates c
            WHERE t.{key_column} = c.row_key AND ({where}) RETURNING t.{key_column}
        ) SELECT COUNT(*) FROM deleted
    """
    return CleanupAction(name, group, count_sql, apply_sql, params)


def update_action(
    name: str,
    group: str,
    table: str,
    assignments: str,
    where: str,
    params: tuple = (),
    *,
    key_column: str = "id",
) -> CleanupAction:
    batch_param = len(params) + 1
    count_sql = f"SELECT COUNT(*) FROM {table} t WHERE {where}"
    apply_sql = f"""
        WITH candidates AS (
            SELECT t.{key_column} AS row_key FROM {table} t WHERE {where}
            ORDER BY t.{key_column} FOR UPDATE SKIP LOCKED LIMIT ${batch_param}
        ), changed AS (
            UPDATE {table} t SET {assignments} FROM candidates c
            WHERE t.{key_column} = c.row_key AND ({where}) RETURNING t.{key_column}
        ) SELECT COUNT(*) FROM changed
    """
    return CleanupAction(name, group, count_sql, apply_sql, params)
