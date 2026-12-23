"""ingestion: consome os streams, valida, deduplica e grava em lote no PostgreSQL.

Garantia de entrega (honesta):
- Redis consumer group + ACK só DEPOIS do COMMIT no banco  => at-least-once.
- UNIQUE + ON CONFLICT DO NOTHING                         => reentrega não duplica.
- Mensagem inválida vai para o dead-letter stream (não trava a fila, não some).
- Se o banco cair, nada é confirmado; ao voltar, reprocessamos as pendentes.
"""
from __future__ import annotations

import json
import logging
import signal
import time
from collections import defaultdict
from pathlib import Path

import redis
from pydantic import ValidationError
from sqlalchemy import create_engine, func, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from .config import settings
from .logging_setup import setup_logging
from .models import (AcquisitionSession, Base, Device, DeviceCommand, DeviceMetric, EegFeature,
                     RawEegChunk)
from .schemas import CommandEvent, FeaturesEvent, MetricsEvent, RawEvent

log = logging.getLogger("ingestion")


# ---------- conversão evento -> linha ----------
def raw_row(e: RawEvent) -> dict:
    return dict(event_id=str(e.event_id), session_id=str(e.session_id), connection_id=str(e.connection_id),
                seq=e.seq, first_sample_index=e.first_sample_index, acquired_at=e.acquired_at,
                sample_rate_hz=e.sample_rate_hz, channels=e.channels, n_samples=len(e.samples[0]),
                samples=e.samples, schema_version=e.schema_)


def metrics_row(e: MetricsEvent) -> dict:
    return dict(event_id=str(e.event_id), session_id=str(e.session_id), connection_id=str(e.connection_id),
                seq=e.seq, acquired_at=e.acquired_at, vendor=e.vendor, poor_signal=e.poor_signal,
                attention=e.attention, meditation=e.meditation, blink_strength=e.blink_strength, bands=e.bands)


def features_row(e: FeaturesEvent) -> dict:
    return dict(event_id=str(e.event_id), session_id=str(e.session_id),
                window_start_sample=e.window_start_sample, window_end_sample=e.window_end_sample,
                window_start_at=e.window_start_at, window_end_at=e.window_end_at,
                processing_version=e.processing_version, processing_params=e.processing_params,
                quality_score=float(e.quality.get("score", 0.0)), quality_usable=bool(e.quality.get("usable")),
                quality_flags=e.quality.get("flags", {}), features=e.features)


def command_row(e: CommandEvent) -> dict:
    return dict(event_id=str(e.event_id), session_id=str(e.session_id) if e.session_id else None,
                device_id=e.device_id, issued_at=e.issued_at, target=e.target, state=e.state, color=e.color,
                intensity=e.intensity, confidence=e.confidence, reason=e.reason[:200],
                decision_version=e.decision_version, payload=e.model_dump(mode="json", by_alias=True))


