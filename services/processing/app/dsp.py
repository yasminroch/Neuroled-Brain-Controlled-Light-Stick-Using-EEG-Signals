"""Processamento digital de sinais (puro: arrays entram, números saem).

Pipeline por janela:
    detrend linear -> notch (rede elétrica) -> band-pass -> Welch PSD -> potência por banda

Os filtros são aplicados com sosfiltfilt (fase zero) sobre a janela inteira.
Bandas usadas (convenção comum, não universal):
    delta 1-4 | theta 4-8 | alpha 8-13 | beta 13-30 | gamma 30-45 Hz
Gamma em EEG de testa é muito contaminada por músculo: trate com cautela.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy import signal

BANDS: dict[str, tuple[float, float]] = {
    "delta": (1.0, 4.0),
    "theta": (4.0, 8.0),
    "alpha": (8.0, 13.0),
    "beta": (13.0, 30.0),
    "gamma": (30.0, 45.0),
}


@dataclass(frozen=True)
class FilterParams:
    fs: float
    bandpass_low: float
    bandpass_high: float
    order: int
    notch_hz: float
    notch_q: float

    def validate(self) -> None:
        nyq = self.fs / 2
        if not 0 < self.bandpass_low < self.bandpass_high < nyq:
            raise ValueError(f"band-pass inválido para fs={self.fs}: precisa 0 < low < high < {nyq}")
        if self.notch_hz and not 0 < self.notch_hz < nyq:
            raise ValueError(f"notch {self.notch_hz} Hz fora do intervalo (0, {nyq})")


@lru_cache(maxsize=16)
def _filters(p: FilterParams):
    p.validate()
    bp = signal.butter(p.order, [p.bandpass_low, p.bandpass_high], btype="bandpass", fs=p.fs, output="sos")
    notch = None
    if p.notch_hz:
        b, a = signal.iirnotch(p.notch_hz, p.notch_q, fs=p.fs)
        notch = signal.tf2sos(b, a)
    return bp, notch


def preprocess(x: np.ndarray, p: FilterParams) -> np.ndarray:
    bp, notch = _filters(p)
    y = signal.detrend(np.asarray(x, dtype=float), type="linear")
    if notch is not None:
        y = signal.sosfiltfilt(notch, y)
    return signal.sosfiltfilt(bp, y)


def time_features(x: np.ndarray) -> dict[str, float]:
    x = np.asarray(x, dtype=float)
    return {
        "mean": float(np.mean(x)),
        "std": float(np.std(x)),
        "variance": float(np.var(x)),
        "rms": float(np.sqrt(np.mean(x ** 2))),
        "ptp": float(np.ptp(x)),
    }


def band_powers(x: np.ndarray, fs: float, total_range: tuple[float, float] = (1.0, 45.0)):
    nperseg = int(min(len(x), fs))  # segmentos de 1 s => resolução de 1 Hz
    freqs, psd = signal.welch(x, fs=fs, nperseg=nperseg)

    def power(lo: float, hi: float) -> float:
        mask = (freqs >= lo) & (freqs < hi)
        return float(np.trapezoid(psd[mask], freqs[mask])) if mask.sum() > 1 else 0.0

    absolute = {name: power(lo, hi) for name, (lo, hi) in BANDS.items()}
    total = power(*total_range)
    relative = {name: (v / total if total > 0 else 0.0) for name, v in absolute.items()}
    return absolute, relative, total
