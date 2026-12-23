from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"
    stream_raw: str = "eeg.raw.v1"
    stream_metrics: str = "eeg.metrics.v1"
    stream_features: str = "eeg.features.v1"
    stream_maxlen: int = 100_000
    consumer_group: str = "processing"
    consumer_name: str = "processing-1"

    processing_version: str = "dsp-1.0.0"   # mude sempre que mudar parâmetros/algoritmo
    channel_index: int = 0                  # NeuroSky tem 1 canal (FP1)

    # Janelas
    window_s: float = 2.0
    hop_s: float = 0.5

    # Filtros (devem respeitar Nyquist = sample_rate/2)
    bandpass_low_hz: float = 1.0
    bandpass_high_hz: float = 45.0
    bandpass_order: int = 4
    notch_hz: float = 60.0      # rede elétrica no Brasil = 60 Hz (Europa = 50). 0 desliga
    notch_q: float = 30.0

    # Qualidade (ajuste com os SEUS dados — unidades brutas do NeuroSky)
    quality_poor_signal_threshold: int = 50   # 0 bom ... 200 sensor solto
    quality_saturation_level: float = 2000.0
    quality_max_ptp: float = 1000.0           # pico-a-pico acima disso = provável artefato
    quality_min_std: float = 1.0              # abaixo disso = sinal "achatado"
    quality_metrics_stale_s: float = 3.0
    quality_min_score: float = 0.6

    log_level: str = "INFO"
    heartbeat_file: str = "/tmp/heartbeat"


settings = Settings()
