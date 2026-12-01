"""Flood early warning for four Godavari-basin districts (Telangana), 24/48/72 hours ahead.

Per horizon: an XGBoost classifier over the 12 hydro-meteorological features plus five persistence-type features
(discharge relative to the district's flood level, days above it, already flooded today), stacked with a logistic
regression on [flooded today, model logit]. The plain XGBoost lost to persistence ("flooded today -> flooded
tomorrow") at 24 h; the stack was selected on validation 2020–2021 at every horizon and beats persistence on the
2022-01-01 → 2026-11-22 test (ml/flood/hybrid.py; metrics in ml/models/flood/metrics.csv). Trained on 2015–2021 daily
data (Open-Meteo ERA5 rainfall and 0–7 cm soil moisture, GloFAS river discharge). A "flood event" is river discharge
above the district's 95th-percentile training discharge. Each prediction carries its top contributing factors
(XGBoost TreeSHAP contributions) and says plainly when the river is already above flood level."""
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from urllib.parse import urlencode

import numpy as np

from ..core.config import MODELS_DIR
from .providers import TZ, cached, fetch_json, now_iso

log = logging.getLogger("app.flood")
FLOOD_DIR = MODELS_DIR / "flood"
HORIZONS = ("24h", "48h", "72h")
DISTRICTS = {
    "bhadradri_kothagudem": {"name": {"en": "Bhadradri Kothagudem (Bhadrachalam)", "hi": "भद्राद्री कोठागुडेम (भद्राचलम)"}, "lat": 17.55, "lng": 80.62},
    "mulugu": {"name": {"en": "Mulugu (Eturnagaram)", "hi": "मुलुगु (एटूरनगरम)"}, "lat": 18.19, "lng": 80.00},
    "nizamabad": {"name": {"en": "Nizamabad (Sriram Sagar)", "hi": "निज़ामाबाद (श्रीराम सागर)"}, "lat": 18.67, "lng": 78.09},
    "adilabad": {"name": {"en": "Adilabad (Kadam)", "hi": "आदिलाबाद (कदम)"}, "lat": 19.67, "lng": 78.53},
}
LABELS = {
    "precip_roll_1d": {"en": "Rain in the last 24 hours", "hi": "पिछले 24 घंटों की बारिश"},
    "precip_roll_3d": {"en": "Rain over 3 days", "hi": "3 दिनों की बारिश"},
    "precip_roll_7d": {"en": "Rain over 7 days", "hi": "7 दिनों की बारिश"},
    "precip_roll_14d": {"en": "Rain over 14 days", "hi": "14 दिनों की बारिश"},
    "soil_moisture": {"en": "Soil wetness", "hi": "मिट्टी की नमी"},
    "soil_moisture_diff_3d": {"en": "Soil wetting in 3 days", "hi": "3 दिनों में मिट्टी का भीगना"},
    "river_discharge": {"en": "River flow today", "hi": "आज नदी का बहाव"},
    "river_discharge_lag_1d": {"en": "River flow yesterday", "hi": "कल नदी का बहाव"},
    "river_discharge_lag_2d": {"en": "River flow 2 days ago", "hi": "2 दिन पहले नदी का बहाव"},
    "river_discharge_lag_3d": {"en": "River flow 3 days ago", "hi": "3 दिन पहले नदी का बहाव"},
    "river_discharge_diff_1d": {"en": "Change in river flow", "hi": "नदी के बहाव में बदलाव"},
    "month": {"en": "Season (monsoon timing)", "hi": "मौसम (मानसून का समय)"},
    "q_ratio": {"en": "River flow vs flood level today", "hi": "आज बाढ़ स्तर की तुलना में नदी का बहाव"},
    "q_ratio_lag_1d": {"en": "River flow vs flood level yesterday", "hi": "कल बाढ़ स्तर की तुलना में नदी का बहाव"},
    "days_above_4d": {"en": "Days above flood level (last 4)", "hi": "बाढ़ स्तर से ऊपर के दिन (पिछले 4)"},
    "flood_today": {"en": "Already above flood level today", "hi": "आज पहले से बाढ़ स्तर से ऊपर"},
    "q_diff_ratio": {"en": "Rise in river flow vs flood level", "hi": "बाढ़ स्तर की तुलना में बहाव में वृद्धि"},
}
PERSISTENCE_NOTE = {"en": "The river is already above flood level today; floods usually last more than a day, so this "
                          "raises the forecast on its own.",
                    "hi": "नदी आज पहले से बाढ़ स्तर से ऊपर है; बाढ़ आमतौर पर एक दिन से ज़्यादा रहती है, इसलिए यह अपने आप "
                          "पूर्वानुमान बढ़ाता है।"}
