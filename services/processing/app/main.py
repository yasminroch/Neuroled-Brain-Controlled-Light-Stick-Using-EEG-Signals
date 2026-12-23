"""processing: transforma chunks brutos em janelas com features e qualidade.

- Mantém um buffer por sessão com as últimas `window_s` segundos de amostras.
- A cada `hop_s` segundos de dados novos, calcula uma janela (sobreposição de 75% no padrão).
- Se houver buraco no first_sample_index (amostras perdidas), zera o buffer: nunca
  "cola" pedaços não contíguos numa mesma janela.
- Publica eeg.features.v1 com processing_version e todos os parâmetros usados.
"""
from __future__ import annotations

import json
import logging
import signal
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import redis

from . import dsp
from .config import settings
from .logging_setup import setup_logging
from .quality import assess

log = logging.getLogger("processing")


@dataclass
class SessionState:
    fs: int
    window_n: int
    hop_n: int
    samples: deque = field(default_factory=deque)
    next_index: int | None = None
    since_last_window: int = 0
    last_poor_signal: int | None = None
    last_metrics_at: float | None = None
    gap_until_index: int = -1
    windows: int = 0
    gaps: int = 0
    connection_id: str | None = None
    # referência de tempo: índice de amostra -> instante (do chunk mais recente)
    ref_index: int = 0
    ref_time: datetime | None = None


