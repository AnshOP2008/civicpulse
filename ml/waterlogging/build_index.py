"""Builds the Hyderabad locality waterlogging RISK INDEX (data/climate/waterlogging_index.json).

This is a heuristic index, not a trained or validated prediction model. It ranks the app's 30 localities
(data/geo/localities.json) by how prone their terrain and rainfall climate make them to standing water:

  terrain  (Open-Meteo elevation API, Copernicus 90 m DEM, sampled on a ~550 m grid over the city)
    - relative_low_1km : locality elevation minus the mean elevation within 1 km   (lower = more water collects)
    - relative_low_3km : the same within 3 km                                       (broad valleys / lake beds)
    - upstream_cells   : D8 flow accumulation on the grid, max within 600 m         (how much land drains here)
  rainfall (Open-Meteo ERA5 archive, 2015–2021, daily totals at each locality)
    - heavy_days_per_yr: days with >= 64.5 mm (IMD "heavy rain")
    - p99_daily_mm     : 99th percentile of wet-day rainfall

Each feature becomes a 0–1 percentile rank across the 30 localities (oriented so 1 = more prone) and the index
is a FIXED weighted mean (weights chosen before looking at any validation labels):
    0.30 relative_low_1km + 0.20 relative_low_3km + 0.30 upstream_cells + 0.10 heavy_days + 0.10 p99_daily
Levels: top third = high, middle third = medium, bottom third = low (tertiles of the index).

The 2019 list is NOT an input to this static index (it is used to check it). The API adds it, and app reports,
as separate live components (services/api/app/climate/waterlogging.py).

Validation (weak): data/climate/ghmc_waterlogging_areas_2019.json lists areas named in a 2019 news report of a
GHMC waterlogging-points list. A locality counts as "named" if its name appears there. We report ROC-AUC of
the index (and of each feature) for separating named from not-named localities. "Not named" is NOT a negative
label in reality (the article text names only some areas), so the numbers are indicative only.

Run:  PYTHONUTF8=1 .venv/Scripts/python ml/waterlogging/build_index.py
"""
import json
import math
import time
from datetime import datetime, UTC
from pathlib import Path
from urllib.parse import urlencode

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "climate"
GRID_FILE = OUT_DIR / "hyd_elevation_grid.json"
RAIN_FILE = OUT_DIR / "hyd_locality_rain_2015_2021.json"
INDEX_FILE = OUT_DIR / "waterlogging_index.json"
KNOWN_FILE = OUT_DIR / "ghmc_waterlogging_areas_2019.json"
UA = {"User-Agent": "civic-climate-app/1.0 (community climate prototype)"}

LAT0, LAT1, LNG0, LNG1, STEP = 17.27, 17.59, 78.27, 78.63, 0.005
WEIGHTS = {"relative_low_1km": 0.30, "relative_low_3km": 0.20, "upstream_cells": 0.30,
           "heavy_days_per_yr": 0.10, "p99_daily_mm": 0.10}


