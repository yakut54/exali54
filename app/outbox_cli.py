import argparse
import asyncio
import json

from bot.transport.client import MaxClient
from db import close_db_pool, init_db_pool
from services.channel.outbox import reconcile_uncertain_publication
from services.channel.outbox_completion import resolve_uncertain_sent
from services.channel.outbox_store import list_publications
from services.channel.outbox_transitions import mark_uncertain_absent, retry_failed_publication
from services.channel.publisher import PublishedChannelPost


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage MAX publication outbox")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("--status", choices=("pending", "sending", "sent", "uncertain", "failed"))
    list_parser.add_argument("--limit", type=int, default=50)

    retry_parser = subparsers.add_parser("retry")
    retry_parser.add_argument("outbox_id", type=int)

    sent_parser = subparsers.add_parser("resolve-sent")
    sent_parser.add_argument("outbox_id", type=int)
    sent_parser.add_argument("mid")
    sent_parser.add_argument("--url")

    absent_parser = subparsers.add_parser("resolve-absent")
    absent_parser.add_argument("outbox_id", type=int)

    reconcile_parser = subparsers.add_parser("reconcile")
    reconcile_parser.add_argument("outbox_id", type=int)
    return parser


async def _run(args: argparse.Namespace) -> None:
    await init_db_pool()
    try:
        if args.command == "list":
            rows = await list_publications(args.status, args.limit)
            print(json.dumps(rows, ensure_ascii=False, indent=2, default=str))
        elif args.command == "retry":
            print(await retry_failed_publication(args.outbox_id))
        elif args.command == "resolve-sent":
            print(await resolve_uncertain_sent(args.outbox_id, PublishedChannelPost(args.mid, args.url)))
        elif args.command == "reconcile":
            client = MaxClient()
            try:
                print(await reconcile_uncertain_publication(args.outbox_id, client))
            finally:
                await client.aclose()
        else:
            print(await mark_uncertain_absent(args.outbox_id))
    finally:
        await close_db_pool()


if __name__ == "__main__":
    asyncio.run(_run(_parser().parse_args()))
