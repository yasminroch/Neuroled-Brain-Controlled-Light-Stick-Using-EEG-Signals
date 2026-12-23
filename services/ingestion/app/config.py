from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"
    database_url: str  # obrigatório (variável DATABASE_URL): sem senha padrão no código

    stream_raw: str = "eeg.raw.v1"
    stream_metrics: str = "eeg.metrics.v1"
    stream_features: str = "eeg.features.v1"
    stream_commands: str = "device.command.v1"
    stream_deadletter: str = "ingestion.deadletter.v1"

    consumer_group: str = "ingestion"
    consumer_name: str = "ingestion-1"
    batch_size: int = 200
    block_ms: int = 1000

    log_level: str = "INFO"
    heartbeat_file: str = "/tmp/heartbeat"


settings = Settings()
