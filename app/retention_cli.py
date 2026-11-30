import argparse
import asyncio
import json
import logging
import sys

from config import settings
from db import close_db_pool, init_db_pool
from logging_safe import configure_logging, safe_error
from services.retention.audit import finish_retention_failure, finish_retention_success, start_retention_run
from services.retention.policy import RetentionPolicy
from services.retention.runner import run_cleanup
from services.retention.states_users import expire_fsm
from services.retention.stats import retention_stats

configure_logging(
    (
        settings.max_bot_token,
        settings.webhook_secret,
        settings.deepseek_api_key,
        settings.dadata_api_key,
        settings.service_admin_token,
    )
)
logger = logging.getLogger("max-bot.retention")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Retention stats and safe cleanup")
    subparsers = parser.add_subparsers(dest="command", required=True)

    stats_parser = subparsers.add_parser("stats")
    stats_parser.add_argument("--json", action="store_true")

    cleanup_parser = subparsers.add_parser("cleanup")
    mode = cleanup_parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    cleanup_parser.add_argument("--backup-id")
    cleanup_parser.add_argument("--batch-size", type=int, default=settings.RETENTION_BATCH_SIZE)
    cleanup_parser.add_argument("--max-batches", type=int, default=settings.RETENTION_MAX_BATCHES)
    cleanup_parser.add_argument("--only", default="all")
    cleanup_parser.add_argument("--json", action="store_true")

    fsm_parser = subparsers.add_parser("expire-fsm")
    fsm_parser.add_argument("--user-id", type=int, required=True)
    fsm_parser.add_argument("--expected-revision", type=int, required=True)
    fsm_parser.add_argument("--reason-code", required=True)
    fsm_parser.add_argument("--confirm", action="store_true")
    return parser


def _print(value: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(value, ensure_ascii=False, indent=2, default=str))
    else:
        print(json.dumps(value, ensure_ascii=False, default=str))


async def _run(args: argparse.Namespace) -> None:
    policy = RetentionPolicy.from_settings()
    policy.validate()
    await init_db_pool()
    try:
        if args.command == "stats":
            _print(await retention_stats(policy), args.json)
        elif args.command == "cleanup":
            if not 1 <= args.batch_size <= 5000:
                raise ValueError("batch size must be between 1 and 5000")
            if not 1 <= args.max_batches <= 1000:
                raise ValueError("max batches must be between 1 and 1000")
            if args.apply and not args.backup_id:
                raise ValueError("--backup-id is required with --apply")
            run_id = await start_retention_run() if args.apply else None
            try:
                report = await run_cleanup(
                    policy,
                    dry_run=not args.apply,
                    backup_id=args.backup_id,
                    batch_size=args.batch_size,
                    max_batches=args.max_batches,
                    only=args.only,
                )
            except Exception as exc:
                if run_id is not None:
                    await finish_retention_failure(run_id, safe_error(exc))
                raise
            if run_id is not None:
                changed_rows: dict[str, int] = {}
                for action in report["actions"]:
                    changed_rows[action["group"]] = changed_rows.get(action["group"], 0) + action["changed"]
                await finish_retention_success(run_id, changed_rows)
            _print(report, args.json)
            logger.info(
                "Retention finished dry_run=%s actions=%s",
                report["dry_run"],
                len(report["actions"]),
            )
        else:
            if not args.confirm or not args.reason_code.strip():
                raise ValueError("expire-fsm requires --confirm and a reason code")
            changed = await expire_fsm(args.user_id, args.expected_revision)
            print(changed)
    finally:
        await close_db_pool()


if __name__ == "__main__":
    try:
        asyncio.run(_run(_parser().parse_args()))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from None
    except Exception as exc:
        print(safe_error(exc), file=sys.stderr)
        raise SystemExit(1) from None