HIGH = 0.60       # "high" band; "medium" starts at each horizon's validated warning threshold (decision_rules.json)
_models: dict | None = None
_lock = threading.Lock()


def _load():
    global _models
    with _lock:
        if _models is None:
            import joblib
            feats = json.loads((FLOOD_DIR / "features.json").read_text(encoding="utf-8"))
            thresholds = json.loads((FLOOD_DIR / "thresholds.json").read_text(encoding="utf-8"))
            rules = json.loads((FLOOD_DIR / "decision_rules.json").read_text(encoding="utf-8"))
            clf = {h: joblib.load(FLOOD_DIR / f"flood_{h}_{r['base']}.joblib") for h, r in rules["horizons"].items()}
            _models = {"features": feats, "plus": rules["plus_features"], "thresholds": thresholds, "rules": rules,
                       "clf": clf}
    return _models


def risk_level(p: float, warn: float = 0.30) -> str:
    """low below the warning threshold, medium from it, high from 0.60."""
    return "high" if p >= HIGH else "medium" if p >= warn else "low"


def metrics() -> list[dict]:
    """Stored held-out test metrics (2022-01-01 → 2026-11-22), exactly as recorded by ml/flood/hybrid.py."""
    import csv
    with open(FLOOD_DIR / "metrics.csv", encoding="utf-8") as f:
        return [{k: (float(v) if k not in ("Horizon", "Model") else v) for k, v in row.items()} for row in csv.DictReader(f)]


def _inputs(lat: float, lng: float) -> dict:
    """Last 14+ days of daily rain and soil moisture, and 7 days of river discharge, ending today (IST)."""
    wx_url = "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": lat, "longitude": lng, "timezone": TZ, "daily": "precipitation_sum",
        "hourly": "soil_moisture_0_to_7cm", "past_days": 16, "forecast_days": 1})
    rv_url = "https://flood-api.open-meteo.com/v1/flood?" + urlencode({
        "latitude": lat, "longitude": lng, "daily": "river_discharge", "past_days": 7, "forecast_days": 1})
    with ThreadPoolExecutor(max_workers=2) as pool:
        wx_f, rv_f = pool.submit(fetch_json, wx_url), pool.submit(fetch_json, rv_url)
        wx, rv = wx_f.result(), rv_f.result()
    rain = dict(zip(wx["daily"]["time"], wx["daily"]["precipitation_sum"], strict=False))
    sm_by_day: dict[str, list[float]] = {}
    for t, v in zip(wx["hourly"]["time"], wx["hourly"]["soil_moisture_0_to_7cm"], strict=False):
        if v is not None:
            sm_by_day.setdefault(t[:10], []).append(v)
    soil = {d: sum(v) / len(v) for d, v in sm_by_day.items()}
    discharge = dict(zip(rv["daily"]["time"], rv["daily"]["river_discharge"], strict=False))
    return {"rain": rain, "soil": soil, "discharge": discharge}


def features_for(inputs: dict, today: date) -> tuple[list[float], dict]:
    """Same feature definitions as training (src/features.py). Raises ValueError when a needed value is missing."""
    days = [date.fromordinal(today.toordinal() - i) for i in range(16)]       # today, yesterday, ...
    key = [d.isoformat() for d in days]

    def need(table: dict, k: str, what: str) -> float:
        v = table.get(k)
        if v is None:
            raise ValueError(f"missing {what} for {k}")
        return float(v)
    rain = [need(inputs["rain"], k, "rainfall") for k in key[:14]]
    sm0, sm3 = need(inputs["soil"], key[0], "soil moisture"), need(inputs["soil"], key[3], "soil moisture")
    q = [need(inputs["discharge"], k, "river discharge") for k in key[:4]]
    f = {"precip_roll_1d": rain[0], "precip_roll_3d": sum(rain[:3]), "precip_roll_7d": sum(rain[:7]),
         "precip_roll_14d": sum(rain[:14]), "soil_moisture": sm0, "soil_moisture_diff_3d": sm0 - sm3,
         "river_discharge": q[0], "river_discharge_lag_1d": q[1], "river_discharge_lag_2d": q[2],
         "river_discharge_lag_3d": q[3], "river_discharge_diff_1d": q[0] - q[1], "month": float(today.month)}
    return [f[n] for n in _load()["features"]], f


