"""Qualidade do sinal por janela: regras determinísticas e explicáveis.

Cada regra liga uma flag. As flags NÃO dizem qual é o artefato (piscada, músculo, movimento);
dizem só que a janela tem características incompatíveis com EEG limpo. O score (0-1)
combina as flags, e usable = score >= mínimo configurado.
"""
from __future__ import annotations

import numpy as np


def assess(raw: np.ndarray, poor_signal: int | None, metrics_age_s: float | None,
           recent_gap: bool, cfg) -> dict:
    raw = np.asarray(raw, dtype=float)
    flags = {
        "no_contact": poor_signal is not None and poor_signal >= 200,
        "poor_contact": poor_signal is not None and poor_signal >= cfg.quality_poor_signal_threshold,
        "metrics_stale": metrics_age_s is None or metrics_age_s > cfg.quality_metrics_stale_s,
        "saturated": bool(np.mean(np.abs(raw) >= cfg.quality_saturation_level) > 0.01),
        "high_amplitude": bool(np.ptp(raw) > cfg.quality_max_ptp),
        "flatline": bool(np.std(raw) < cfg.quality_min_std),
        "recent_gap": recent_gap,
        "non_finite": bool(not np.all(np.isfinite(raw))),
    }
    score = 1.0
    if flags["no_contact"] or flags["flatline"] or flags["non_finite"]:
        score = 0.0
    else:
        if flags["poor_contact"]:
            score *= 0.3
        if flags["saturated"]:
            score *= 0.2
        if flags["high_amplitude"]:
            score *= 0.4
        if flags["metrics_stale"]:
            score *= 0.7
        if flags["recent_gap"]:
            score *= 0.7
    return {
        "score": round(score, 3),
        "usable": score >= cfg.quality_min_score,
        "flags": flags,
        "poor_signal": poor_signal,
    }
