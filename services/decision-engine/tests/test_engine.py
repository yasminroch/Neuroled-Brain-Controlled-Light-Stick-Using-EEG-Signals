from app.config import Settings
from app.engine import (STATE_ACTIVATED, STATE_BAD_SIGNAL, STATE_CALIBRATING, STATE_NO_DATA,
                        STATE_RELAXED, DecisionEngine)


def feat(alpha, beta, usable=True, score=1.0):
    return {"window_end_at": "2026-01-01T00:00:00+00:00",
            "quality": {"usable": usable, "score": score, "flags": {"poor_contact": not usable}},
            "features": {"relative_band_power": {"alpha": alpha, "beta": beta}}}


def cfg(**kw):
    base = dict(calibration_windows=5, stability_windows=2, min_command_interval_s=0, keepalive_s=100)
    base.update(kw)
    return Settings(**base)


def run(engine, events, t0=0.0):
    out = []
    for i, e in enumerate(events):
        d = engine.on_features("s1", e, t0 + i * 0.5)
        if d:
            out.append(d.state)
    return out


def test_calibrates_then_detects_alpha_and_beta():
    eng = DecisionEngine(cfg())
    calib = [feat(0.30 + 0.01 * (i % 2), 0.30) for i in range(5)]
    states = run(eng, calib + [feat(0.6, 0.1)] * 4 + [feat(0.05, 0.6)] * 8)
    assert states[0] == STATE_CALIBRATING
    assert STATE_RELAXED in states
    assert states[-1] == STATE_ACTIVATED


def test_hysteresis_ignores_single_spike():
    eng = DecisionEngine(cfg(ema_alpha=1.0))
    calib = [feat(0.30 + 0.01 * (i % 2), 0.30) for i in range(5)]
    states = run(eng, calib + [feat(0.9, 0.05)] + [feat(0.305, 0.30)] * 3)
    assert STATE_RELAXED not in states


def test_bad_quality_goes_to_safe_state():
    eng = DecisionEngine(cfg())
    states = run(eng, [feat(0.3, 0.3)] * 6 + [feat(0.3, 0.3, usable=False, score=0.1)] * 2)
    assert states[-1] == STATE_BAD_SIGNAL


def test_timeout_emits_no_data():
    eng = DecisionEngine(cfg(input_timeout_s=3))
    eng.on_features("s1", feat(0.3, 0.3), 1.0)
    assert eng.on_tick(2.0) == []
    [(sid, d)] = eng.on_tick(5.0)
    assert d.state == STATE_NO_DATA
