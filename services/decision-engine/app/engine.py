"""Decision Engine: decide SE e QUAL comando pode ser emitido. Lógica pura, sem I/O.

Regras (nesta ordem):
  1. Qualidade ruim por N janelas seguidas -> "sinal_insuficiente" (cor neutra/cinza).
  2. Calibração: as primeiras janelas boas formam a linha de base da pessoa.
  3. Índice = alpha_rel / (alpha_rel + beta_rel), suavizado por EMA, comparado à linha de base (z-score).
  4. Histerese: um novo estado só vale depois de se repetir `stability_windows` vezes.
  5. Ritmo: no máximo 1 comando a cada `min_command_interval_s`; keepalive periódico.
  6. Timeout: sem features por `input_timeout_s` -> "sem_dados".

Os estados descrevem PADRÕES RELATIVOS DE BANDAS para esta pessoa nesta sessão.
Não são emoções, e a "confiança" é heurística, não probabilidade calibrada.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

STATE_CALIBRATING = "calibrando"
STATE_RELAXED = "alpha_predominante"
STATE_ACTIVATED = "beta_predominante"
STATE_NEUTRAL = "neutro"
STATE_BAD_SIGNAL = "sinal_insuficiente"
STATE_NO_DATA = "sem_dados"


@dataclass
class Decision:
    state: str
    color: str
    intensity: float
    confidence: float | None
    reason: str
    inputs: dict


@dataclass
class _Session:
    baseline: list[float] = field(default_factory=list)
    mean: float | None = None
    std: float | None = None
    ema: float | None = None
    bad_streak: int = 0
    current: str = STATE_CALIBRATING
    candidate: str | None = None
    candidate_count: int = 0
    last_input_at: float = 0.0
    last_emit_at: float = -1e9
    last_decision: Decision | None = None
    last_emitted: Decision | None = None
    timed_out: bool = False


class DecisionEngine:
    def __init__(self, cfg):
        self.cfg = cfg
        self.sessions: dict[str, _Session] = {}

    def _colors(self) -> dict[str, str]:
        c = self.cfg
        return {STATE_CALIBRATING: c.color_calibrating, STATE_RELAXED: c.color_relaxed,
                STATE_ACTIVATED: c.color_activated, STATE_NEUTRAL: c.color_neutral,
                STATE_BAD_SIGNAL: c.color_bad_signal, STATE_NO_DATA: c.color_no_data}

    def _decision(self, state: str, intensity: float, confidence, reason: str, inputs: dict) -> Decision:
        return Decision(state, self._colors()[state], round(max(0.0, min(1.0, intensity)), 3),
                        None if confidence is None else round(confidence, 3), reason, inputs)

    # ---------- entrada principal ----------
    def on_features(self, session_id: str, event: dict, now: float) -> Decision | None:
        s = self.sessions.setdefault(session_id, _Session())
        s.last_input_at = now
        s.timed_out = False
        q = event["quality"]
        rel = event["features"]["relative_band_power"]
        inputs = {"quality_score": q["score"], "window_end_at": event["window_end_at"]}

        if not q["usable"]:
            s.bad_streak += 1
            if s.bad_streak >= self.cfg.bad_windows_to_unsafe:
                bad = [k for k, v in q["flags"].items() if v]
                return self._switch(s, self._decision(
                    STATE_BAD_SIGNAL, 0.25, None, "qualidade insuficiente: " + ",".join(bad), inputs), now,
                    force=True)
            return self._keepalive(s, now)
        s.bad_streak = 0

        a, b = rel.get("alpha", 0.0), rel.get("beta", 0.0)
        if a + b <= 0:
            return self._keepalive(s, now)
        index = a / (a + b)
        s.ema = index if s.ema is None else self.cfg.ema_alpha * index + (1 - self.cfg.ema_alpha) * s.ema
        inputs.update(index=round(index, 4), ema=round(s.ema, 4))

        # calibração
        if s.mean is None:
            s.baseline.append(s.ema)
            n = len(s.baseline)
            if n < self.cfg.calibration_windows:
                return self._switch(s, self._decision(
                    STATE_CALIBRATING, 0.3 + 0.5 * n / self.cfg.calibration_windows, None,
                    f"calibrando {n}/{self.cfg.calibration_windows}", inputs), now, force=True)
            s.mean = sum(s.baseline) / n
            var = sum((x - s.mean) ** 2 for x in s.baseline) / max(1, n - 1)
            s.std = max(math.sqrt(var), 0.02)  # piso: evita z enorme se a calibração foi muito estável
            s.current = STATE_NEUTRAL

        z = (s.ema - s.mean) / s.std
        inputs.update(z=round(z, 3), baseline_mean=round(s.mean, 4), baseline_std=round(s.std, 4))
        if z >= self.cfg.z_threshold:
            cand = STATE_RELAXED
        elif z <= -self.cfg.z_threshold:
            cand = STATE_ACTIVATED
        else:
            cand = STATE_NEUTRAL

        # histerese
        if cand == s.current:
            s.candidate, s.candidate_count = None, 0
        elif cand == s.candidate:
            s.candidate_count += 1
        else:
            s.candidate, s.candidate_count = cand, 1
        state = s.current
        if s.candidate and s.candidate_count >= self.cfg.stability_windows:
            state = s.candidate
            s.candidate, s.candidate_count = None, 0

        strength = min(1.0, abs(z) / 3.0)
        intensity = 0.5 if state == STATE_NEUTRAL else 0.45 + 0.55 * strength
        confidence = q["score"] * (min(1.0, abs(z) / (2 * self.cfg.z_threshold))
                                   if state != STATE_NEUTRAL else max(0.0, 1 - abs(z) / self.cfg.z_threshold))
        reason = f"z={z:.2f} (limiar ±{self.cfg.z_threshold})"
        return self._switch(s, self._decision(state, intensity, confidence, reason, inputs), now)

    def on_tick(self, now: float) -> list[tuple[str, Decision]]:
        """Chamado periodicamente: aplica timeout por falta de dados."""
        out = []
        for sid, s in self.sessions.items():
            if not s.timed_out and s.last_input_at and now - s.last_input_at > self.cfg.input_timeout_s:
                s.timed_out = True
                s.current = STATE_NO_DATA
                d = self._decision(STATE_NO_DATA, 0.1, None,
                                   f"sem features há {self.cfg.input_timeout_s}s", {})
                s.last_decision = s.last_emitted = d
                s.last_emit_at = now
                out.append((sid, d))
        return out

    # ---------- ritmo ----------
    def _switch(self, s: _Session, d: Decision, now: float, force: bool = False) -> Decision | None:
        s.current = d.state
        s.last_decision = d
        if now - s.last_emit_at < self.cfg.min_command_interval_s:
            return None  # limite de taxa; o próximo ciclo compara com o último EMITIDO
        prev = s.last_emitted
        changed = (prev is None or d.state != prev.state or abs(d.intensity - prev.intensity) > 0.1)
        if changed or force or now - s.last_emit_at >= self.cfg.keepalive_s:
            s.last_emit_at = now
            s.last_emitted = d
            return d
        return None

    def _keepalive(self, s: _Session, now: float) -> Decision | None:
        if s.last_emitted and now - s.last_emit_at >= self.cfg.keepalive_s:
            s.last_emit_at = now
            return s.last_emitted
        return None
