"""acquisition-agent: lê o NeuroSky, monta eventos versionados e publica no Redis.

Executar (na pasta services/acquisition-agent):
    python -m app.main

Conceitos:
- session_id: uma execução do agente. Sobrevive a reconexões.
- connection_id: cada conexão Bluetooth dentro da sessão (muda a cada reconexão).
- seq: contador monotônico por stream dentro da sessão. Buraco no seq = perda detectável.
- first_sample_index: índice absoluto da 1ª amostra do chunk na sessão. Buraco = lacuna no sinal.
"""
from __future__ import annotations

import logging
import signal
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings, settings
from .logging_setup import setup_logging
from .publisher import BufferedPublisher
from .thinkgear import ThinkGearParser
from .transports import SerialTransport, SimulatedTransport, Transport

log = logging.getLogger("acquisition")


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


class AcquisitionAgent:
    def __init__(self, cfg: Settings, publisher: BufferedPublisher):
        self.cfg = cfg
        self.pub = publisher
        self.session_id = str(uuid.uuid4())
        self.raw_seq = 0
        self.metrics_seq = 0
        self.sample_index = 0      # amostras já publicadas na sessão
        self._chunk: list[int] = []
        self._stop = False
        self._last_status = 0.0

    # ---------- ciclo de vida ----------
    def stop(self, *_):
        log.info("encerrando...")
        self._stop = True

    def make_transport(self) -> Transport:
        if self.cfg.acq_source == "serial":
            return SerialTransport(self.cfg.serial_port, self.cfg.serial_baudrate)
        return SimulatedTransport(self.cfg.sample_rate_hz, self.cfg.simulator_artifact_every_s,
                                  self.cfg.simulator_disconnect_every_s)

    def run(self) -> None:
        log.info("sessão iniciada", extra={"ctx": {
            "session_id": self.session_id, "device_id": self.cfg.device_id, "source": self.cfg.acq_source}})
        delay = self.cfg.reconnect_initial_delay_s
        while not self._stop:
            transport = self.make_transport()
            connection_id = str(uuid.uuid4())
            try:
                transport.open()
                log.info("dispositivo conectado", extra={"ctx": {"connection_id": connection_id}})
                delay = self.cfg.reconnect_initial_delay_s
                self._read_loop(transport, connection_id)
            except Exception as exc:  # serial.SerialException, OSError, ConnectionError, TimeoutError...
                log.warning("conexão perdida ou falhou", extra={"ctx": {
                    "connection_id": connection_id, "error": f"{type(exc).__name__}: {exc}"}})
            finally:
                transport.close()
                self._emit_chunk(connection_id)  # não perde o chunk parcial
                self.pub.flush()
            if self._stop:
                break
            log.info("tentando reconectar", extra={"ctx": {"delay_s": delay}})
            self._sleep(delay)
            delay = min(delay * 2, self.cfg.reconnect_max_delay_s)  # backoff exponencial
        self._drain()

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while not self._stop and time.monotonic() < end:
            self.pub.flush()
            time.sleep(0.2)

    def _drain(self) -> None:
        deadline = time.monotonic() + 5
        while self.pub.pending and time.monotonic() < deadline:
            self.pub.flush()
            time.sleep(0.2)
        log.info("agente parado", extra={"ctx": {
            "published": self.pub.published, "pending_lost": self.pub.pending, "dropped": self.pub.dropped}})

    # ---------- leitura ----------
    def _read_loop(self, transport: Transport, connection_id: str) -> None:
        parser = ThinkGearParser()
        last_data = time.monotonic()
        while not self._stop:
            data = transport.read(1024)
            now = time.monotonic()
            if data:
                last_data = now
            elif now - last_data > self.cfg.read_timeout_s:
                raise TimeoutError(f"nenhum dado por {self.cfg.read_timeout_s}s")

            for pkt in parser.feed(data):
                if "raw" in pkt:
                    self._chunk.append(pkt["raw"])
                    if len(self._chunk) >= self.cfg.chunk_size:
                        self._emit_chunk(connection_id)
                metrics = {k: v for k, v in pkt.items() if k != "raw"}
                if metrics:
                    self._emit_metrics(connection_id, metrics)

            self.pub.flush()
            self._status(parser, connection_id)

    # ---------- eventos ----------
    def _emit_chunk(self, connection_id: str) -> None:
        if not self._chunk:
            return
        n = len(self._chunk)
        end = time.time()
        first_ts = end - (n - 1) / self.cfg.sample_rate_hz  # o headset não manda timestamp
        event = {
            "schema": "eeg.raw.v1",
            "event_id": str(uuid.uuid4()),
            "device_id": self.cfg.device_id,
            "device_model": self.cfg.device_model,
            "session_id": self.session_id,
            "connection_id": connection_id,
            "seq": self.raw_seq,
            "first_sample_index": self.sample_index,
            "acquired_at": iso(first_ts),
            "sample_rate_hz": self.cfg.sample_rate_hz,
            "channels": ["FP1"],
            "samples": [self._chunk],
        }
        self.pub.publish(self.cfg.stream_raw, event)
        self.raw_seq += 1
        self.sample_index += n
        self._chunk = []

    def _emit_metrics(self, connection_id: str, metrics: dict) -> None:
        event = {
            "schema": "eeg.metrics.v1",
            "event_id": str(uuid.uuid4()),
            "device_id": self.cfg.device_id,
            "device_model": self.cfg.device_model,
            "session_id": self.session_id,
            "connection_id": connection_id,
            "seq": self.metrics_seq,
            "acquired_at": iso(time.time()),
            "vendor": "neurosky",
            "poor_signal": metrics.get("poor_signal"),
            "attention": metrics.get("attention"),
            "meditation": metrics.get("meditation"),
            "blink_strength": metrics.get("blink_strength"),
            "bands": metrics.get("bands"),
        }
        self.pub.publish(self.cfg.stream_metrics, event)
        self.metrics_seq += 1

    def _status(self, parser: ThinkGearParser, connection_id: str) -> None:
        now = time.monotonic()
        if now - self._last_status < 10:
            return
        self._last_status = now
        if self.cfg.heartbeat_file:
            Path(self.cfg.heartbeat_file).touch()
        log.info("status", extra={"ctx": {
            "connection_id": connection_id, "packets_ok": parser.packets_ok,
            "checksum_errors": parser.checksum_errors, "raw_seq": self.raw_seq,
            "published": self.pub.published, "pending": self.pub.pending, "dropped": self.pub.dropped}})


def main() -> None:
    setup_logging("acquisition-agent", settings.log_level)
    publisher = BufferedPublisher(settings.redis_url, settings.stream_maxlen, settings.local_buffer_max_messages)
    agent = AcquisitionAgent(settings, publisher)
    signal.signal(signal.SIGINT, agent.stop)
    signal.signal(signal.SIGTERM, agent.stop)
    agent.run()


if __name__ == "__main__":
    main()
