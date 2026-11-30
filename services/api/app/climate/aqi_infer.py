"""Live 24/48/72-hour US AQI forecast with our trained models (ml/aqi/train.py): per horizon, the model the
training run selected on validation error (LightGBM or the GRU sequence model).

Inputs are rebuilt with the same feature code used in training (ml/aqi/features.py) from the last 8 days of hourly
CAMS air quality and weather for the location. The city feature is the nearest training city; locations far from
every training city are reported as outside the model's area instead of being forecast."""
import json
import math
import sys
import threading
from datetime import timedelta
from urllib.parse import urlencode

from ..core.config import MODELS_DIR, REPO_DIR
from .providers import TZ, cached, fetch_json, now_iso
from .service import aqi_band

AQI_DIR = MODELS_DIR / "aqi"
TARGET = "CAMS model estimate (not station measurements)"
MAX_KM = 120
STATION_KM = 30          # the station correction was fitted and tested at one Hyderabad monitor only


def _station_correction(h: int, kind: str, v: float, target, lat: float, lng: float):
    """Bias-corrected AQI for the Hyderabad area (ml/aqi/station_eval.py; chosen on validation, scored on later data)."""
    try:
        ev = json.loads((AQI_DIR / "station_eval.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    st, hz = ev["station"], ev["horizons"].get(f"{h}h")
    if not hz or hz.get("forecaster_model") != kind or _km((lat, lng), (st["lat"], st["lng"])) > STATION_KM:
        return None
    prm, k = hz["correction_params"], hz["chosen_correction"]
    if k == "linear":
        a, b = prm["all"]
    elif k == "seasonal_linear":
        a, b = prm["monsoon" if target.month in (6, 7, 8, 9) else "rest"]
    else:
        return None
    c = min(500.0, max(0.0, a + b * v))
    t = hz["test"]["forecaster_plus_bias_vs_station"]
    return {"us_aqi": round(c, 1), "band": aqi_band(c), "test_mae_vs_station": round(t["mae"], 1),
            "uncorrected_test_mae_vs_station": round(hz["test"]["forecaster_vs_station"]["mae"], 1), "test_period": ev["split"]["test"]}
CITY_COORDS = {
    "hyderabad": (17.385, 78.4867), "warangal": (17.9689, 79.5941), "karimnagar": (18.4386, 79.1288),
    "nizamabad": (18.6725, 78.0941), "khammam": (17.2473, 80.1514), "mahbubnagar": (16.7488, 78.0035),
    "nalgonda": (17.0575, 79.2671), "adilabad": (19.6641, 78.5320), "ramagundam": (18.7550, 79.4740),
    "siddipet": (18.1018, 78.8520),
}
_state: dict | None = None
_lock = threading.Lock()


def _load():
    global _state
    with _lock:
        if _state is None:
            import lightgbm as lgb
            sys.path.insert(0, str(REPO_DIR / "ml" / "aqi"))
            import features as F
            meta = json.loads((AQI_DIR / "metrics.json").read_text(encoding="utf-8"))
            cols = json.loads((AQI_DIR / "features.json").read_text(encoding="utf-8"))
            models = {h: lgb.Booster(model_file=str(AQI_DIR / f"lgbm_{h}h.txt")) for h in F.HORIZONS}
            gru = None
            try:                       # torch is optional (light deployments); LightGBM then answers every horizon
                import torch
            except ImportError:
                torch = None
            if torch is not None and "gru" in meta.get("chosen", {}).values():
                import numpy as np
                import gru as G
                sc = np.load(AQI_DIR / "gru_scaler.npz", allow_pickle=False)
                gcols = [str(c) for c in sc["cols"]]
                net = G.make_net(len(gcols), len(meta["cities"]), len(F.HORIZONS))
                net.load_state_dict(torch.load(AQI_DIR / "gru.pt", map_location="cpu", weights_only=True))
                net.eval()
                gru = {"net": net, "cols": gcols, "mean": sc["mean"], "std": sc["std"], "y_scale": float(sc["y_scale"]), "G": G}
            _state = {"F": F, "meta": meta, "cols": cols, "models": models, "gru": gru}
    return _state


def _km(a, b):
    r = math.radians
    h = math.sin(r(b[0] - a[0]) / 2) ** 2 + math.cos(r(a[0])) * math.cos(r(b[0])) * math.sin(r(b[1] - a[1]) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _history(lat, lng):
    import pandas as pd
    st = _load()
    F = st["F"]
    air = fetch_json("https://air-quality-api.open-meteo.com/v1/air-quality?" + urlencode({
        "latitude": lat, "longitude": lng, "timezone": TZ, "hourly": ",".join(F.POLLUTANTS), "past_days": 8,
        "forecast_days": 1}))
    wx = fetch_json("https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": lat, "longitude": lng, "timezone": TZ, "past_days": 8, "forecast_days": 1,
        "hourly": ",".join(list(F.WEATHER) + ["wind_direction_10m"])}))
    df = pd.DataFrame(air["hourly"]).merge(pd.DataFrame(wx["hourly"]), on="time", how="left")
    df["time"] = pd.to_datetime(df["time"])
    return df.sort_values("time")


def forecast(lat: float, lng: float) -> dict:
    def load():
        st = _load()
        F, meta = st["F"], st["meta"]
        cities = meta["cities"]
        dist = {c: _km((lat, lng), CITY_COORDS[c]) for c in cities if c in CITY_COORDS}
        city = min(dist, key=dist.get)
        if dist[city] > MAX_KM:
            return {"available": False, "reason": "This location is outside the area the air-quality model was trained on (Telangana)."}
        try:
            df = _history(lat, lng)
        except Exception:
            return {"available": False, "reason": "Live inputs for the air-quality model are unavailable right now."}
        import pandas as pd
        now = pd.Timestamp.now(tz=TZ).floor("h").tz_localize(None)   # later hours in the response are forecasts
        frame = F.build(df[df["time"] <= now], cities.index(city))
        row = frame[frame["aqi_lag0"].notna()].tail(1)
        if row.empty:
            return {"available": False, "reason": "Recent air-quality history is incomplete for this location."}
        t0 = row["time"].iloc[0]
        x = row[st["cols"]]
        gru_out = _gru_predict(st, frame, cities.index(city))
        out = []
        for i, (h, m) in enumerate(st["models"].items()):
            kind = meta["chosen"].get(f"{h}h", "lightgbm")
            if kind == "gru" and gru_out is not None:
                v = float(gru_out[i])
            else:
                kind, v = "lightgbm", float(m.predict(x)[0])
            res = meta["results"][kind]["test"][f"{h}h"]
            pers = meta["results"]["baselines"]["persistence"]["test"][f"{h}h"]
            tt = t0 + timedelta(hours=h)
            out.append({"hours": h, "us_aqi": round(v, 1), "time": tt.isoformat(), "band": aqi_band(v),
                        "model": kind, "test_mae": round(res["mae"], 1), "persistence_mae": round(pers["mae"], 1),
                        "station_corrected": _station_correction(h, kind, v, tt, lat, lng)})
        return {"available": True, "model_version": meta["trained_at"], "issued_from": t0.isoformat(), "nearest_city": city,
                "horizons": out, "retrieved_at": now_iso(), "test_period": meta["split"]["test"].replace(">= ", "from "),
                "target": meta.get("target", TARGET), "station_check": meta.get("station_check")}
    return cached(("aqi_model", round(lat, 2), round(lng, 2)), 1800, load)


def _gru_predict(st, frame, city_idx):
    """GRU over the last 168 hours; None when the window has gaps (then LightGBM answers instead)."""
    g = st["gru"]
    if g is None:
        return None
    import numpy as np
    import torch
    seq = frame[g["cols"]].tail(g["G"].SEQ).to_numpy(float)
    if len(seq) < g["G"].SEQ or np.isnan(seq).any():
        return None
    x = torch.as_tensor(((seq - g["mean"]) / g["std"])[None].astype(np.float32))
    with torch.no_grad():
        return (g["net"](x, torch.tensor([city_idx])) * g["y_scale"]).numpy()[0]
