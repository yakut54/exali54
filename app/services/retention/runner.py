from db import get_db_pool
from services.retention import caches, inbox, media, publications, requests, states_users
from services.retention.batching import apply_action, preview_action
from services.retention.models import BatchResult, CleanupAction
from services.retention.policy import RetentionPolicy

_GROUPS = {"caches", "inbox", "outbox", "requests", "states_users", "posts", "media"}


def _ordered_actions(policy: RetentionPolicy, only: str) -> list[CleanupAction]:
    selected = {item.strip() for item in only.split(",") if item.strip()} if only != "all" else _GROUPS
    unknown = selected - _GROUPS
    if unknown:
        raise ValueError(f"Unknown retention groups: {', '.join(sorted(unknown))}")
    publication_actions = publications.actions(policy)
    state_actions = states_users.actions(policy)
    ordered = (
        caches.actions(policy)
        + inbox.actions(policy)
        + [item for item in publication_actions if item.group == "outbox"]
        + requests.actions(policy)
        + [item for item in state_actions if item.name.startswith("states.")]
        + [item for item in publication_actions if item.group == "posts"]
        + media.actions(policy)
        + [item for item in state_actions if item.name.startswith("users.")]
    )
    return [item for item in ordered if item.group in selected or item.name.startswith("users.") and "states_users" in selected]


async def _unknown_active_inbox() -> int:
    async with get_db_pool().acquire() as conn:
        return int(
            await conn.fetchval(
                "SELECT COUNT(*) FROM inbox_updates WHERE user_id IS NULL AND status IN ('pending','processing')"
            )
        )


async def preview_cleanup(
    policy: RetentionPolicy,
    *,
    batch_size: int,
    only: str = "all",
) -> dict:
    unknown = await _unknown_active_inbox()
    results: list[BatchResult] = []
    for action in _ordered_actions(policy, only):
        if unknown and action.group == "states_users":
            continue
        results.append(await preview_action(action, batch_size))
    return _report(True, None, results, unknown)


async def run_cleanup(
    policy: RetentionPolicy,
    *,
    dry_run: bool,
    backup_id: str | None,
    batch_size: int,
    max_batches: int,
    only: str = "all",
) -> dict:
    if not dry_run and not backup_id:
        raise ValueError("--backup-id is required with --apply")
    if dry_run:
        return await preview_cleanup(policy, batch_size=batch_size, only=only)
    unknown = await _unknown_active_inbox()
    results: list[BatchResult] = []
    for action in _ordered_actions(policy, only):
        if unknown and action.group == "states_users":
            continue
        for _ in range(max_batches):
            result = await apply_action(action, batch_size)
            results.append(result)
            if result.changed < batch_size:
                break
    return _report(False, backup_id, results, unknown)


def _report(dry_run: bool, backup_id: str | None, results: list[BatchResult], unknown: int) -> dict:
    return {
        "dry_run": dry_run,
        "backup_id": backup_id,
        "policy_version": 1,
        "actions": [vars(result) for result in results],
        "protected": {"unknown_active_inbox_user": unknown},
    }
