"""After rain: complaints filed since it started raining.

Rain in the last 48 hours comes from the Open-Meteo forecast API's recent hourly values (model analysis, not a
rain gauge). When the 48-hour total reaches RAIN_48H_MM (15.6 mm, IMD's lower bound for "moderate" daily rain),
we list complaints in drainage, water, roads and power filed within RADIUS_KM since the first rainy hour
(≥ 0.5 mm). Private complaints are left out."""
from datetime import datetime, timezone
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Grievance
from . import providers
from .waterlogging import IST, km

RAIN_48H_MM = 15.6
WET_HOUR_MM = 0.5
RADIUS_KM = 15.0
CATEGORIES = ("drainage", "water", "roads", "power")


def recent_rain(lat: float, lng: float) -> dict:
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": lat, "longitude": lng, "timezone": providers.TZ, "hourly": "precipitation",
        "past_hours": 48, "forecast_hours": 1})

    def load():
        try:
            d = providers.fetch_json(url)
        except Exception:
            return {"available": False, "error": "Live rainfall is unavailable right now."}
        h = d.get("hourly", {})
        now_hour = datetime.now(IST).strftime("%Y-%m-%dT%H")
        rows = [(t, v) for t, v in zip(h.get("time", []), h.get("precipitation", [])) if t[:13] <= now_hour and v is not None]
        return {"available": True, "hours": rows, "retrieved_at": providers.now_iso(), "source": providers.SOURCES["weather"]}
    return providers.cached(("rain48", round(lat, 2), round(lng, 2)), 900, load)


def impact(db: Session, lat: float, lng: float) -> dict:
    r = recent_rain(lat, lng)
    base = {"threshold_mm": RAIN_48H_MM, "radius_km": RADIUS_KM, "categories": list(CATEGORIES),
            "basis": "Rain: Open-Meteo hourly model values for the last 48 hours (not a rain gauge). "
                     f"Complaints: {', '.join(CATEGORIES)} complaints within {RADIUS_KM:.0f} km since the first rainy hour."}
    if not r["available"]:
        return {**base, "available": False, "error": r["error"]}
    total = round(sum(v for _, v in r["hours"]), 1)
    wet = [t for t, v in r["hours"] if v >= WET_HOUR_MM]
    out = {**base, "available": True, "source": r["source"], "retrieved_at": r["retrieved_at"], "rain_48h_mm": total,
           "rained": total >= RAIN_48H_MM and bool(wet), "rain_started": wet[0] if wet else None,
           "counts": {c: 0 for c in CATEGORIES}, "complaints": [], "total": 0}
    if not out["rained"]:
        return out
    start_local = datetime.fromisoformat(wet[0]).replace(tzinfo=IST)
    since = start_local.astimezone(timezone.utc)
    rows = db.execute(select(Grievance).where(Grievance.category.in_(CATEGORIES), Grievance.created_at >= since,
                                              Grievance.is_private.is_(False), Grievance.lat.is_not(None))
                      .order_by(Grievance.created_at.desc())).scalars().all()
    items = []
    for g in rows:
        d = km(lat, lng, g.lat, g.lng)
        if d > RADIUS_KM:
            continue
        out["counts"][g.category] += 1
        if len(items) < 50:
            items.append({"id": g.id, "category": g.category, "status": g.status,
                          "title": {**(g.title or {}), "lang": g.language},
                          "place": (g.location or {}).get("ward_name"), "distance_km": round(d, 1),
                          "created_at": g.created_at.astimezone(timezone.utc).isoformat(timespec="seconds")
                          if g.created_at.tzinfo else g.created_at.replace(tzinfo=timezone.utc).isoformat(timespec="seconds")})
    out["complaints"] = items
    out["total"] = sum(out["counts"].values())
    return out
