from urllib.parse import urlparse

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDERS = {"change_me", "change_me_random_5_256_chars", "your_max_token", "your_deepseek_key"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    POSTGRES_USER: str = "botuser"
    POSTGRES_PASSWORD: SecretStr = SecretStr("")
    POSTGRES_DB: str = "botdb"
    DATABASE_URL: SecretStr = SecretStr("")

    MAX_API_URL: str = "https://platform-api2.max.ru"
    MAX_BOT_TOKEN: SecretStr = SecretStr("")
    MAX_WEBHOOK_URL: str = ""
    MAX_WEBHOOK_SECRET: SecretStr = SecretStr("")
    DEEPSEEK_API_URL: str = "https://api.proxyapi.ru/v1/chat/completions"
    DEEPSEEK_API_KEY: SecretStr = SecretStr("")
    DADATA_API_KEY: SecretStr = SecretStr("")
    SERVICE_ADMIN_TOKEN: SecretStr = SecretStr("")
    MAX_BOT_USERNAME: str = ""
    MAX_CHANNEL_ID: int | None = None
    CHANNEL_ADMIN_CACHE_TTL: int = 120
    ADMIN_USER_ID: int = 68300606

    MEDIA_ALLOWED_HOSTS: str = "i.oneme.ru,fd.oneme.ru,iu.oneme.ru,fu.oneme.ru,platform-api2.max.ru"
    MAX_WEBHOOK_BODY_BYTES: int = 131072
    MAX_TEXT_LENGTH: int = 4000
    MAX_CALLBACK_LENGTH: int = 128
    MAX_MID_LENGTH: int = 128
    MAX_ATTACHMENTS: int = 10
    MAX_MEDIA_URL_LENGTH: int = 2048
    MEDIA_MAX_BYTES: int = 10 * 1024 * 1024
    MEDIA_MAX_TOTAL_BYTES: int = 50 * 1024 * 1024
    MEDIA_MAX_PIXELS: int = 20_000_000
    MEDIA_DOWNLOAD_TIMEOUT: int = 20
    MAX_ADDITIONAL_ITEMS: int = 10
    MAX_FIELD_LENGTH: int = 500
    MAX_LLM_RESPONSE_BYTES: int = 65536
    MAX_WEIGHT_T: int = 100_000
    MAX_TOTAL_RATE: int = 10**15
    MAX_UNIT_RATE: int = 10**9
    MAX_DISTANCE_KM: int = 100_000
    WEBHOOK_RATE_LIMIT: int = 120
    WEBHOOK_RATE_WINDOW: int = 60
    LLM_RATE_LIMIT: int = 10
    LLM_RATE_WINDOW: int = 60
    MAX_PENDING_PUBLICATIONS: int = 10

    RETENTION_BATCH_SIZE: int = 500
    RETENTION_MAX_BATCHES: int = 20
    RETENTION_LOCK_TIMEOUT_MS: int = 2000
    RETENTION_STATEMENT_TIMEOUT_MS: int = 15000
    RETENTION_INBOX_DONE_SCRUB_DAYS: int = 1
    RETENTION_INBOX_DONE_DELETE_DAYS: int = 7
    RETENTION_INBOX_FAILED_SCRUB_DAYS: int = 30
    RETENTION_INBOX_FAILED_DELETE_DAYS: int = 90
    RETENTION_DEDUP_DAYS: int = 400
    RETENTION_OUTBOX_SENT_SCRUB_DAYS: int = 30
    RETENTION_OUTBOX_SENT_DELETE_DAYS: int = 365
    RETENTION_OUTBOX_FAILED_DELETE_DAYS: int = 90
    RETENTION_REQUEST_DRAFT_SCRUB_DAYS: int = 7
    RETENTION_REQUEST_DRAFT_DELETE_DAYS: int = 30
    RETENTION_REQUEST_FAILED_SCRUB_DAYS: int = 30
    RETENTION_REQUEST_FAILED_DELETE_DAYS: int = 90
    RETENTION_REQUEST_PUBLISHED_SCRUB_DAYS: int = 90
    RETENTION_REQUEST_PUBLISHED_DELETE_DAYS: int = 730
    RETENTION_POST_ATTACHMENT_SCRUB_DAYS: int = 90
    RETENTION_POST_DELETE_DAYS: int = 1095
    RETENTION_IDLE_STATE_SCRUB_DAYS: int = 30
    RETENTION_IDLE_STATE_DELETE_DAYS: int = 180
    RETENTION_USER_DELETE_DAYS: int = 365
    RETENTION_ROUTE_CACHE_DELETE_DAYS: int = 30
    RETENTION_CHANNEL_ADMIN_DELETE_DAYS: int = 1
    WORKER_METRICS_PORT: int = 9101

    @field_validator("MAX_CHANNEL_ID", mode="before")
    @classmethod
    def _empty_channel_id(cls, value):
        return None if value in (None, "") else value

    @property
    def database_url(self) -> str:
        return self.DATABASE_URL.get_secret_value()

    @property
    def postgres_password(self) -> str:
        return self.POSTGRES_PASSWORD.get_secret_value()

    @property
    def max_bot_token(self) -> str:
        return self.MAX_BOT_TOKEN.get_secret_value()

    @property
    def webhook_secret(self) -> str:
        return self.MAX_WEBHOOK_SECRET.get_secret_value()

    @property
    def deepseek_api_key(self) -> str:
        return self.DEEPSEEK_API_KEY.get_secret_value()

    @property
    def dadata_api_key(self) -> str:
        return self.DADATA_API_KEY.get_secret_value()

    @property
    def service_admin_token(self) -> str:
        return self.SERVICE_ADMIN_TOKEN.get_secret_value()

    @property
    def media_allowed_hosts(self) -> frozenset[str]:
        return frozenset(host.strip().lower() for host in self.MEDIA_ALLOWED_HOSTS.split(",") if host.strip())

    @property
    def channel_configured(self) -> bool:
        return self.MAX_CHANNEL_ID is not None

    def validate_runtime(self) -> None:
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is required")
        if (
            len(self.max_bot_token.strip()) < 10
            or self.max_bot_token != self.max_bot_token.strip()
            or self.max_bot_token.lower() in _PLACEHOLDERS
        ):
            raise RuntimeError("MAX_BOT_TOKEN is required")
        if (
            len(self.webhook_secret.strip()) < 32
            or self.webhook_secret != self.webhook_secret.strip()
            or self.webhook_secret.lower() in _PLACEHOLDERS
        ):
            raise RuntimeError("MAX_WEBHOOK_SECRET must contain at least 32 characters")
        for name, value in (("MAX_API_URL", self.MAX_API_URL), ("MAX_WEBHOOK_URL", self.MAX_WEBHOOK_URL)):
            parsed = urlparse(value)
            if parsed.scheme != "https" or not parsed.hostname:
                raise RuntimeError(f"{name} must be an HTTPS URL")


settings = Settings()
