"""decision-engine: consome features, aplica regras de segurança e publica comandos.

Nenhum comando é emitido só porque "o sinal mudou": passa por qualidade, calibração,
histerese, limite de taxa e timeout (ver engine.py).
"""
from __future__ import annotations

import json
import logging
import signal
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import redis

from .config import settings
from .engine import Decision, DecisionEngine
from .logging_setup import setup_logging

log = logging.getLogger("decision")


class DecisionService:
    def __init__(self):
        self.r = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        self.engine = DecisionEngine(settings)
        self.device_of: dict[str, str] = {}
        self._stop = False
        self._last_status = 0.0
        self.emitted = 0
        self.stale_dropped = 0

    def stop(self, *_):
        self._stop = True

    def setup(self):
        while not self._stop:
            try:
                self.r.ping()
                break
            except redis.RedisError as exc:
                log.warning("aguardando redis", extra={"ctx": {"error": str(exc)}})
                time.sleep(2)
        try:
            self.r.xgroup_create(settings.stream_features, settings.consumer_group, id="$", mkstream=True)
        except redis.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def publish(self, session_id: str, d: Decision):
        event = {
            "schema": "device.command.v1",
            "event_id": str(uuid.uuid4()),
            "issued_at": datetime.now(timezone.utc).isoformat(),
            "device_id": self.device_of.get(session_id, "unknown"),
            "session_id": session_id,
            "target": settings.target,
            "state": d.state,
            "color": d.color,
            "intensity": d.intensity,
            "transition_ms": 600,
            "ttl_ms": settings.command_ttl_ms,
            "confidence": d.confidence,
            "reason": d.reason,
            "decision_version": settings.decision_version,
            "inputs": d.inputs,
        }
        self.r.xadd(settings.stream_commands, {"data": json.dumps(event)},
                    maxlen=settings.stream_maxlen, approximate=True)
        self.emitted += 1

    def run(self):
        self.setup()
        log.info("decision-engine pronto", extra={"ctx": {"version": settings.decision_version}})
        while not self._stop:
            try:
                resp = self.r.xreadgroup(settings.consumer_group, settings.consumer_name,
                                         {settings.stream_features: ">"}, count=50, block=500)
            except redis.RedisError as exc:
                log.warning("erro lendo do redis", extra={"ctx": {"error": str(exc)}})
                time.sleep(2)
                continue
            now = time.monotonic()
            for stream, messages in resp or []:
                for msg_id, fields in messages:
                    try:
                        e = json.loads(fields["data"])
                        age = (datetime.now(timezone.utc) -
                               datetime.fromisoformat(e["window_end_at"])).total_seconds()
                        if age > settings.max_feature_age_s:
                            self.stale_dropped += 1  # backlog antigo não vira comando "ao vivo"
                            continue
                        self.device_of[e["session_id"]] = e["device_id"]
                        d = self.engine.on_features(e["session_id"], e, now)
                        if d:
                            self.publish(e["session_id"], d)
                    except Exception:
                        log.exception("falha processando features", extra={"ctx": {"msg_id": msg_id}})
                    finally:
                        self.r.xack(stream, settings.consumer_group, msg_id)
            for sid, d in self.engine.on_tick(time.monotonic()):
                log.warning("timeout de entrada: estado seguro", extra={"ctx": {"session_id": sid}})
                self.publish(sid, d)
            self.heartbeat()

    def heartbeat(self):
        now = time.monotonic()
        if now - self._last_status < 10:
            return
        self._last_status = now
        Path(settings.heartbeat_file).touch()
        log.info("status", extra={"ctx": {"emitted": self.emitted, "stale_dropped": self.stale_dropped,
                                          "states": {k: s.current for k, s in self.engine.sessions.items()}}})


def main():
    setup_logging("decision-engine", settings.log_level)
    svc = DecisionService()
    signal.signal(signal.SIGINT, svc.stop)
    signal.signal(signal.SIGTERM, svc.stop)
    svc.run()


if __name__ == "__main__":
    main()