class Processing:
    def __init__(self):
        self.r = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        self.sessions: dict[str, SessionState] = {}
        self.latest_poor: dict[str, tuple[int, float]] = {}
        self._stop = False
        self._last_status = 0.0

    def stop(self, *_):
        self._stop = True

    def params(self, fs: int) -> dsp.FilterParams:
        return dsp.FilterParams(fs=float(fs), bandpass_low=settings.bandpass_low_hz,
                                bandpass_high=settings.bandpass_high_hz, order=settings.bandpass_order,
                                notch_hz=settings.notch_hz, notch_q=settings.notch_q)

    def setup(self):
        while not self._stop:
            try:
                self.r.ping()
                break
            except redis.RedisError as exc:
                log.warning("aguardando redis", extra={"ctx": {"error": str(exc)}})
                time.sleep(2)
        for stream in (settings.stream_raw, settings.stream_metrics):
            try:
                # "$": tempo real — não reprocessa histórico antigo ao subir pela 1ª vez
                self.r.xgroup_create(stream, settings.consumer_group, id="$", mkstream=True)
            except redis.ResponseError as exc:
                if "BUSYGROUP" not in str(exc):
                    raise

    def run(self):
        self.setup()
        log.info("processing pronto", extra={"ctx": {"version": settings.processing_version}})
        while not self._stop:
            try:
                resp = self.r.xreadgroup(settings.consumer_group, settings.consumer_name,
                                         {settings.stream_raw: ">", settings.stream_metrics: ">"},
                                         count=100, block=1000)
            except redis.RedisError as exc:
                log.warning("erro lendo do redis", extra={"ctx": {"error": str(exc)}})
                time.sleep(2)
                continue
            for stream, messages in resp or []:
                ids = []
                for msg_id, fields in messages:
                    ids.append(msg_id)
                    try:
                        event = json.loads(fields["data"])
                        if stream == settings.stream_metrics:
                            self.on_metrics(event)
                        else:
                            self.on_raw(event)
                    except Exception:
                        log.exception("falha processando mensagem", extra={"ctx": {"msg_id": msg_id}})
                if ids:
                    self.r.xack(stream, settings.consumer_group, *ids)
            self.heartbeat()

    # ---------- handlers ----------
    def on_metrics(self, e: dict):
        if e.get("poor_signal") is None:
            return  # pacote só com piscada, por exemplo
        self.latest_poor[e["session_id"]] = (e["poor_signal"], time.monotonic())
        st = self.sessions.get(e["session_id"])
        if st is not None:
            st.last_poor_signal, st.last_metrics_at = self.latest_poor[e["session_id"]]

    def on_raw(self, e: dict):
        if e.get("schema") != "eeg.raw.v1":
            return
        fs = int(e["sample_rate_hz"])
        sid = e["session_id"]
        st = self.sessions.get(sid)
        if st is None or st.fs != fs:
            st = SessionState(fs=fs, window_n=int(settings.window_s * fs), hop_n=int(settings.hop_s * fs))
            if sid in self.latest_poor:
                st.last_poor_signal, st.last_metrics_at = self.latest_poor[sid]
            self.sessions[sid] = st

        samples = e["samples"][settings.channel_index]
        first = int(e["first_sample_index"])
        reconnected = st.connection_id is not None and e.get("connection_id") != st.connection_id
        if reconnected or (st.next_index is not None and first != st.next_index):
            st.gaps += 1
            log.warning("lacuna no sinal (perda ou reconexão): reiniciando janela", extra={"ctx": {
                "session_id": sid, "expected": st.next_index, "got": first, "reconnected": reconnected}})
            st.samples.clear()
            st.since_last_window = 0
            st.gap_until_index = first + st.window_n  # janelas que tocam a lacuna recebem flag
        st.next_index = first + len(samples)
        st.connection_id = e.get("connection_id")
        st.ref_index = first
        st.ref_time = datetime.fromisoformat(e["acquired_at"])

        st.samples.extend(samples)
        while len(st.samples) > st.window_n:
            st.samples.popleft()
        st.since_last_window += len(samples)
        if len(st.samples) == st.window_n and st.since_last_window >= st.hop_n:
            self._emit_window(sid, e, st)

    def _emit_window(self, sid: str, e: dict, st: SessionState):
        end_index = st.next_index  # exclusivo
        start_index = end_index - st.window_n
        raw = np.fromiter(st.samples, dtype=float, count=st.window_n)
        fs = st.fs
        p = self.params(fs)
        clean = dsp.preprocess(raw, p)
        absolute, relative, total = dsp.band_powers(clean, fs, (p.bandpass_low, p.bandpass_high))
        metrics_age = None if st.last_metrics_at is None else time.monotonic() - st.last_metrics_at
        quality = assess(raw, st.last_poor_signal, metrics_age, start_index < st.gap_until_index, settings)

        t_end = st.ref_time + timedelta(seconds=(end_index - 1 - st.ref_index) / fs)
        t_start = t_end - timedelta(seconds=(st.window_n - 1) / fs)
        event = {
            "schema": "eeg.features.v1",
            "event_id": str(uuid.uuid4()),
            "device_id": e["device_id"],
            "session_id": sid,
            "window_start_sample": start_index,
            "window_end_sample": end_index,
            "window_start_at": t_start.isoformat(),
            "window_end_at": t_end.isoformat(),
            "sample_rate_hz": fs,
            "processing_version": settings.processing_version,
            "processing_params": {
                "window_s": settings.window_s, "hop_s": settings.hop_s,
                "bandpass_hz": [p.bandpass_low, p.bandpass_high], "bandpass_order": p.order,
                "notch_hz": p.notch_hz, "notch_q": p.notch_q, "psd": "welch-1s", "bands": dsp.BANDS,
            },
            "quality": quality,
            "features": {
                "time_raw": dsp.time_features(raw),
                "time_filtered": dsp.time_features(clean),
                "band_power": absolute,
                "relative_band_power": relative,
                "total_power": total,
            },
        }
        self.r.xadd(settings.stream_features, {"data": json.dumps(event)},
                    maxlen=settings.stream_maxlen, approximate=True)
        st.windows += 1
        st.since_last_window = 0

    def heartbeat(self):
        now = time.monotonic()
        if now - self._last_status < 10:
            return
        self._last_status = now
        Path(settings.heartbeat_file).touch()
        log.info("status", extra={"ctx": {
            "sessions": {sid: {"windows": s.windows, "gaps": s.gaps} for sid, s in self.sessions.items()}}})


def main():
    setup_logging("processing", settings.log_level)
    svc = Processing()
    signal.signal(signal.SIGINT, svc.stop)
    signal.signal(signal.SIGTERM, svc.stop)
    svc.run()


if __name__ == "__main__":
    main()
