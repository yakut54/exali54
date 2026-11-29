from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    POSTGRES_USER: str = "botuser"
    POSTGRES_PASSWORD: str = "botpassword"
    POSTGRES_DB: str = "botdb"
    DATABASE_URL: str = "postgresql://botuser:botpassword@db:5432/botdb"

    MAX_API_URL: str = "https://platform-api2." + "max.ru"
    MAX_BOT_TOKEN: str = ""
    MAX_WEBHOOK_URL: str = "https://exali54.ru" + "/webhook"
    MAX_WEBHOOK_SECRET: str = ""
    DEEPSEEK_API_URL: str = "https://api." + "proxyapi.ru" + "/v1/chat/completions"
    DEEPSEEK_API_KEY: str = ""
    DADATA_API_KEY: str = ""
    DADATA_INN_URL: str = "https://dadata.ru"
    MAX_BOT_USERNAME: str = ""
    MAX_CHANNEL_ID: int | None = None
    CHANNEL_ADMIN_CACHE_TTL: int = 120
    TTN_STORAGE_DIR: str = "/data/ttn"

    ADMIN_USER_ID: int = 68300606
    DAILY_CALC_LIMIT: int = 50
    DAILY_INN_LIMIT: int = 20
    FREE_TRIAL_CALC_LIMIT: int = 10
    FREE_TRIAL_INN_LIMIT: int = 5
    SUBSCRIPTION_PRICE_RUB: int = 990

    @property
    def channel_configured(self) -> bool:
        return self.MAX_CHANNEL_ID is not None


settings = Settings()
