"""Climate endpoints: local conditions, flood model, drought monitor, official alerts and model metrics."""
from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from ..climate import aqi_model, drought, flood, service
from ..climate.official import official_for
from ..core.db import get_db
from ..core.errors import err
from ..core.security import User, current_user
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
    return {"flood": {"metrics": flood.metrics(), "test_period": "2022–2025", "train_period": "2015–2021"},
            "aqi": aqi_model.info()}
