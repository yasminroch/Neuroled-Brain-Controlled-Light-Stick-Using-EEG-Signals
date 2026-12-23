"""Configuração do acquisition-agent.

Todos os valores vêm de variáveis de ambiente ou do arquivo .env
(na pasta de onde você roda o agente). Nada de valores mágicos espalhados no código.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Identidade do dispositivo
    device_id: str = "neurosky-01"
    device_model: str = "MindWave Mobile 2"

    # Fonte de dados: "serial" (headset real) ou "simulator" (sinal sintético)
    acq_source: str = "simulator"
    serial_port: str = "COM3"          # Windows: COM3 | Linux: /dev/rfcomm0 | Mac: /dev/tty.MindWaveMobile
    serial_baudrate: int = 57600

    # Simulador
    simulator_artifact_every_s: float = 45.0   # a cada N s simula ~3 s de sensor solto (0 = nunca)
    simulator_disconnect_every_s: float = 0.0  # a cada N s simula queda de conexão (0 = nunca)

    # Broker
    redis_url: str = "redis://localhost:6379/0"
    stream_raw: str = "eeg.raw.v1"
    stream_metrics: str = "eeg.metrics.v1"
    stream_maxlen: int = 200_000  # limite aproximado por stream (backpressure no Redis)

    # Aquisição
    sample_rate_hz: int = 512
    chunk_size: int = 64                     # 64 amostras = 125 ms por mensagem
    read_timeout_s: float = 5.0              # sem bytes por N s => considera desconectado
    reconnect_initial_delay_s: float = 1.0
    reconnect_max_delay_s: float = 30.0
    local_buffer_max_messages: int = 20_000  # buffer em memória se o Redis cair (~40 min)

    log_level: str = "INFO"
    heartbeat_file: str = ""  # usado no Docker para o health check


settings = Settings()
