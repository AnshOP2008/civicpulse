"""Transparent water-context statistics; no operational hazard classifications.

Original implementation. Daily forecast summaries are UTC calendar windows.
Rainfall percentiles are empirical, season-matched ranks, not SPI values.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import math
import statistics
import threading
import time
from urllib.parse import urlencode

BASELINE_START = 1991
BASELINE_END = 2020
MIN_BASELINE_YEARS = 20
ARCHIVE_SOURCE = "https://open-meteo.com/en/docs/historical-weather-api"
_BASELINE_CACHE = {}
_BASELINE_LOCK = threading.Lock()


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError("Daily dates must be ISO calendar dates")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Use YYYY-MM-DD daily dates")
    return parsed


def _value(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _index(records):
    indexed, issues = {}, {"invalid_dates": 0, "invalid_values": 0, "duplicate_dates": 0}
    for row in records or []:
        if not isinstance(row, dict):
            issues["invalid_dates"] += 1
            continue
        try:
            day = _date(row.get("date"))
        except (ValueError, TypeError):
            issues["invalid_dates"] += 1
            continue
        value = row.get("rainfall_mm")
        if day in indexed:
            indexed[day] = None
            issues["duplicate_dates"] += 1
        elif not _value(value):
            indexed[day] = None
            issues["invalid_values"] += 1
        else:
            indexed[day] = float(value)
    return indexed, issues


def _window(index, end, days):
    required = [end - timedelta(days=i) for i in range(days)]
    missing = [day.isoformat() for day in required if index.get(day) is None]
    return (None if missing else math.fsum(index[day] for day in required)), missing


def analyze(records, asof, baseline_daily=None):
    """Return 30-/90-day seasonal percentiles from complete daily records.

    Inputs are sequences of {date:'YYYY-MM-DD', rainfall_mm:number|null}.
    Every window must be complete. Duplicates invalidate that calendar day.
    At least 20 complete historical annual samples are required; observations
    from the analysis year or later are excluded. Feb 29 uses Feb 28 anchors
    in non-leap baseline years, explicitly recorded in the output method.
    """
    end = _date(asof)
    current, current_quality = _index(records)
    baseline, baseline_quality = _index(baseline_daily)
    valid_dates = [day for day, value in current.items() if value is not None and day <= end]
    result = {"as_of": end.isoformat(), "latest_available_date": max(valid_dates).isoformat() if valid_dates else None,
        "method": "Empirical seasonal rainfall percentile: 100 × (historical totals strictly lower + half of tied totals) / complete baseline years. Not SPI and not a drought declaration.",
        "baseline_period": f"{BASELINE_START}-{BASELINE_END}", "minimum_baseline_years": MIN_BASELINE_YEARS,
        "calendar_policy": "Same calendar end-date in each baseline year; Feb 29 maps to Feb 28 in non-leap years. Rolling windows contain exactly 30 or 90 days, not calendar months.",
        "quality": {"recent": current_quality, "baseline": baseline_quality}, "windows": []}
    for days in (30, 90):
        total, missing = _window(current, end, days)
        samples, years, omitted = [], [], []
        for year in range(BASELINE_START, min(BASELINE_END + 1, end.year)):
            try:
                anchor = end.replace(year=year)
            except ValueError:
                anchor = date(year, 2, 28)
            accumulated, historical_missing = _window(baseline, anchor, days)
            if accumulated is not None:
                samples.append(accumulated)
                years.append(year)
            else:
                omitted.append(year)
        item = {"window_days": days, "start_date": (end-timedelta(days=days-1)).isoformat(), "end_date": end.isoformat(),
            "available": False, "current_total_mm": round(total, 3) if total is not None else None,
            "missing_days": len(missing), "missing_date_examples": missing[:5],
            "baseline_years": len(years), "included_baseline_years": years, "omitted_baseline_years": omitted,
            "percentile": None, "baseline_median_mm": None, "departure_percent": None}
        if total is None:
            item["reason"] = "Recent window has missing, invalid, or duplicate days; no total or percentile is computed."
        elif len(samples) < MIN_BASELINE_YEARS:
            item["reason"] = f"Only {len(samples)} complete season-matched baseline years; at least {MIN_BASELINE_YEARS} required."
        else:
            less = sum(value < total and not math.isclose(value, total, abs_tol=1e-9, rel_tol=1e-12) for value in samples)
            equal = sum(math.isclose(value, total, abs_tol=1e-9, rel_tol=1e-12) for value in samples)
            percentile = 100 * (less + .5 * equal) / len(samples)
            median = statistics.median(samples)
            item.update({"available": True, "percentile": round(percentile, 2), "baseline_median_mm": round(median, 3),
                "departure_percent": round(100 * (total-median)/median, 2) if median > 0 else None,
                "reason": "Complete recent and historical windows; descriptive modeled-rainfall comparison only.",
                "description": f"The {days}-day modeled rainfall total is at empirical percentile {percentile:.1f} among {len(samples)} season-matched historical years. This does not establish drought or impacts."})
        result["windows"].append(item)
    return result


def _daily(raw, value_key="precipitation_sum"):
    daily = raw.get("daily", {}) if isinstance(raw, dict) else {}
    if not isinstance(daily, dict):
        return []
    times, values = daily.get("time", []), daily.get(value_key, [])
    if not isinstance(times, list) or not isinstance(values, list):
        return []
    # Missing array elements remain explicit nulls rather than truncating via zip.
    return [{"date": day, "rainfall_mm": values[i] if i < len(values) else None} for i, day in enumerate(times)]


def forecast_context(environment, today=None):
    today = _date(today or datetime.now(timezone.utc).date())
    weather = environment.get("weather", {})
    river = environment.get("river", {})
    weather_data = weather.get("data", {}) if weather.get("available") else {}
    river_data = river.get("data", {}) if river.get("available") else {}
    # Reject explicit incompatible units/time zones rather than relabeling values.
    def contract(raw, key, accepted):
        units = raw.get("daily_units", {})
        unit = units.get(key) if isinstance(units, dict) else None
        return unit in (None, *accepted) and raw.get("utc_offset_seconds", 0) == 0
    rain_contract = contract(weather_data, "precipitation_sum", ("mm",))
    river_contract = contract(river_data, "river_discharge", ("m³/s", "m3/s"))
    rain, rain_quality = _index(_daily(weather_data) if rain_contract else [])
    discharge, river_quality = _index(_daily(river_data, "river_discharge") if river_contract else [])
    rain_quality["unit_timezone_contract_valid"] = rain_contract
    river_quality["unit_timezone_contract_valid"] = river_contract
    horizons = []
    for days in (1, 2, 3):
        end = today + timedelta(days=days-1)
        rain_total, rain_missing = _window(rain, end, days)
        _, river_missing = _window(discharge, end, days)
        maximum = max(discharge[today+timedelta(days=i)] for i in range(days)) if not river_missing else None
        horizons.append({"days": days, "start_date": today.isoformat(), "end_date": end.isoformat(),
            "rainfall_mm": round(rain_total, 3) if rain_total is not None else None, "rainfall_complete": not rain_missing,
            "river_peak_m3s": round(maximum, 3) if maximum is not None else None, "river_complete": not river_missing})
    drivers = []
    if any(h["rainfall_complete"] for h in horizons):
        drivers.append("Forecast rainfall accumulation is reported for each complete UTC calendar-day window.")
    if any(h["river_complete"] for h in horizons):
        drivers.append("Peak GloFAS modeled river discharge is contextual; no local flood threshold or inundation model has been validated.")
    if not drivers:
        drivers.append("No complete forecast window is available; values are not replaced with zero.")
    return {"available": any(h["rainfall_complete"] or h["river_complete"] for h in horizons),
        "horizons": horizons, "basis": "UTC calendar-day outlooks beginning at 00:00 UTC today, not exact next-24/48/72-hour forecasts. Today's bucket may include elapsed hours.",
        "drivers": drivers, "quality": {"rainfall": rain_quality, "river": river_quality},
        "selected_model_cells": {"weather": {key: weather_data.get(key) for key in ("latitude", "longitude", "elevation")},
            "river": {key: river_data.get(key) for key in ("latitude", "longitude")}},
        "weather_retrieved_at": weather.get("retrieved_at"), "river_retrieved_at": river.get("retrieved_at")}


def _archive_url(lat, lon, start, end):
    return "https://archive-api.open-meteo.com/v1/archive?" + urlencode({"latitude": lat, "longitude": lon,
        "start_date": str(start), "end_date": str(end), "daily": "precipitation_sum", "timezone": "UTC", "models": "era5"})


def _baseline(lat, lon, fetch_json):
    key = (round(lat, 3), round(lon, 3))
    with _BASELINE_LOCK:
        old = _BASELINE_CACHE.get(key)
        if old and time.time()-old[0] < 86400:
            return old[1]
    try:
        raw = fetch_json(_archive_url(lat, lon, "1991-01-01", "2020-12-31"), timeout=12)
        if raw.get("error"):
            raise ValueError("Archive rejected request")
        result = {"available": True, "records": _daily(raw), "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model": "ERA5"}
    except (OSError, ValueError, TimeoutError):
        result = {"available": False, "records": [], "error": "Historical baseline could not be retrieved; no historical percentile is invented.", "model": "ERA5"}
    with _BASELINE_LOCK:
        if len(_BASELINE_CACHE) >= 32:
            _BASELINE_CACHE.clear()
        # Failed lookups retry after five minutes, successful baselines after a day.
        _BASELINE_CACHE[key] = (time.time() if result["available"] else time.time()-86400+300, result)
    return result


def water_report(environment, fetch_json, today=None):
    today = _date(today or datetime.now(timezone.utc).date())
    end = today-timedelta(days=1)
    lat, lon = float(environment["lat"]), float(environment["lon"])
    def recent():
        try:
            raw = fetch_json(_archive_url(lat, lon, end-timedelta(days=104), end), timeout=12)
            if raw.get("error"):
                raise ValueError("Archive rejected request")
            return {"available": True, "records": _daily(raw), "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model": "ERA5"}
        except (OSError, ValueError, TimeoutError):
            return {"available": False, "records": [], "error": "Recent reanalysis is unavailable or has reporting lag. Missing days are not filled.", "model": "ERA5"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        historical_future = pool.submit(_baseline, lat, lon, fetch_json)
        recent_future = pool.submit(recent)
        historical, recent_data = historical_future.result(), recent_future.result()
    recent_index, _ = _index(recent_data["records"])
    valid_dates = [day for day, value in recent_index.items() if value is not None and day <= end]
    latest = max(valid_dates) if valid_dates else None
    lag = (end-latest).days if latest else None
    # A lagged historical comparison is useful only when explicitly dated and
    # recent enough. Preserve the desired end-date so the shift is never hidden.
    chosen_end = latest if latest and lag <= 10 else end
    drought = analyze(recent_data["records"], chosen_end, historical["records"])
    drought.update({"desired_as_of": end.isoformat(), "reporting_lag_days": lag,
        "maximum_accepted_lag_days": 10,
        "status": ("delayed" if lag else "current") if lag is not None and lag <= 10 and any(w["available"] for w in drought["windows"]) else "unavailable"})
    if lag is not None and lag > 10:
        drought["latest_available_date"] = latest.isoformat()
        drought["lag_notice"] = "Latest valid reanalysis is over 10 days behind the desired date; no lagged comparison is issued."
    elif lag:
        drought["lag_notice"] = f"Comparison ends {chosen_end.isoformat()}, {lag} days before the desired end-date. This is delayed reanalysis context, not a statement about today's conditions."
    drought["provenance"] = {"source": ARCHIVE_SOURCE, "model": "ERA5", "basis": "Gridded reanalysis precipitation, not a local rain gauge.",
        "baseline_available": historical["available"], "recent_available": recent_data["available"],
        "baseline_retrieved_at": historical.get("retrieved_at"), "recent_retrieved_at": recent_data.get("retrieved_at"),
        "errors": [item["error"] for item in (historical, recent_data) if item.get("error")]}
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "lat": lat, "lon": lon,
        "forecast": forecast_context(environment, today), "drought": drought,
        "sources": [{"title": "ERA5 archive via Open-Meteo", "url": ARCHIVE_SOURCE},
            {"title": "Open-Meteo weather forecasts", "url": "https://open-meteo.com/en/docs"},
            {"title": "GloFAS river discharge via Open-Meteo", "url": "https://open-meteo.com/en/docs/flood-api"},
            {"title": "Official NDMA Sachet alerts", "url": "https://sachet.ndma.gov.in/"}],
        "limitations": ["Research context, not an operational warning or drought declaration.",
            "No SPI distribution fitting, soil-moisture deficit, crop stress, local impact validation, or calibrated hazard probability is implemented.",
            "ERA5 may lag several days. A lagged comparison uses the latest valid date only when at most 10 days behind the desired end-date and labels it explicitly. Incomplete windows yield no percentile.",
            "At least 20 complete seasonal historical windows are required; 1991 baseline windows crossing into 1990 are excluded when unavailable.",
            "A coarse river grid can select a different river. Daily flow maxima across forecast dates are not sub-daily flood peaks."]}
