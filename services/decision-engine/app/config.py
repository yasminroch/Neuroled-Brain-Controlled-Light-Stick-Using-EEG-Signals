from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"
    stream_features: str = "eeg.features.v1"
    stream_commands: str = "device.command.v1"
    stream_maxlen: int = 50_000
    consumer_group: str = "decision-engine"
    consumer_name: str = "decision-1"

    decision_version: str = "rules-1.0.0"
    target: str = "virtual-led"

    # Calibração individual: as primeiras N janelas boas definem a SUA linha de base
    calibration_windows: int = 40          # 40 x 0.5 s = 20 s
    ema_alpha: float = 0.3                 # suavização (0-1; menor = mais suave)
    z_threshold: float = 0.8               # desvio da linha de base para mudar de estado
    stability_windows: int = 3             # estado candidato precisa se repetir N vezes
    bad_windows_to_unsafe: int = 2         # janelas ruins seguidas => estado "sinal_insuficiente"

    # Segurança / ritmo
    min_command_interval_s: float = 0.25   # no máximo 4 comandos/s
    keepalive_s: float = 1.0               # reenvia o estado atual (o site tem TTL)
    command_ttl_ms: int = 3000             # site volta ao estado seguro se nada chegar
    input_timeout_s: float = 3.0           # sem features => "sem_dados"
    max_feature_age_s: float = 5.0         # descarta features velhas (backlog)

    # Paleta (escolha artística — não significa emoção)
    color_relaxed: str = "#3b82f6"         # predominância relativa de alpha
    color_activated: str = "#f97316"       # predominância relativa de beta
    color_neutral: str = "#8b5cf6"
    color_calibrating: str = "#e5e7eb"
    color_bad_signal: str = "#6b7280"
    color_no_data: str = "#1f2937"

    log_level: str = "INFO"
    heartbeat_file: str = "/tmp/heartbeat"


settings = Settings()
