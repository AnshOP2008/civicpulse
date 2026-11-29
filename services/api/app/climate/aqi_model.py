"""Our own air-quality forecaster (trained separately; see ml/aqi/). Until a trained model is present, this reports
that it is unavailable instead of producing numbers."""
import json

from ..core.config import MODELS_DIR

AQI_DIR = MODELS_DIR / "aqi"


def info() -> dict:
    p = AQI_DIR / "metrics.json"
    if not p.exists():
        return {"available": False, "reason": "The air-quality model has not been trained yet."}
    return {"available": True, **json.loads(p.read_text(encoding="utf-8"))}


def forecast_for(lat: float, lng: float, air: dict | None) -> dict:
    if not (AQI_DIR / "metrics.json").exists():
        return {"available": False, "reason": "The air-quality model has not been trained yet."}
    from . import aqi_infer
    return aqi_infer.forecast(lat, lng)
