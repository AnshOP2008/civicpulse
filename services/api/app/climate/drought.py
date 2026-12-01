"""Agricultural drought monitor for the four flood-model districts.

SPI-1 / SPI-3: rainfall of the last 30 / 90 days placed on a gamma distribution fitted to the same calendar
month(s) of the 2015–2021 baseline (zero-rain handled with a mixed distribution), then converted to a standard
normal score. Soil-moisture anomaly: today's 0–7 cm soil moisture as a z-score against the calendar-month baseline.
Class = worst of SPI-3 and the soil anomaly: Normal (> −1.0), Moderate (−1.5 to −1.0), Severe (< −1.5).

The baseline is short (7 years), so scores are indicative. Rolling 30/90-day windows are compared with calendar
months, which is an approximation of the monthly SPI."""
import threading
from datetime import datetime, timedelta
from urllib.parse import urlencode

import numpy as np

from ..core.config import DATA_DIR
from .flood import DISTRICTS
from .providers import TZ, cached, fetch_json, now_iso

_base = None
_lock = threading.Lock()
CLASS_HI = {"Normal": "सामान्य", "Moderate": "मध्यम सूखा", "Severe": "गंभीर सूखा"}


def _baseline():
    global _base
    with _lock:
        if _base is None:
            import pandas as pd
            df = pd.read_csv(DATA_DIR / "climate" / "all_districts.csv", parse_dates=["date"])
            df = df[df["date"].dt.year <= 2021]
            df["month"], df["ym"] = df["date"].dt.month, df["date"].dt.to_period("M")
            out = {}
            for slug, g in df.groupby("district_slug"):
                monthly = g.groupby("ym").agg(rain=("precip_mm", "sum")).reset_index()
                monthly["month"] = monthly["ym"].dt.month
                monthly["rain3"] = monthly["rain"].rolling(3, min_periods=3).sum()
                sm = g.groupby("month")["soil_moisture"].agg(["mean", "std"])
                out[slug] = {"monthly": monthly, "sm": sm}
            _base = out
    return _base


def spi(value: float, sample: np.ndarray) -> float | None:
    """Gamma-fit SPI with zero-rain probability (same method as the training pipeline)."""
    from scipy import stats
    sample = sample[~np.isnan(sample)]
    if len(sample) < 5:
        return None
    pos = sample[sample > 0.001]
    q = (len(sample) - len(pos)) / len(sample)
    if len(pos) < 3:
        return None
    alpha, loc, scale = stats.gamma.fit(pos, floc=0)
    p = max(1e-6, q / 2) if value <= 0.001 else q + (1 - q) * stats.gamma.cdf(value, alpha, loc=loc, scale=scale)
    return float(np.clip(stats.norm.ppf(np.clip(p, 1e-6, 1 - 1e-6)), -3.5, 3.5))


def classify(spi3: float | None, sm_z: float | None) -> str:
    worst = min(v for v in (spi3, sm_z, 0.0) if v is not None)
    return "Severe" if worst < -1.5 else "Moderate" if worst < -1.0 else "Normal"


def district_status(slug: str) -> dict:
    d = DISTRICTS[slug]
    base = {"id": slug, "name": d["name"], "retrieved_at": now_iso()}
    try:
        # Recent days from the forecast API (it keeps ~2 months of past values); older days from the ERA5 archive,
        # the same source as the baseline. Forecast values win where both exist.
        today = datetime.now().date()
        start = today - timedelta(days=95)
        raw = fetch_json("https://api.open-meteo.com/v1/forecast?" + urlencode({
            "latitude": d["lat"], "longitude": d["lng"], "timezone": TZ, "daily": "precipitation_sum",
            "hourly": "soil_moisture_0_to_7cm", "past_days": 60, "forecast_days": 1}))
        arch = fetch_json("https://archive-api.open-meteo.com/v1/archive?" + urlencode({
            "latitude": d["lat"], "longitude": d["lng"], "timezone": TZ, "daily": "precipitation_sum",
            "start_date": start.isoformat(), "end_date": (today - timedelta(days=1)).isoformat()}))
        by_day = {t: v for t, v in zip(arch["daily"]["time"], arch["daily"]["precipitation_sum"], strict=False) if v is not None}
        by_day.update({t: v for t, v in zip(raw["daily"]["time"], raw["daily"]["precipitation_sum"], strict=False) if v is not None})
        days = [(today - timedelta(days=i)).isoformat() for i in range(90, 0, -1)]      # the 90 completed days
        if any(k not in by_day for k in days):
            raise ValueError("incomplete rainfall series")
        rain = [float(by_day[k]) for k in days]
        sm_today = [v for t, v in zip(raw["hourly"]["time"], raw["hourly"]["soil_moisture_0_to_7cm"], strict=False)
                    if v is not None and t[:10] == today.isoformat()]
    except Exception:
        return {**base, "available": False, "error": "Live rainfall or soil data is unavailable right now."}
    month = datetime.now().month
    b = _baseline()[slug]
    m = b["monthly"]
    r30, r90 = float(sum(rain[-30:])), float(sum(rain[-90:]))
    spi1 = spi(r30, m.loc[m["month"] == month, "rain"].to_numpy(dtype=float))
    spi3 = spi(r90, m.loc[m["month"] == month, "rain3"].to_numpy(dtype=float))
    sm_z = None
    if sm_today and month in b["sm"].index:
        mean, std = b["sm"].loc[month, "mean"], b["sm"].loc[month, "std"] or 0.05
        sm_z = float(np.clip((float(np.mean(sm_today)) - mean) / std, -4, 4))
    cls = classify(spi3, sm_z)
    return {**base, "available": True, "rain_30d_mm": round(r30, 1), "rain_90d_mm": round(r90, 1),
            "spi_1": None if spi1 is None else round(spi1, 2), "spi_3": None if spi3 is None else round(spi3, 2),
            "soil_moisture_z": None if sm_z is None else round(sm_z, 2),
            "class": cls, "class_label": {"en": cls, "hi": CLASS_HI[cls]}}


def status_all() -> dict:
    def load():
        return {"generated_at": now_iso(), "districts": [district_status(s) for s in DISTRICTS],
                "method": "SPI-1/SPI-3 (gamma fit, 2015–2021 calendar-month baseline) and soil-moisture z-score; "
                          "class = worst of SPI-3 and soil anomaly.",
                "limitations": ["Seven-year baseline: indicative, not an official drought declaration.",
                                "Rolling 30/90-day windows are compared with calendar-month baselines."]}
    return cached(("drought",), 3 * 3600, load)
