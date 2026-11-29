"""Keyless live providers: Open-Meteo weather, CAMS air quality, GloFAS river discharge.

Every result says whether it is available. A failed call is reported as unavailable; no reading is ever
substituted or invented."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx

USER_AGENT = "civic-climate-app/1.0 (community climate prototype)"
TZ = "Asia/Kolkata"
_cache: dict[tuple, tuple[float, object]] = {}
_lock = threading.Lock()

SOURCES = {
    "weather": "https://open-meteo.com/en/docs",
    "air": "https://open-meteo.com/en/docs/air-quality-api",
    "river": "https://open-meteo.com/en/docs/flood-api",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fetch_json(url: str, *, timeout: float = 12) -> dict:
    r = httpx.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    r.raise_for_status()
    if len(r.content) > 20_000_000:
        raise ValueError("Upstream response too large")
    data = r.json()
    if not isinstance(data, dict) or data.get("error"):
        raise ValueError(str(data.get("reason") if isinstance(data, dict) else "bad response"))
    return data


def cached(key: tuple, ttl: float, loader):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    value = loader()
    with _lock:
        if len(_cache) > 512:
            _cache.clear()
        _cache[key] = (time.time(), value)
    return value


def _one(name: str, url: str) -> dict:
    try:
        return {"available": True, "data": fetch_json(url), "source": SOURCES[name], "retrieved_at": now_iso()}
    except (httpx.HTTPError, ValueError, OSError):
        return {"available": False, "error": "Live data is temporarily unavailable. Retry later.",
                "source": SOURCES[name], "retrieved_at": now_iso()}


def weather_url(lat: float, lng: float) -> str:
    return "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": lat, "longitude": lng, "timezone": TZ,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,"
                   "wind_speed_10m,wind_gusts_10m,wind_direction_10m,is_day",
        "hourly": "temperature_2m,precipitation_probability,precipitation,weather_code,wind_gusts_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,"
                 "wind_gusts_10m_max,uv_index_max",
        "past_days": 30, "past_hours": 6, "forecast_days": 7, "forecast_hours": 72})


def air_url(lat: float, lng: float) -> str:
    return "https://air-quality-api.open-meteo.com/v1/air-quality?" + urlencode({
        "latitude": lat, "longitude": lng, "timezone": TZ,
        "current": "us_aqi,pm2_5,pm10,nitrogen_dioxide,ozone,carbon_monoxide,sulphur_dioxide",
        "hourly": "us_aqi,pm2_5,pm10", "past_days": 1, "forecast_days": 4})


def river_url(lat: float, lng: float) -> str:
    return "https://flood-api.open-meteo.com/v1/flood?" + urlencode({
        "latitude": lat, "longitude": lng,
        "daily": "river_discharge,river_discharge_mean,river_discharge_max", "past_days": 7, "forecast_days": 7})


def environment(lat: float, lng: float) -> dict:
    """Raw provider payloads for one point (cached 10 minutes per ~1 km cell)."""
    def load():
        with ThreadPoolExecutor(max_workers=3) as pool:
            w = pool.submit(_one, "weather", weather_url(lat, lng))
            a = pool.submit(_one, "air", air_url(lat, lng))
            r = pool.submit(_one, "river", river_url(lat, lng))
            return {"lat": lat, "lng": lng, "weather": w.result(), "air": a.result(), "river": r.result()}
    return cached(("env", round(lat, 2), round(lng, 2)), 600, load)
