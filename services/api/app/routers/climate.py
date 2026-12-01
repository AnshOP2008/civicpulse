"""Climate endpoints: local conditions, flood model, drought monitor, official alerts, model metrics, waterlogging
risk index, rain outlook (for the report/feed banner), complaints since the rain, and the heatwave check."""
from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from pydantic import BaseModel, Field

from ..climate import (aqi_model, drought, flood, heat_risk, prealert, rain_impact, replay, rumour, service,
                       waterlogging)
from ..climate.official import official_for
from ..core.db import get_db
from ..core.errors import err
from ..core.ratelimit import limiter
from ..core.security import User, current_user, require
from ..models import Profile

router = APIRouter()


def _point(lat: float | None, lng: float | None, user: User, db: Session) -> tuple[float, float, str | None]:
    if lat is not None and lng is not None:
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise err(422, "bad_location", "Invalid coordinates.")
        return lat, lng, None
    if user.authenticated:
        p = db.get(Profile, user.id)
        if p and p.home_lat is not None:
            return p.home_lat, p.home_lng, p.home_label
    h = service.HYDERABAD
    return h["lat"], h["lng"], h["label"]


@router.get("/climate/summary")
async def climate_summary(lat: float | None = None, lng: float | None = None, db: Session = Depends(get_db),
                          user: User = Depends(current_user)):
    la, ln, label = _point(lat, lng, user, db)
    out = await run_in_threadpool(service.summarize, la, ln, label)
    out["aqi_model"] = await run_in_threadpool(aqi_model.forecast_for, la, ln, out.get("air"))
    return out


@router.get("/climate/floods")
async def climate_floods():
    return await run_in_threadpool(flood.forecast_all)


@router.get("/climate/drought")
async def climate_drought():
    return await run_in_threadpool(drought.status_all)


@router.get("/climate/alerts")
async def climate_alerts(lat: float | None = None, lng: float | None = None, db: Session = Depends(get_db),
                         user: User = Depends(current_user)):
    la, ln, _ = _point(lat, lng, user, db)
    return await run_in_threadpool(official_for, la, ln)


@router.get("/climate/models")
def climate_models():
    """Held-out test metrics of the climate models, as recorded at training time (never recomputed here)."""
    return {"flood": {"metrics": flood.metrics(), "test_period": "2022-01-01 to 2026-11-22", "train_period": "2015–2021"},
            "aqi": aqi_model.info()}


@router.get("/climate/waterlogging")
def climate_waterlogging(db: Session = Depends(get_db)):
    """Hyderabad locality waterlogging risk index (heuristic, see method/validation in the response)."""
    return waterlogging.hotspots(db)


@router.get("/climate/rain-outlook")
async def climate_rain_outlook(lat: float | None = None, lng: float | None = None, db: Session = Depends(get_db),
                               user: User = Depends(current_user)):
    """Is heavy rain expected in the next 48 hours at this point (default: the user's home)?"""
    la, ln, label = _point(lat, lng, user, db)
    s = await run_in_threadpool(service.summarize, la, ln, label)
    return {**(s.get("rain_outlook") or {"available": False, "heavy_rain_expected": False}),
            "location": s["location"]}


@router.get("/climate/rain-impact")
async def climate_rain_impact(lat: float | None = None, lng: float | None = None, db: Session = Depends(get_db),
                              user: User = Depends(current_user)):
    """Rain in the last 48 h and, when it passed the threshold, complaints filed since it started."""
    la, ln, label = _point(lat, lng, user, db)
    out = await run_in_threadpool(rain_impact.impact, db, la, ln)
    return {**out, "location": {"lat": la, "lng": ln, "label": label}}


@router.get("/climate/heat")
async def climate_heat(lat: float | None = None, lng: float | None = None, db: Session = Depends(get_db),
                       user: User = Depends(current_user)):
    la, ln, label = _point(lat, lng, user, db)
    s = await run_in_threadpool(service.summarize, la, ln, label)
    return s.get("heat") or {"available": False}


@router.get("/climate/flood-replay")
async def climate_flood_replay(event: str = Query("godavari_2022", pattern="^godavari_2022$")):
    """The July 2022 Godavari flood replayed day by day through the live flood model (held-out test period)."""
    return await run_in_threadpool(replay.replay, event)


@router.get("/climate/what-if")
@limiter.limit("60/minute")
async def climate_what_if(request: Request, district: str = Query("bhadradri_kothagudem", pattern="^(bhadradri_kothagudem|mulugu|nizamabad|adilabad)$"),
                          on: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
                          rain: float = Query(1.0, ge=0, le=5), flow: float = Query(1.0, ge=0, le=10),
                          soil: float = Query(1.0, ge=0.5, le=1.5)):
    """Advanced: scale a real day's rain / river flow / soil wetness and see the flood model's response."""
    try:
        return await run_in_threadpool(replay.what_if, district, on, rain, flow, soil)
    except ValueError:
        raise err(422, "no_data", "No stored data for that day.") from None


@router.get("/climate/rain-prealert")
async def climate_rain_prealert(db: Session = Depends(get_db), user: User = Depends(require("officer"))):
    """Officers: which localities to clear drains in first when rain is forecast."""
    return await run_in_threadpool(prealert.ranking, db)


@router.get("/climate/heat-risk")
async def climate_heat_risk(group: str = Query("general", pattern="^(general|outdoor_worker|delivery|elderly|child|pregnant|ill)$"),
                            lang: str = Query("en", pattern="^(en|hi|te|ur)$"), lat: float | None = None,
                            lng: float | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    la, ln, _ = _point(lat, lng, user, db)
    return await run_in_threadpool(heat_risk.personal, la, ln, group, lang)


class RumourIn(BaseModel):
    text: str = Field(min_length=3, max_length=2000)
    lang: str = Field("en", pattern="^(en|hi|te|ur)$")
    lat: float | None = None
    lng: float | None = None


@router.post("/climate/check-message")
@limiter.limit("20/minute")
async def climate_check_message(request: Request, body: RumourIn, db: Session = Depends(get_db),
                                user: User = Depends(current_user)):
    """'Is this true?' for a forwarded disaster message (official alerts + forecast)."""
    la, ln, _ = _point(body.lat, body.lng, user, db)
    return await run_in_threadpool(rumour.check, body.text, la, ln, body.lang)


@router.get("/climate/ward-heat")
def climate_ward_heat():
    """Ward land-surface temperature from Landsat 8/9 (pre-monsoon 2023–2025), built by ml/heat/build_ward_lst.py."""
    import json
    from ..core.config import DATA_DIR
    f = DATA_DIR / "climate" / "ward_lst.json"
    if not f.exists():
        return {"available": False, "error": "Ward heat data has not been built."}
    return {"available": True, **json.loads(f.read_text(encoding="utf-8"))}