class Ingestion:
    def __init__(self):
        self.r = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        self.engine = create_engine(settings.database_url, pool_pre_ping=True)
        self.handlers = {
            settings.stream_raw: (RawEvent, RawEegChunk, raw_row),
            settings.stream_metrics: (MetricsEvent, DeviceMetric, metrics_row),
            settings.stream_features: (FeaturesEvent, EegFeature, features_row),
            settings.stream_commands: (CommandEvent, DeviceCommand, command_row),
        }
        self._stop = False
        self._read_pending = True  # ao iniciar, primeiro recupera o que ficou sem ACK
        self.stats = defaultdict(int)
        self._last_status = 0.0

    def stop(self, *_):
        self._stop = True

    # ---------- inicialização ----------
    def wait_for_dependencies(self):
        while not self._stop:
            try:
                self.r.ping()
                with self.engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
                return
            except (redis.RedisError, OperationalError) as exc:
                log.warning("aguardando redis/postgres", extra={"ctx": {"error": str(exc)[:200]}})
                time.sleep(2)

    def setup(self):
        # Fase atual: create_all cria as tabelas que faltam. Na fase de persistência
        # isso será substituído por migrations Alembic versionadas.
        Base.metadata.create_all(self.engine)
        for stream in self.handlers:
            try:
                self.r.xgroup_create(stream, settings.consumer_group, id="0", mkstream=True)
            except redis.ResponseError as exc:
                if "BUSYGROUP" not in str(exc):
                    raise
        log.info("ingestion pronta", extra={"ctx": {"streams": list(self.handlers)}})

    # ---------- loop ----------
    def run(self):
        self.wait_for_dependencies()
        self.setup()
        while not self._stop:
            start_id = "0" if self._read_pending else ">"
            try:
                resp = self.r.xreadgroup(settings.consumer_group, settings.consumer_name,
                                         {s: start_id for s in self.handlers},
                                         count=settings.batch_size, block=settings.block_ms)
            except redis.RedisError as exc:
                log.warning("erro lendo do redis", extra={"ctx": {"error": str(exc)}})
                time.sleep(2)
                continue

            if self._read_pending and not any(msgs for _, msgs in resp or []):
                self._read_pending = False  # pendentes recuperadas: passa a ler só novas

            for stream, messages in resp or []:
                if messages:
                    self.process(stream, messages)
            self.heartbeat()

    def process(self, stream: str, messages: list):
        schema, model, to_row = self.handlers[stream]
        rows, sessions, ids, invalid = [], {}, [], []
        for msg_id, fields in messages:
            ids.append(msg_id)
            try:
                event = schema.model_validate(json.loads(fields["data"]))
            except (KeyError, json.JSONDecodeError, ValidationError) as exc:
                invalid.append((msg_id, fields, str(exc)[:500]))
                continue
            rows.append(to_row(event))
            if getattr(event, "session_id", None):
                sessions[str(event.session_id)] = (event.device_id, getattr(event, "device_model", None))

        try:
            with self.engine.begin() as conn:  # uma transação por lote
                for sid, (device_id, model_name) in sessions.items():
                    conn.execute(insert(Device).values(id=device_id, model=model_name)
                                 .on_conflict_do_nothing(index_elements=["id"]))
                    conn.execute(insert(AcquisitionSession).values(id=sid, device_id=device_id)
                                 .on_conflict_do_update(index_elements=["id"],
                                                        set_={"last_seen_at": func.now()}))
                if rows:
                    result = conn.execute(insert(model).values(rows).on_conflict_do_nothing())
                    self.stats[f"{stream}:inserted"] += result.rowcount or 0
                    self.stats[f"{stream}:duplicates"] += len(rows) - (result.rowcount or 0)
        except SQLAlchemyError as exc:
            log.error("falha ao gravar lote; sem ACK, será reprocessado",
                      extra={"ctx": {"stream": stream, "size": len(rows), "error": str(exc)[:300]}})
            self._read_pending = True
            time.sleep(2)
            return

        for msg_id, fields, error in invalid:
            self.r.xadd(settings.stream_deadletter,
                        {"stream": stream, "msg_id": msg_id, "error": error, "data": fields.get("data", "")},
                        maxlen=10_000, approximate=True)
            log.warning("mensagem inválida -> dead-letter", extra={"ctx": {"stream": stream, "error": error}})
        self.stats[f"{stream}:invalid"] += len(invalid)
        self.r.xack(stream, settings.consumer_group, *ids)

    def heartbeat(self):
        now = time.monotonic()
        if now - self._last_status < 10:
            return
        self._last_status = now
        Path(settings.heartbeat_file).touch()
        log.info("status", extra={"ctx": dict(self.stats)})


def main():
    setup_logging("ingestion", settings.log_level)
    svc = Ingestion()
    signal.signal(signal.SIGINT, svc.stop)
    signal.signal(signal.SIGTERM, svc.stop)
    svc.run()


if __name__ == "__main__":
    main()
