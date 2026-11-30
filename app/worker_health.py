import argparse
import time
from pathlib import Path

_HEARTBEAT_DIR = Path("/tmp")


def _heartbeat_file(loop: str) -> Path:
    return _HEARTBEAT_DIR / f"exali54_worker_{loop}_heartbeat"


def touch_heartbeat(loop: str) -> None:
    _heartbeat_file(loop).write_text(str(int(time.time())), encoding="ascii")


def _is_fresh(loop: str, max_age: int) -> bool:
    try:
        timestamp = int(_heartbeat_file(loop).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return False
    return 0 <= time.time() - timestamp <= max_age


def heartbeat_is_fresh(max_age: int = 60) -> bool:
    return all(_is_fresh(loop, max_age) for loop in ("inbox", "outbox"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check and not heartbeat_is_fresh():
        raise SystemExit(1)
