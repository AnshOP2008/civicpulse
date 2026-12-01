"""Flood replay and what-if, on the same model the live forecast uses (climate/flood.py).

Replay: the July 2022 Godavari flood at Bhadradri Kothagudem (Bhadrachalam), day by day. Each day's forecast uses
only data up to that day (the stored daily series in data/climate/all_districts.csv: ERA5 rain and soil moisture,
GloFAS river discharge). It reports when the 72 h forecast first crossed the warning threshold and the "high" band
before the river went above the district's flood level, and the lead time to the peak. July 2022 falls in the
model's held-out test period (2022 onwards), so this is not a replay of training data.

What-if: start from a real day's inputs and scale rain, river flow and soil wetness; returns the model's 24/48/72 h
probabilities. It shows how the model reacts; it is not a forecast."""
import csv
import threading
from functools import lru_cache
from datetime import date, timedelta

from ..core.config import DATA_DIR
from . import flood

EVENTS = {
    "godavari_2022": {"district": "bhadradri_kothagudem", "start": "2022-07-01", "end": "2022-07-25",
                      "title": {"en": "Godavari flood, July 2022 — Bhadrachalam",
                                "hi": "गोदावरी बाढ़, जुलाई 2022 — भद्राचलम",
                                "te": "గోదావరి వరదలు, జూలై 2022 — భద్రాచలం",
                                "ur": "گوداوری سیلاب، جولائی 2022 — بھدراچلم"}},
}
_series: dict | None = None
_lock = threading.Lock()


def _load() -> dict:
    """district -> {"rain": {day: mm}, "soil": {day: m3/m3}, "discharge": {day: m3/s}}"""
    global _series
    with _lock:
        if _series is None:
            out: dict = {}
            with open(DATA_DIR / "climate" / "all_districts.csv", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    s = out.setdefault(r["district_slug"], {"rain": {}, "soil": {}, "discharge": {}})
                    for k, col in (("rain", "precip_mm"), ("soil", "soil_moisture"), ("discharge", "river_discharge")):
                        if r[col] not in ("", None):
                            s[k][r["date"]] = float(r[col])
            _series = out
    return _series


def _day(slug: str, d: date, scale: dict | None = None) -> tuple[dict, dict]:
    """(named inputs, model output) for one day, optionally with scaled inputs (what-if)."""
    s = _load()[slug]
    if scale:
        s = {"rain": {k: v * scale.get("rain", 1.0) for k, v in s["rain"].items()},
             "soil": {k: min(0.6, v * scale.get("soil", 1.0)) for k, v in s["soil"].items()},
             "discharge": {k: v * scale.get("flow", 1.0) for k, v in s["discharge"].items()}}
    values, named = flood.features_for(s, d)
    return named, flood.predict(slug, values)


@lru_cache(maxsize=4)          # stored history: the answer never changes while the app runs
def replay(event: str = "godavari_2022") -> dict:
    ev = EVENTS[event]
    slug = ev["district"]
    thr = flood._load()["thresholds"][slug]
    warn72 = flood._load()["rules"]["horizons"]["72h"]["params"].get("t", 0.5)
    d, end = date.fromisoformat(ev["start"]), date.fromisoformat(ev["end"])
    days = []
    while d <= end:
        named, out = _day(slug, d)
        days.append({"date": d.isoformat(), "rain_mm": round(named["precip_roll_1d"], 1),
                     "discharge_m3s": round(named["river_discharge"], 2), "above_flood_level": named["river_discharge"] > thr,
                     "p24": out["24h"]["probability"], "p48": out["48h"]["probability"], "p72": out["72h"]["probability"],
                     "risk72": out["72h"]["risk"], "factors72": out["72h"]["factors"]})
        d += timedelta(days=1)
    peak = max(days, key=lambda x: x["discharge_m3s"])
    first_above = next((x for x in days if x["above_flood_level"]), None)

    def first(pred):
        return next((x for x in days if pred(x) and (first_above is None or x["date"] < first_above["date"])), None)
    w, h = first(lambda x: x["p72"] >= warn72), first(lambda x: x["p72"] >= flood.HIGH)

    def lead(x, to):
        return (date.fromisoformat(to["date"]) - date.fromisoformat(x["date"])).days if x and to else None
    return {"event": event, "title": ev["title"], "district": slug, "district_name": flood.DISTRICTS[slug]["name"],
            "flood_level_m3s": thr, "warning_threshold_72h": warn72, "high_threshold": flood.HIGH, "days": days,
            "peak": {"date": peak["date"], "discharge_m3s": peak["discharge_m3s"]},
            "first_above_flood_level": first_above and first_above["date"],
            "first_warning": w and {"date": w["date"], "p72": w["p72"], "days_before_peak": lead(w, peak),
                                    "days_before_flood_level": lead(w, first_above)},
            "first_high": h and {"date": h["date"], "p72": h["p72"], "days_before_peak": lead(h, peak),
                                 "days_before_flood_level": lead(h, first_above)},
            "in_test_period": True,
            "source": "ERA5 rain and soil moisture, GloFAS river discharge (Open-Meteo), stored daily series",
            "note": "GloFAS discharge is a modelled ~5 km grid, not the Bhadrachalam gauge; dates can differ from "
                    "the gauge peak by a day or two."}


def what_if(district: str, on: str | None, rain: float, flow: float, soil: float) -> dict:
    s = _load()[district]
    last = max(s["discharge"])
    d = date.fromisoformat(on) if on else date.fromisoformat(last)
    base_named, base = _day(district, d)
    named, out = _day(district, d, {"rain": rain, "flow": flow, "soil": soil})
    pick = lambda o: {h: {"probability": o[h]["probability"], "risk": o[h]["risk"]} for h in flood.HORIZONS}  # noqa: E731
    return {"district": district, "date": d.isoformat(), "scale": {"rain": rain, "flow": flow, "soil": soil},
            "baseline": pick(base), "scenario": pick(out),
            "inputs": {k: round(named[k], 2) for k in ("precip_roll_1d", "precip_roll_7d", "river_discharge", "soil_moisture")},
            "baseline_inputs": {k: round(base_named[k], 2) for k in ("precip_roll_1d", "precip_roll_7d", "river_discharge", "soil_moisture")},
            "flood_level_m3s": flood._load()["thresholds"][district],
            "note": "Scaled inputs from a real day, run through the flood model. Shows how the model reacts; not a forecast."}
