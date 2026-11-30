"""Flood stack (XGBoost + persistence) live inference and the AQI model's declared target."""
from datetime import date


def _inputs(today, discharge_today):
    days = [date.fromordinal(today.toordinal() - i).isoformat() for i in range(16)]
    return {"rain": {d: 5.0 for d in days}, "soil": {d: 0.3 for d in days},
            "discharge": {d: discharge_today - i for i, d in enumerate(days)}}


def test_flood_stack_flags_persistence_plainly():
    from app.climate import flood
    thr = flood._load()["thresholds"]["nizamabad"]
    today = date(2026, 8, 10)
    wet, _ = flood.features_for(_inputs(today, thr * 3), today)
    dry, _ = flood.features_for(_inputs(today, thr * 0.1), today)
    hi, lo = flood.predict("nizamabad", wet), flood.predict("nizamabad", dry)
    for h in flood.HORIZONS:
        assert hi[h]["flooded_today"] and hi[h]["persistence_note"]["en"].startswith("The river is already above")
        assert not lo[h]["flooded_today"] and lo[h]["persistence_note"] is None
        assert hi[h]["probability"] > lo[h]["probability"]
        assert hi[h]["warning"] == (hi[h]["probability"] >= hi[h]["warning_threshold"])
        assert len(hi[h]["factors"]) == 3 and all(f["feature"] in flood.LABELS for f in hi[h]["factors"])


def test_flood_risk_uses_validated_warning_threshold():
    from app.climate import flood
    assert flood.risk_level(0.2, 0.14) == "medium" and flood.risk_level(0.1, 0.14) == "low"
    assert flood.risk_level(0.6, 0.14) == "high"


def test_flood_stored_metrics_beat_persistence():
    from app.climate import flood
    rows = {(r["Horizon"], r["Model"].split(" (")[0]): r["F2-Score"] for r in flood.metrics()}
    for h in flood.HORIZONS:
        assert rows[(h, "XGBoost + persistence stack")] > rows[(h, "Naive Baseline")]


def test_aqi_declares_cams_target():
    from app.climate import aqi_model
    info = aqi_model.info()
    if info.get("available"):
        assert info["target"] == "CAMS model estimate (not station measurements)"