def plus_features(slug: str, named: dict) -> dict:
    """Persistence-type features; same definitions as ml/flood/hybrid.py (add_extra)."""
    thr = _load()["thresholds"][slug]
    q = [named["river_discharge"], named["river_discharge_lag_1d"], named["river_discharge_lag_2d"],
         named["river_discharge_lag_3d"]]
    return {**named, "q_ratio": q[0] / thr, "q_ratio_lag_1d": q[1] / thr, "days_above_4d": float(sum(v > thr for v in q)),
            "flood_today": float(q[0] > thr), "q_diff_ratio": named["river_discharge_diff_1d"] / thr}


def _logit(p: float) -> float:
    p = min(max(p, 1e-5), 1 - 1e-5)
    return float(np.log(p / (1 - p)))


def predict(slug: str, values: list[float]) -> dict:
    """values: the 12 base features in features.json order (from features_for)."""
    import xgboost as xgb
    m = _load()
    f = plus_features(slug, dict(zip(m["features"], values, strict=False)))
    flooded = f["flood_today"] == 1.0
    out = {}
    for h in HORIZONS:
        rule = m["rules"]["horizons"][h]
        cols = m["plus"] if rule["base"] == "plus" else m["features"]
        clf = m["clf"][h]
        x = np.array([[f[c] for c in cols]], dtype=float)
        p_model = float(clf.predict_proba(x)[0, 1])
        prm = rule["params"]
        if rule["rule"] == "stack":
            ft, lp = (1.0 if flooded else 0.0), _logit(p_model)
            z = prm["intercept"] + prm["coef"][0] * ft + prm["coef"][1] * lp + prm["coef"][2] * ft * lp
            p = 1 / (1 + float(np.exp(-z)))
        else:
            p = p_model
        warn = float(prm.get("t", 0.5))
        contribs = clf.get_booster().predict(xgb.DMatrix(x, feature_names=cols), pred_contribs=True)[0][:-1]
        order = np.argsort(-np.abs(contribs))[:3]
        out[h] = {"probability": round(p, 3), "risk": risk_level(p, warn), "warning": p >= warn,
                  "warning_threshold": warn, "model_probability": round(p_model, 3), "flooded_today": flooded,
                  "persistence_note": PERSISTENCE_NOTE if flooded else None,
                  "factors": [{"feature": cols[i], "label": LABELS[cols[i]],
                               "direction": "raises" if contribs[i] > 0 else "lowers",
                               "contribution": round(float(contribs[i]), 3)} for i in order]}
    return out


def district_forecast(slug: str) -> dict:
    d = DISTRICTS[slug]
    base = {"id": slug, "name": d["name"], "lat": d["lat"], "lng": d["lng"],
            "threshold_m3s": _load()["thresholds"][slug], "retrieved_at": now_iso()}
    try:
        inputs = _inputs(d["lat"], d["lng"])
        today = datetime.now().date()
        if today.isoformat() not in inputs["discharge"]:     # provider day boundary may lag; use its latest day
            today = date.fromisoformat(max(k for k, v in inputs["discharge"].items() if v is not None))
        values, named = features_for(inputs, today)
    except Exception as e:      # provider down or incomplete series: say so, never guess
        log.warning("flood inputs unavailable for %s: %s", slug, type(e).__name__)
        return {**base, "available": False, "error": "Live inputs for the flood model are unavailable right now."}
    return {**base, "available": True, "as_of": today.isoformat(), "inputs": {k: round(v, 3) for k, v in named.items()},
            "above_threshold_today": named["river_discharge"] > base["threshold_m3s"], "horizons": predict(slug, values)}


def _bands() -> dict:
    """Same flat shape as before; "medium" starts at each horizon's validated warning threshold."""
    t = {h: r["params"].get("t", 0.5) for h, r in _load()["rules"]["horizons"].items()}
    warn = ", ".join(f"{v} at {h}" for h, v in t.items())
    return {"low": f"< warning threshold ({warn})", "medium": "warning threshold – 0.60", "high": "≥ 0.60"}


def forecast_all() -> dict:
    def load():
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(district_forecast, DISTRICTS))
        return {"generated_at": now_iso(), "districts": rows,
                "model": {"name": "XGBoost + persistence stack (24/48/72 h)", "trained": "2015–2021",
                          "selected_on": "validation 2020–2021", "tested": _load()["rules"]["test_period"],
                          "event_definition": "River discharge above the district's 95th-percentile training discharge.",
                          "risk_bands": _bands()},
                "limitations": ["Covers four Godavari-basin districts only.",
                                "GloFAS discharge is a ~5 km modelled grid, not a river gauge; an event here is high modelled flow, "
                                "not a confirmed inundation.",
                                "Follow official warnings (IMD, CWC, NDMA Sachet) for evacuation decisions."]}
    return cached(("flood",), 1800, load)
