"""Publicação no Redis Streams com buffer local.

Se o Redis cair, as mensagens ficam numa fila em memória e são reenviadas quando ele voltar.
Se a fila encher, descartamos as MAIS ANTIGAS e contamos quantas (backpressure explícito,
nunca silencioso). Reenvio pode gerar duplicata — a ingestão é idempotente por (session_id, seq).
"""
from __future__ import annotations

import json
import logging
import time
from collections import deque
from itertools import islice

import redis

log = logging.getLogger("publisher")


class BufferedPublisher:
    def __init__(self, redis_url: str, stream_maxlen: int, buffer_max: int):
        self._r = redis.Redis.from_url(redis_url, socket_timeout=2, socket_connect_timeout=2)
        self._maxlen = stream_maxlen
        self._buf: deque[tuple[str, str]] = deque()
        self._buffer_max = buffer_max
        self._retry_at = 0.0
        self.dropped = 0
        self.published = 0
        self._was_down = False

    @property
    def pending(self) -> int:
        return len(self._buf)

    def publish(self, stream: str, event: dict) -> None:
        if len(self._buf) >= self._buffer_max:
            self._buf.popleft()
            self.dropped += 1
            if self.dropped % 100 == 1:
                log.error("buffer local cheio: descartando mensagens antigas",
                          extra={"ctx": {"dropped_total": self.dropped}})
        self._buf.append((stream, json.dumps(event, separators=(",", ":"))))

    def flush(self) -> None:
        if not self._buf or time.monotonic() < self._retry_at:
            return
        items = list(islice(self._buf, 0, 500))
        try:
            pipe = self._r.pipeline(transaction=False)
            for stream, data in items:
                pipe.xadd(stream, {"data": data}, maxlen=self._maxlen, approximate=True)
            pipe.execute()
        except redis.RedisError as exc:
            self._retry_at = time.monotonic() + 2.0
            if not self._was_down:
                log.warning("redis indisponível; guardando no buffer local",
                            extra={"ctx": {"error": str(exc), "pending": len(self._buf)}})
            self._was_down = True
            return
        for _ in items:
            self._buf.popleft()
        self.published += len(items)
        if self._was_down:
            log.info("redis de volta; buffer sendo esvaziado", extra={"ctx": {"pending": len(self._buf)}})
            self._was_down = False
