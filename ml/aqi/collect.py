"""Collect hourly air-quality (CAMS via Open-Meteo) and weather (ERA5 via Open-Meteo) history for Telangana cities.

Writes one CSV per city to <out>/<slug>.csv with columns: time (IST), the pollutants, US AQI and weather.
Missing hours stay missing (never filled). Usage: python collect.py --out data/aqi --start 2020-01-01
"""
import argparse
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

CITIES = {
    "hyderabad": (17.385, 78.4867), "warangal": (17.9689, 79.5941), "karimnagar": (18.4386, 79.1288),
    "nizamabad": (18.6725, 78.0941), "khammam": (17.2473, 80.1514), "mahbubnagar": (16.7488, 78.0035),
    "nalgonda": (17.0575, 79.2671), "adilabad": (19.6641, 78.5320), "ramagundam": (18.7550, 79.4740),
    "siddipet": (18.1018, 78.8520),
}
AIR_VARS = "us_aqi,pm2_5,pm10,nitrogen_dioxide,ozone,carbon_monoxide,sulphur_dioxide,dust,aerosol_optical_depth"
WX_VARS = ("temperature_2m,relative_humidity_2m,dew_point_2m,precipitation,surface_pressure,wind_speed_10m,"
           "wind_direction_10m,boundary_layer_height,cloud_cover,shortwave_radiation")
TZ = "Asia/Kolkata"


def get(url, params, tries=5):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=120)
            if r.status_code == 429:
                time.sleep(30 * (i + 1))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))


def chunks(start: date, end: date, days=365):
    cur = start
    while cur <= end:
        nxt = min(end, cur + timedelta(days=days - 1))
        yield cur, nxt
        cur = nxt + timedelta(days=1)


def city_frame(lat, lng, start, end):
    air, wx = [], []
    for a, b in chunks(start, end):
        j = get("https://air-quality-api.open-meteo.com/v1/air-quality",
                {"latitude": lat, "longitude": lng, "hourly": AIR_VARS, "timezone": TZ,
                 "start_date": a.isoformat(), "end_date": b.isoformat()})
        air.append(pd.DataFrame(j["hourly"]))
        j = get("https://archive-api.open-meteo.com/v1/archive",
                {"latitude": lat, "longitude": lng, "hourly": WX_VARS, "timezone": TZ,
                 "start_date": a.isoformat(), "end_date": b.isoformat()})
        wx.append(pd.DataFrame(j["hourly"]))
        time.sleep(1)
    df = pd.concat(air).merge(pd.concat(wx), on="time", how="left")
    df["time"] = pd.to_datetime(df["time"])
    return df.drop_duplicates("time").sort_values("time")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/aqi")
    ap.add_argument("--start", default="2020-01-01")
    ap.add_argument("--end", default=(date.today() - timedelta(days=6)).isoformat())   # ERA5 lags ~5 days
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for slug, (lat, lng) in CITIES.items():
        p = out / f"{slug}.csv"
        if p.exists():
            print("skip", slug)
            continue
        df = city_frame(lat, lng, date.fromisoformat(a.start), date.fromisoformat(a.end))
        df.to_csv(p, index=False)
        print(slug, len(df), "rows,", int(df["us_aqi"].notna().sum()), "with AQI,",
              df.loc[df["us_aqi"].notna(), "time"].min(), "→", df["time"].max(), flush=True)


if __name__ == "__main__":
    main()
