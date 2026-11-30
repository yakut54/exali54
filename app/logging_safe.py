import logging
import re
from collections.abc import Iterable

_PHONE_RE = re.compile(r"(?<!\d)(?:\+7|8|7)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-()]*\d{2}[\s\-()]*\d{2}(?!\d)")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_QUERY_RE = re.compile(r"([?&][^=\s]+)=([^&\s]+)")


def redact_text(value: str, secrets: Iterable[str] = ()) -> str:
    result = value
    for secret in secrets:
        if secret:
            result = result.replace(secret, "[REDACTED]")
    result = _PHONE_RE.sub("[PHONE]", result)
    result = _BEARER_RE.sub("Bearer [REDACTED]", result)
    return _QUERY_RE.sub(r"\1=[REDACTED]", result)


def safe_error(exc: BaseException) -> str:
    parts = [type(exc).__name__]
    status = getattr(exc, "status_code", None)
    code = getattr(exc, "code", None)
    if isinstance(status, int):
        parts.append(f"status={status}")
    if isinstance(code, str) and len(code) <= 80:
        parts.append(f"code={code}")
    return " ".join(parts)


class RedactingFormatter(logging.Formatter):
    def __init__(self, fmt: str, secrets: Iterable[str]) -> None:
        super().__init__(fmt)
        self.secrets = tuple(secret for secret in secrets if secret)

    def format(self, record: logging.LogRecord) -> str:
        return redact_text(super().format(record), self.secrets)


def configure_logging(secrets: Iterable[str] = ()) -> None:
    formatter = RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s", secrets)
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
