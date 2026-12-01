"""Hyderabad waterlogging hotspots: a locality-level RISK INDEX (not a validated prediction), plus the heavy-rain
trigger used for warnings.

Static part (data/climate/waterlogging_index.json, built by ml/waterlogging/build_index.py): terrain from a
~550 m elevation grid (how low a locality sits relative to its surroundings, and how much land drains to it) and
ERA5 2015–2021 heavy-rain frequency, combined with fixed weights into a 0–1 index.

Score = 0.45 × static terrain/rain index + 0.35 × "named in the 2019 GHMC waterlogging list" (1/0, from
data/climate/ghmc_waterlogging_areas_2019.json) + 0.20 × rank of drainage/water complaints and feed posts within
1 km in the last 12 months (when there are none anywhere, the other two weights are rescaled). Levels are tertiles
of the score across the 30 localities. The weights are a judgement call. The only check available, the terrain
index against the 2019 list, came out below chance (see validation in the index file), so the terrain part is
unvalidated and the score is a risk index, not a prediction.

Trigger: IMD "heavy rain" (≥ 64.5 mm in a day) forecast for today or tomorrow, or an intense spell
(≥ INTENSE_HOURLY_MM in one hour, an app-chosen threshold) in the next 48 hours."""
import json
import math
import threading
from datetime import datetime, timedelta, timezone, UTC

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import DATA_DIR
from ..models import Grievance, Post

HEAVY_DAY_MM = 64.5
INTENSE_HOURLY_MM = 20.0
NEAR_HOTSPOT_KM = 2.0
REPORT_RADIUS_KM = 1.0
WEIGHTS = {"static": 0.45, "listed": 0.35, "reports": 0.20}
REPORT_CATEGORIES = ("drainage", "water")
IST = timezone(timedelta(hours=5, minutes=30))
_index: dict | None = None
_lock = threading.Lock()


def index() -> dict:
    global _index
    with _lock:
        if _index is None:
            _index = json.loads((DATA_DIR / "climate" / "waterlogging_index.json").read_text(encoding="utf-8"))
    return _index


def km(a_lat, a_lng, b_lat, b_lng) -> float:
    return math.hypot((a_lat - b_lat) * 111.0, (a_lng - b_lng) * 111.0 * math.cos(math.radians(a_lat)))


def _pct_rank(values: list[float]) -> list[float]:
    n = len(values)
    if n < 2:
        return [0.0] * n
    out = []
    for v in values:
        below = sum(1 for x in values if x < v)
        equal = sum(1 for x in values if x == v)
        out.append((below + (equal - 1) / 2) / (n - 1))
    return out


def report_counts(db: Session, locs: list[dict], now: datetime | None = None) -> list[int]:
    """Drainage/water complaints + feed posts within REPORT_RADIUS_KM of each locality, last 365 days."""
    since = (now or datetime.now(UTC)) - timedelta(days=365)
    pts: list[tuple[float, float]] = []
    pts += db.execute(select(Grievance.lat, Grievance.lng).where(
        Grievance.category.in_(REPORT_CATEGORIES), Grievance.created_at >= since, Grievance.lat.is_not(None))).all()
    pts += db.execute(select(Post.lat, Post.lng).where(
        Post.category.in_(REPORT_CATEGORIES), Post.created_at >= since, Post.hidden.is_(False), Post.lat.is_not(None))).all()
    return [sum(1 for la, ln in pts if km(loc["lat"], loc["lng"], la, ln) <= REPORT_RADIUS_KM) for loc in locs]


