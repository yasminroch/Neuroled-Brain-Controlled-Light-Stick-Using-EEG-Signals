from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"
    stream_commands: str = "device.command.v1"
    stream_features: str = "eeg.features.v1"
    # origens aceitas no /ws, separadas por vírgula
    allowed_origins: str = "http://localhost:8000,http://127.0.0.1:8000"
    log_level: str = "INFO"

    @property
    def allowed_origins_set(self) -> set[str]:
        return {o.strip() for o in self.allowed_origins.split(",") if o.strip()}


settings = Settings()
