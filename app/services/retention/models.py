from dataclasses import dataclass


@dataclass(frozen=True)
class CleanupAction:
    name: str
    group: str
    count_sql: str
    apply_sql: str
    params: tuple = ()


@dataclass(frozen=True)
class BatchResult:
    action: str
    group: str
    eligible: int | None
    selected: int
    changed: int
    elapsed_ms: int
