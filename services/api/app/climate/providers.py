"""Keyless live providers: Open-Meteo weather, CAMS air quality, GloFAS river discharge.

Every result says whether it is available. A failed call is retried briefly; if the provider is still down, the last
real response for the same request (at most 6 h old) is served, marked stale with its original time. Nothing is
ever invented, and with no earlier response the result is reported as unavailable."""
import logging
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
_last_good: dict[str, tuple[float, str, dict]] = {}     # url -> (epoch, iso time, response)
STALE_MAX_S = 6 * 3600
RETRY_WAITS = (1.0, 3.0)
# Open-Meteo serves the same forecast from these hosts with the same query (values checked identical). Free hosting
# shares one outgoing IP between many apps, so api.open-meteo.com can answer 429 while the others still answer.
MIRRORS = {"api.open-meteo.com": ("previous-runs-api.open-meteo.com", "historical-forecast-api.open-meteo.com")}
log = logging.getLogger("app.climate")

SOURCES = {
    "weather": "https://open-meteo.com/en/docs",
    "air": "https://open-meteo.com/en/docs/air-quality-api",
    "river": "https://open-meteo.com/en/docs/flood-api",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _get_once(url: str, timeout: float) -> dict:
    r = httpx.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    r.raise_for_status()
    if len(r.content) > 20_000_000:
        raise ValueError("Upstream response too large")
    data = r.json()
    if not isinstance(data, dict) or data.get("error"):
        raise ValueError(str(data.get("reason") if isinstance(data, dict) else "bad response"))
    return data


def _retryable(e: Exception) -> bool:
    if isinstance(e, httpx.HTTPStatusError):
        return e.response.status_code == 429 or e.response.status_code >= 500
    return isinstance(e, (httpx.TimeoutException, httpx.TransportError))


def fetch_json(url: str, *, timeout: float = 20) -> dict:
    """GET JSON with brief retries (rate limits, timeouts, 5xx), then the same request on mirror hosts. Falls back to
    the last real response for the same URL (<= 6 h old) with "_stale_from" set to its original time; raises if there
    is none."""
    host = url.split("/")[2]
    first_error = None
    mirrors = MIRRORS.get(host, ())
    for alt in (host, *mirrors):
        try:   # with a mirror available, a 429 moves on at once instead of waiting
            data = _fetch_with_retries(url.replace(f"//{host}/", f"//{alt}/", 1), timeout, retry_429=not mirrors)
        except (httpx.HTTPError, ValueError, OSError) as e:
            first_error = first_error or e
            continue
        with _lock:
            if len(_last_good) > 256:
                _last_good.clear()
            _last_good[url] = (time.time(), now_iso(), data)
        return data
    with _lock:
        hit = _last_good.get(url)
    if hit and time.time() - hit[0] <= STALE_MAX_S:
        return {**hit[2], "_stale_from": hit[1]}
    raise first_error


def _fetch_with_retries(url: str, timeout: float, retry_429: bool = True) -> dict:
    host = url.split("/")[2]
    for attempt in range(len(RETRY_WAITS) + 1):
        try:
            return _get_once(url, timeout)
        except (httpx.HTTPError, ValueError, OSError) as e:
            code = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else type(e).__name__
            log.warning("provider %s failed (%s), attempt %d", host, code, attempt + 1)
            limited = isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 429
            if attempt < len(RETRY_WAITS) and _retryable(e) and (retry_429 or not limited):
                time.sleep(RETRY_WAITS[attempt])
                continue
            raise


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
        data = fetch_json(url)
        stale = data.pop("_stale_from", None)
        return {"available": True, "data": data, "source": SOURCES[name], "retrieved_at": stale or now_iso(),
                **({"stale": True} if stale else {})}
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
