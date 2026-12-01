"""Daily normal maximum temperature for Hyderabad from the ERA5 archive, 2015–2021
(data/climate/hyd_tmax_normals.json), used by the heatwave rules in services/api/app/climate/heat.py.

normal(day-of-year) = mean of daily max 2 m temperature over 2015–2021 within ±7 calendar days (15-day window,
7 years ≈ 105 values per day). Feb 29 is folded into Feb 28. IMD uses 30-year station normals; this 7-year
reanalysis normal is an approximation.

Run:  PYTHONUTF8=1 .venv/Scripts/python ml/waterlogging/build_heat_normals.py
"""
import json
from datetime import date, datetime, UTC
from pathlib import Path
from urllib.parse import urlencode

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "climate" / "hyd_tmax_normals.json"
LAT, LNG = 17.385, 78.4867


def main():
    url = "https://archive-api.open-meteo.com/v1/archive?" + urlencode({
        "latitude": LAT, "longitude": LNG, "start_date": "2015-01-01", "end_date": "2021-12-31",
        "daily": "temperature_2m_max", "timezone": "Asia/Kolkata", "models": "era5"})
    d = httpx.get(url, timeout=60, headers={"User-Agent": "civic-climate-app/1.0"}).json()
    by_doy: dict[int, list[float]] = {i: [] for i in range(1, 366)}
    for t, v in zip(d["daily"]["time"], d["daily"]["temperature_2m_max"], strict=False):
        if v is None:
            continue
        day = date.fromisoformat(t)
        if day.month == 2 and day.day == 29:
            day = day.replace(day=28)
        doy = date(2015, day.month, day.day).timetuple().tm_yday     # non-leap calendar
        by_doy[doy].append(float(v))
    normals = {}
    for doy in range(1, 366):
        window = [by_doy[(doy - 1 + k) % 365 + 1] for k in range(-7, 8)]
        vals = [v for w in window for v in w]
        normals[date.fromordinal(date(2015, 1, 1).toordinal() + doy - 1).strftime("%m-%d")] = round(float(np.mean(vals)), 2)
    out = {"source_url": "https://open-meteo.com/en/docs/historical-weather-api", "model": "era5",
           "location": {"lat": LAT, "lng": LNG, "grid_lat": d["latitude"], "grid_lng": d["longitude"]},
           "period": "2015-2021", "window_days": 15, "variable": "temperature_2m_max (°C)",
           "built_at": datetime.now(UTC).isoformat(timespec="seconds"), "normal_tmax_c": normals}
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    vals = list(normals.values())
    print("min", min(vals), "max", max(vals), "May-15", normals["05-15"], "Nov-30", normals["11-30"])


if __name__ == "__main__":
    main()