def get(url: str) -> dict:
    for attempt in range(5):
        try:
            r = httpx.get(url, headers=UA, timeout=60)
            if r.status_code == 429:
                time.sleep(20 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError:
            if attempt == 4:
                raise
            time.sleep(5)
    raise RuntimeError("rate limited")


def elevation_grid() -> dict:
    if GRID_FILE.exists():
        return json.loads(GRID_FILE.read_text())
    lats = np.round(np.arange(LAT0, LAT1 + 1e-9, STEP), 4)
    lngs = np.round(np.arange(LNG0, LNG1 + 1e-9, STEP), 4)
    pts = [(la, ln) for la in lats for ln in lngs]
    elev = []
    for i in range(0, len(pts), 100):
        chunk = pts[i:i + 100]
        d = get("https://api.open-meteo.com/v1/elevation?" + urlencode(
            {"latitude": ",".join(str(p[0]) for p in chunk), "longitude": ",".join(str(p[1]) for p in chunk)}))
        elev += d["elevation"]
        time.sleep(0.4)
    grid = {"source_url": "https://open-meteo.com/en/docs/elevation-api", "dem": "Copernicus GLO-90 via Open-Meteo",
            "lat0": LAT0, "lng0": LNG0, "step_deg": STEP, "n_lat": len(lats), "n_lng": len(lngs),
            "retrieved_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "elevation_m": np.array(elev, dtype=float).reshape(len(lats), len(lngs)).tolist()}
    GRID_FILE.write_text(json.dumps(grid, separators=(",", ":")))
    return grid


def flow_accumulation(z: np.ndarray) -> np.ndarray:
    """D8 flow accumulation (cells draining through each cell, itself included). Pits keep their water."""
    n, m = z.shape
    order = np.argsort(z, axis=None)[::-1]                    # highest first
    acc = np.ones_like(z)
    for flat in order:
        i, j = divmod(int(flat), m)
        best, target = 0.0, None
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                if (di or dj) and 0 <= i + di < n and 0 <= j + dj < m:
                    drop = (z[i, j] - z[i + di, j + dj]) / math.hypot(di, dj)
                    if drop > best:
                        best, target = drop, (i + di, j + dj)
        if target:
            acc[target] += acc[i, j]
    return acc


def rain_stats(locs: list[dict]) -> dict:
    cache = json.loads(RAIN_FILE.read_text()) if RAIN_FILE.exists() else {"source_url": "https://open-meteo.com/en/docs/historical-weather-api", "series": {}}
    for loc in locs:
        if loc["id"] in cache["series"]:
            continue
        d = get("https://archive-api.open-meteo.com/v1/archive?" + urlencode({
            "latitude": loc["lat"], "longitude": loc["lng"], "start_date": "2015-01-01", "end_date": "2021-12-31",
            "daily": "precipitation_sum", "timezone": "Asia/Kolkata"}))
        cache["series"][loc["id"]] = {"grid_lat": d["latitude"], "grid_lng": d["longitude"],
                                      "precip_mm": d["daily"]["precipitation_sum"]}
        RAIN_FILE.write_text(json.dumps(cache, separators=(",", ":")))
        time.sleep(1.0)
    out = {}
    for loc in locs:
        s = np.array([v for v in cache["series"][loc["id"]]["precip_mm"] if v is not None], dtype=float)
        wet = s[s >= 1.0]
        out[loc["id"]] = {"heavy_days_per_yr": float((s >= 64.5).sum() / 7.0),
                          "p99_daily_mm": float(np.percentile(wet, 99)),
                          "era5_cell": [cache["series"][loc["id"]]["grid_lat"], cache["series"][loc["id"]]["grid_lng"]]}
    return out


def pct_rank(values: list[float]) -> list[float]:
    """Average-rank percentile in [0, 1] (ties share a rank)."""
    a = np.asarray(values, dtype=float)
    order = a.argsort()
    ranks = np.empty(len(a))
    ranks[order] = np.arange(len(a))
    for v in np.unique(a):                                   # average ties
        ranks[a == v] = ranks[a == v].mean()
    return (ranks / (len(a) - 1)).tolist()


def auc(scores: list[float], labels: list[int]) -> float | None:
    pos = [s for s, named in zip(scores, labels, strict=False) if named]
    neg = [s for s, named in zip(scores, labels, strict=False) if not named]
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def bootstrap_ci(scores, labels, n=2000, seed=7):
    rng = np.random.default_rng(seed)
    idx = np.arange(len(scores))
    vals = []
    for _ in range(n):
        b = rng.choice(idx, len(idx))
        a = auc([scores[i] for i in b], [labels[i] for i in b])
        if a is not None:
            vals.append(a)
    return [round(float(np.percentile(vals, 2.5)), 3), round(float(np.percentile(vals, 97.5)), 3)]


def main():
    locs = json.loads((ROOT / "data" / "geo" / "localities.json").read_text(encoding="utf-8"))
    grid = elevation_grid()
    z = np.array(grid["elevation_m"], dtype=float)
    acc = flow_accumulation(z)
    lat_c = grid["lat0"] + np.arange(grid["n_lat"]) * grid["step_deg"]
    lng_c = grid["lng0"] + np.arange(grid["n_lng"]) * grid["step_deg"]
    LA, LN = np.meshgrid(lat_c, lng_c, indexing="ij")

    def km(lat, lng):
        return np.hypot((LA - lat) * 111.0, (LN - lng) * 111.0 * math.cos(math.radians(lat)))

    rain = rain_stats(locs)
    rows = []
    for loc in locs:
        d = km(loc["lat"], loc["lng"])
        here = z[d <= 0.30].mean() if (d <= 0.30).any() else z.flat[d.argmin()]
        rows.append({
            "id": loc["id"], "name": loc["name"], "zone": loc["zone"], "lat": loc["lat"], "lng": loc["lng"],
            "elevation_m": round(float(here), 1),
            "relative_low_1km": round(float(here - z[d <= 1.0].mean()), 2),
            "relative_low_3km": round(float(here - z[d <= 3.0].mean()), 2),
            "upstream_cells": int(acc[d <= 0.6].max()),
            "heavy_days_per_yr": round(rain[loc["id"]]["heavy_days_per_yr"], 2),
            "p99_daily_mm": round(rain[loc["id"]]["p99_daily_mm"], 1),
            "era5_cell": rain[loc["id"]]["era5_cell"],
        })
    # Orient every feature so that higher = more prone, then rank.
    oriented = {"relative_low_1km": [-r["relative_low_1km"] for r in rows],
                "relative_low_3km": [-r["relative_low_3km"] for r in rows],
                "upstream_cells": [math.log(r["upstream_cells"]) for r in rows],
                "heavy_days_per_yr": [r["heavy_days_per_yr"] for r in rows],
                "p99_daily_mm": [r["p99_daily_mm"] for r in rows]}
    ranks = {k: pct_rank(v) for k, v in oriented.items()}
    for i, r in enumerate(rows):
        r["components"] = {k: round(ranks[k][i], 3) for k in WEIGHTS}
        r["index"] = round(sum(WEIGHTS[k] * ranks[k][i] for k in WEIGHTS), 3)
    cut_hi, cut_med = np.quantile([r["index"] for r in rows], [2 / 3, 1 / 3])
    for r in rows:
        r["level"] = "high" if r["index"] >= cut_hi else "medium" if r["index"] >= cut_med else "low"

    known = json.loads(KNOWN_FILE.read_text(encoding="utf-8"))
    named = {a.lower() for a in known["areas"]}
    labels = [int(r["name"].lower() in named) for r in rows]
    for r, named in zip(rows, labels, strict=False):
        r["named_in_2019_list"] = bool(named)
    validation = {
        "labels": "Locality named in the 2019 GHMC waterlogging-areas news report (see source_url) vs not named.",
        "source_url": known["source_url"],
        "n_named": sum(labels), "n_not_named": len(labels) - sum(labels),
        "auc_index": round(auc([r["index"] for r in rows], labels), 3),
        "auc_index_95ci_bootstrap": bootstrap_ci([r["index"] for r in rows], labels),
        "auc_by_feature": {k: round(auc(ranks[k], labels), 3) for k in WEIGHTS},
        "named_share_by_level": {lvl: f"{sum(named for r, named in zip(rows, labels, strict=False) if r['level'] == lvl)}/"
                                      f"{sum(1 for r in rows if r['level'] == lvl)}" for lvl in ("high", "medium", "low")},
        "caveat": "Weak labels: the article text names only some areas, so 'not named' is not 'never waterlogs'. "
                  "Weights were fixed before this check and were not tuned on it. AUC 0.5 = no better than chance; "
                  "below 0.5 means the terrain index ranks the named localities LOWER than the others.",
    }
    era5_cells = {tuple(r["era5_cell"]) for r in rows}
    out = {
        "kind": "risk_index",
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "weights": WEIGHTS,
        "levels": {"high": round(float(cut_hi), 3), "medium": round(float(cut_med), 3)},
        "inputs": {"elevation_source_url": grid["source_url"], "rain_source_url": "https://open-meteo.com/en/docs/historical-weather-api",
                   "grid_step_deg": grid["step_deg"], "rain_period": "2015-2021",
                   "distinct_era5_cells": len(era5_cells)},
        "validation": validation,
        "localities": sorted(rows, key=lambda r: -r["index"]),
    }
    INDEX_FILE.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(validation, indent=1))
    for r in out["localities"]:
        print(f"{r['index']:.3f} {r['level']:6s} {'*' if r['named_in_2019_list'] else ' '} {r['name']:15s} "
              f"z={r['elevation_m']} rel1={r['relative_low_1km']} rel3={r['relative_low_3km']} up={r['upstream_cells']} "
              f"hd={r['heavy_days_per_yr']} p99={r['p99_daily_mm']}")
    print("distinct ERA5 cells:", len(era5_cells))


if __name__ == "__main__":
    main()
