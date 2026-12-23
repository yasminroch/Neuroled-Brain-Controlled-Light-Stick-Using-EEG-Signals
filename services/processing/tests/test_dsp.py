import numpy as np
import pytest

from app import dsp
from app.config import Settings
from app.quality import assess

FS = 512
P = dsp.FilterParams(fs=FS, bandpass_low=1, bandpass_high=45, order=4, notch_hz=60, notch_q=30)
t = np.arange(2 * FS) / FS


def test_alpha_sine_dominates_alpha_band():
    x = 50 * np.sin(2 * np.pi * 10 * t) + np.random.default_rng(0).normal(0, 2, t.size)
    _, rel, _ = dsp.band_powers(dsp.preprocess(x, P), FS)
    assert rel["alpha"] > 0.8
    assert max(rel, key=rel.get) == "alpha"


def test_notch_removes_mains_noise():
    x = 20 * np.sin(2 * np.pi * 10 * t) + 80 * np.sin(2 * np.pi * 60 * t)
    y = dsp.preprocess(x, P)
    f = np.fft.rfftfreq(y.size, 1 / FS)
    spec = np.abs(np.fft.rfft(y))
    assert spec[np.argmin(abs(f - 60))] < 0.05 * spec[np.argmin(abs(f - 10))]


def test_invalid_filter_rejected():
    with pytest.raises(ValueError):
        dsp.preprocess(np.zeros(1024), dsp.FilterParams(fs=64, bandpass_low=1, bandpass_high=45,
                                                         order=4, notch_hz=0, notch_q=30))


def test_quality_flags():
    cfg = Settings()
    clean = 50 * np.sin(2 * np.pi * 10 * t)
    assert assess(clean, 0, 0.5, False, cfg)["usable"] is True
    assert assess(clean, 200, 0.5, False, cfg)["score"] == 0.0
    assert assess(np.zeros(t.size), 0, 0.5, False, cfg)["flags"]["flatline"] is True
    spiky = clean.copy()
    spiky[100] = 1500
    q = assess(spiky, 0, 0.5, False, cfg)
    assert q["flags"]["high_amplitude"] and not q["usable"]