def hotspots(db: Session) -> dict:
    ix = index()
    locs = ix["localities"]
    counts = report_counts(db, locs)
    ranks = _pct_rank([float(c) for c in counts]) if any(counts) else [0.0] * len(locs)
    w = dict(WEIGHTS)
    if not any(counts):
        w = {"static": w["static"] / (1 - w["reports"]), "listed": w["listed"] / (1 - w["reports"]), "reports": 0.0}
    scored = []
    for loc, c, r in zip(locs, counts, ranks, strict=False):
        listed = 1.0 if loc["named_in_2019_list"] else 0.0
        scored.append({"id": loc["id"], "name": loc["name"], "zone": loc["zone"], "lat": loc["lat"], "lng": loc["lng"],
                       "static_index": loc["index"], "reports_12m": c,
                       "score": round(w["static"] * loc["index"] + w["listed"] * listed + w["reports"] * r, 3),
                       "factors": {"elevation_m": loc["elevation_m"], "relative_low_1km_m": loc["relative_low_1km"],
                                   "relative_low_3km_m": loc["relative_low_3km"], "upstream_cells": loc["upstream_cells"],
                                   "heavy_rain_days_per_yr": loc["heavy_days_per_yr"]},
                       "components": loc["components"], "named_in_2019_list": loc["named_in_2019_list"]})
    scored.sort(key=lambda x: (-x["score"], -x["static_index"]))
    third = len(scored) / 3
    for i, x in enumerate(scored):                      # tertiles of the ranking
        x["level"] = "high" if i < third else "medium" if i < 2 * third else "low"
    return {"kind": "risk_index", "built_at": ix["built_at"], "static_weights": ix["weights"],
            "score_weights": {k: round(v, 3) for k, v in w.items()}, "report_radius_km": REPORT_RADIUS_KM,
            "listed_source_url": ix["validation"]["source_url"],
            "inputs": ix["inputs"], "validation": ix["validation"], "localities": scored,
            "thresholds": {"heavy_day_mm": HEAVY_DAY_MM, "intense_hourly_mm": INTENSE_HOURLY_MM,
                           "near_hotspot_km": NEAR_HOTSPOT_KM}}


def nearest_hotspot(spots: dict, lat: float, lng: float, levels=("high", "medium")) -> dict | None:
    best = None
    for x in spots["localities"]:
        if x["level"] not in levels:
            continue
        d = km(lat, lng, x["lat"], x["lng"])
        if d <= NEAR_HOTSPOT_KM and (best is None or d < best[0]):
            best = (d, x)
    return None if best is None else {**best[1], "distance_km": round(best[0], 2)}


def rain_trigger(daily: list[dict], hourly: list[dict], now: datetime | None = None) -> dict | None:
    """Heavy rain expected? Looks at today + tomorrow (daily) and the next 48 hours (hourly). Returns the event
    (date, rain, peak hour) or None."""
    now = (now or datetime.now(IST)).astimezone(IST)
    today, tomorrow = now.date().isoformat(), (now.date() + timedelta(days=1)).isoformat()
    hour_now, hour_end = now.strftime("%Y-%m-%dT%H"), (now + timedelta(hours=48)).strftime("%Y-%m-%dT%H")
    ahead = [h for h in hourly if hour_now <= (h.get("time") or "")[:13] <= hour_end and h.get("rain_mm") is not None]
    peak = max(ahead, key=lambda h: h["rain_mm"], default=None)
    heavy_day = next((d for d in daily if d.get("date") in (today, tomorrow) and (d.get("rain_mm") or 0) >= HEAVY_DAY_MM), None)
    intense = peak if peak and peak["rain_mm"] >= INTENSE_HOURLY_MM else None
    if not heavy_day and not intense:
        return None
    date = heavy_day["date"] if heavy_day else intense["time"][:10]
    day_mm = heavy_day["rain_mm"] if heavy_day else next((d.get("rain_mm") for d in daily if d.get("date") == date), None)
    return {"date": date, "rain_mm": day_mm, "peak_hour": peak["time"] if peak else None,
            "peak_hourly_mm": peak["rain_mm"] if peak else None,
            "reason": "heavy_day" if heavy_day else "intense_hour"}


def outlook_from_summary(summary: dict, now: datetime | None = None) -> dict:
    w = summary.get("weather") or {}
    if not w.get("available"):
        return {"available": False, "heavy_rain_expected": False}
    ev = rain_trigger(w.get("daily", []), w.get("hourly", []), now)
    return {"available": True, "heavy_rain_expected": ev is not None, "event": ev,
            "thresholds": {"heavy_day_mm": HEAVY_DAY_MM, "intense_hourly_mm": INTENSE_HOURLY_MM}}
