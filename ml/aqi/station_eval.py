"""Check the CAMS-trained AQI forecaster against a real ground monitor in Hyderabad.

Ground truth: the U.S. Department of State Hyderabad PM2.5 monitor (AirNow site DS1010005, 17.38405 N 78.45636 E),
hourly, read keyless from the OpenAQ public S3 archive (location 8557, records/csv.gz). The station only measures
PM2.5, so station AQI is the US EPA PM2.5 AQI of the trailing 24-hour mean (the same averaging Open-Meteo uses for
its CAMS us_aqi PM2.5 sub-index). We compare, at every forecast hour t and horizon h:

  cams_analysis    CAMS us_aqi at t+h (the forecaster's own training target; multi-pollutant)
  cams_pm25_aqi    PM2.5-only AQI of CAMS pm2_5 at t+h (apples to apples with the station)
  forecaster       the shipped model (LightGBM / GRU per horizon, as chosen) issued at t for t+h
  forecaster+bias  forecaster passed through a station bias-correction fitted on CAMS-analysis -> station pairs

Bias correction (time split, never touching test): fit on 2023-01-01..2024-12-31 pairs of (CAMS us_aqi(t), station
AQI(t)), candidates {none, linear, linear per season (Jun-Sep monsoon vs rest)}, chosen on validation
2025-01-01..2025-06-30 by forecaster+bias MAE vs station at each horizon, refit on all pre-test data, then scored
once on test (2025-07-01 onwards, ends when the station stops reporting: April 2026).

Usage: python station_eval.py --cache ../models/aqi/station --out ../models/aqi/station_eval.json
"""
import argparse
import gzip
import io
import json
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import features as F  # noqa: E402
from gru import SEQ, make_net  # noqa: E402

S3 = "https://openaq-data-archive.s3.amazonaws.com"
LOCATION = 8557
LAT, LNG = 17.38405, 78.45636
VAL_START, TEST_START = "2025-01-01", "2025-07-01"
FIT_START = "2023-01-01"
PM25_BP = [(0.0, 9.0, 0, 50), (9.1, 35.4, 51, 100), (35.5, 55.4, 101, 150), (55.5, 125.4, 151, 200),
           (125.5, 225.4, 201, 300), (225.5, 325.4, 301, 500)]    # US EPA 2024 PM2.5 breakpoints
BANDS = [50, 100, 150, 200, 300]


def pm25_aqi(c):
    c = np.floor(np.asarray(c, float) * 10) / 10
    out = np.full(c.shape, np.nan)
    for lo, hi, alo, ahi in PM25_BP:
        m = (c >= lo) & (c <= hi + 0.05)
        out[m] = (ahi - alo) / (hi - lo) * (c[m] - lo) + alo
    out[c > 325.4] = 500
    return out


def http():
    import httpx
    return httpx.Client(timeout=60)


def station(cache: Path) -> pd.DataFrame:
    p = cache / f"openaq_{LOCATION}.csv"
    if p.exists():
        return pd.read_csv(p, parse_dates=["time"])
    c, keys, token = http(), [], None
    while True:
        prm = {"list-type": "2", "prefix": f"records/csv.gz/locationid={LOCATION}/"}
        if token:
            prm["continuation-token"] = token
        x = c.get(S3 + "/", params=prm).text
        keys += re.findall(r"<Key>([^<]+)</Key>", x)
        m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", x)
        if not m:
            break
        token = m.group(1)
    keys = [k for k in keys if re.search(r"year=(2022|2023|2024|2025|2026)", k)]
    rows = []
    for i, k in enumerate(keys):
        for a in range(4):
            try:
                rows.append(pd.read_csv(io.BytesIO(gzip.decompress(c.get(S3 + "/" + k).content))))
                break
            except Exception:
                time.sleep(2 * (a + 1))
        if i % 200 == 0:
            print("station files", i, "/", len(keys), flush=True)
    d = pd.concat(rows)
    d = d[d["parameter"] == "pm25"]
    d["time"] = pd.to_datetime(d["datetime"].str[:19])          # local IST wall time, as in the CAMS frame
    d = d.groupby("time", as_index=False)["value"].mean().rename(columns={"value": "pm25"})
    d.to_csv(p, index=False)
    return d


def cams(cache: Path) -> pd.DataFrame:
    p = cache / "cams_hyderabad.csv"
    if p.exists():
        return pd.read_csv(p, parse_dates=["time"])
    import types
    import httpx
    shim = types.ModuleType("requests")
    shim.get = lambda url, params=None, timeout=None: httpx.get(url, params=params, timeout=timeout)
    shim.RequestException = httpx.HTTPError
    sys.modules.setdefault("requests", shim)
    from collect import city_frame
    d = city_frame(17.385, 78.4867, date(2022, 12, 1), date(2026, 4, 30))
    d.to_csv(p, index=False)
    return d


def forecaster(models_dir: Path, hist: pd.DataFrame) -> pd.DataFrame:
    """Shipped per-horizon forecasts issued at every hour (same code path as services/api/app/climate/aqi_infer.py)."""
    import lightgbm as lgb
    import torch
    meta = json.loads((models_dir / "metrics.json").read_text())
    cols = json.loads((models_dir / "features.json").read_text())
    city = meta["cities"].index("hyderabad")
    frame = F.build(hist, city)
    out = pd.DataFrame({"time": frame["time"]})
    ok = frame["aqi_lag0"].notna().to_numpy()
    for h in F.HORIZONS:
        m = lgb.Booster(model_file=str(models_dir / f"lgbm_{h}h.txt"))
        out[f"lgbm_{h}"] = np.where(ok, m.predict(frame[cols]), np.nan)
    sc = np.load(models_dir / "gru_scaler.npz", allow_pickle=False)
    gcols = [str(c) for c in sc["cols"]]
    net = make_net(len(gcols), len(meta["cities"]), len(F.HORIZONS))
    net.load_state_dict(torch.load(models_dir / "gru.pt", map_location="cpu", weights_only=True))
    net.eval()
    X = ((frame[gcols].to_numpy(float) - sc["mean"]) / sc["std"]).astype(np.float32)
    good = ~np.isnan(X).any(1)
    full = np.convolve(good.astype(int), np.ones(SEQ, int), "full")[:len(good)] == SEQ
    idx = np.nonzero(full)[0]
    P = np.full((len(frame), len(F.HORIZONS)), np.nan)
    with torch.no_grad():
        for i in range(0, len(idx), 2048):
            b = idx[i:i + 2048]
            xb = torch.as_tensor(np.stack([X[j - SEQ + 1:j + 1] for j in b]))
            P[b] = (net(xb, torch.full((len(b),), city)) * float(sc["y_scale"])).numpy()
    for k, h in enumerate(F.HORIZONS):
        out[f"gru_{h}"] = P[:, k]
        kind = meta["chosen"][f"{h}h"]
        out[f"fc_{h}"] = out[f"{'gru' if kind == 'gru' else 'lgbm'}_{h}"].fillna(out[f"lgbm_{h}"])
    return out, meta


def scores(y, p):
    y, p = np.asarray(y, float), np.asarray(p, float)
    m = ~np.isnan(y) & ~np.isnan(p)
    y, p = y[m], p[m]
    e = p - y
    return {"mae": round(float(np.abs(e).mean()), 2), "bias": round(float(e.mean()), 2),
            "rmse": round(float(np.sqrt((e ** 2).mean())), 2), "r": round(float(np.corrcoef(y, p)[0, 1]), 3),
            "band_accuracy": round(float((np.digitize(y, BANDS, right=True) == np.digitize(p, BANDS, right=True)).mean()), 3),
            "n": int(m.sum())}


def fit_corr(kind, x, y, month):
    m = ~np.isnan(x) & ~np.isnan(y)
    x, y, month = x[m], y[m], month[m]
    if kind == "none":
        return {}
    if kind == "linear":
        b, a = np.polyfit(x, y, 1)
        return {"all": [float(a), float(b)]}
    if kind == "seasonal_linear":
        mon = np.isin(month, [6, 7, 8, 9])
        return {s: [float(v) for v in np.polyfit(x[k], y[k], 1)[::-1]] for s, k in (("monsoon", mon), ("rest", ~mon))}
    raise ValueError(kind)


def apply_corr(kind, prm, x, month):
    if kind == "none":
        return x
    if kind == "linear":
        a, b = prm["all"]
        return np.clip(a + b * x, 0, 500)
    mon = np.isin(month, [6, 7, 8, 9])
    a1, b1 = prm["monsoon"]
    a0, b0 = prm["rest"]
    return np.clip(np.where(mon, a1 + b1 * x, a0 + b0 * x), 0, 500)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=str(HERE.parent / "models" / "aqi" / "station"))
    ap.add_argument("--models", default=str(HERE.parent / "models" / "aqi"))
    ap.add_argument("--out", default=str(HERE.parent / "models" / "aqi" / "station_eval.json"))
    a = ap.parse_args()
    cache = Path(a.cache)
    cache.mkdir(parents=True, exist_ok=True)
    st = station(cache)
    hist = cams(cache).sort_values("time").drop_duplicates("time")
    st = st.set_index("time").asfreq("h")
    st["pm25_24h"] = st["pm25"].rolling(24, min_periods=18).mean()
    st["station_aqi"] = pm25_aqi(st["pm25_24h"].to_numpy())
    st_end = str(st["pm25"].dropna().index.max())
    print("station hours", int(st["pm25"].notna().sum()), st["pm25"].dropna().index.min(), "->", st_end, flush=True)

    fc, meta = forecaster(Path(a.models), hist[["time"] + [c for c in hist.columns if c != "time"]])
    cm = hist.set_index("time").asfreq("h")
    cm["cams_pm25_aqi"] = pm25_aqi(cm["pm2_5"].rolling(24, min_periods=18).mean().to_numpy())
    base = fc.set_index("time").join(cm[["us_aqi", "cams_pm25_aqi", "pm2_5"]]).join(st[["station_aqi", "pm25"]])
    month = base.index.month.to_numpy()
    res = {"station": {"source": "OpenAQ public S3 archive (keyless), location 8557 = AirNow DS1010005 "
                                 "'U.S. Department of State India - Hyderabad', PM2.5 hourly",
                       "lat": LAT, "lng": LNG, "station_hours": int(st["pm25"].notna().sum()), "station_last_hour": st_end,
                       "station_aqi": "US EPA PM2.5 AQI (2024 breakpoints) of trailing 24-h mean"},
           "split": {"bias_fit": f"{FIT_START} to {VAL_START}", "validation": f"{VAL_START} to {TEST_START}",
                     "test": f">= {TEST_START} (until station data ends)"},
           "concurrent": {}, "horizons": {}}
    # same-hour agreement (no forecasting): CAMS vs station
    for split, lo, hi in (("validation", VAL_START, TEST_START), ("test", TEST_START, "2100")):
        w = base[(base.index >= lo) & (base.index < hi)]
        res["concurrent"][split] = {"cams_us_aqi_vs_station_aqi": scores(w["station_aqi"], w["us_aqi"]),
                                    "cams_pm25_aqi_vs_station_aqi": scores(w["station_aqi"], w["cams_pm25_aqi"]),
                                    "cams_pm25_vs_station_pm25_ugm3": scores(w["pm25"], w["pm2_5"])}
    kinds = ("none", "linear", "seasonal_linear")
    for h in F.HORIZONS:
        tgt = base["station_aqi"].shift(-h).to_numpy()               # station AQI at t+h, aligned to issue time t
        cams_t = base["us_aqi"].shift(-h).to_numpy()
        camspm_t = base["cams_pm25_aqi"].shift(-h).to_numpy()
        fch = base[f"fc_{h}"].to_numpy()
        tmon = pd.Series(month).shift(-h).bfill().to_numpy()
        t = base.index
        fitm = (t >= FIT_START) & (t < VAL_START)
        valm = (t >= VAL_START) & (t < TEST_START)
        prem = (t >= FIT_START) & (t < TEST_START)
        testm = t >= TEST_START
        sx, sy = base["us_aqi"].to_numpy(), base["station_aqi"].to_numpy()        # concurrent pairs for the fit
        val_mae = {}
        for k in kinds:
            prm = fit_corr(k, sx[fitm], sy[fitm], month[fitm])
            val_mae[k] = scores(tgt[valm], apply_corr(k, prm, fch[valm], tmon[valm]))["mae"]
        chosen = min(val_mae, key=val_mae.get)
        prm = fit_corr(chosen, sx[prem], sy[prem], month[prem])
        pers = base["station_aqi"].to_numpy()        # station persistence: needs the station live (reference only)
        res["horizons"][f"{h}h"] = {
            "forecaster_model": meta["chosen"][f"{h}h"],
            "validation_mae_by_correction": val_mae, "chosen_correction": chosen, "correction_params": prm,
            "test": {"forecaster_vs_station": scores(tgt[testm], fch[testm]),
                     "forecaster_plus_bias_vs_station": scores(tgt[testm], apply_corr(chosen, prm, fch[testm], tmon[testm])),
                     "cams_analysis_at_target_vs_station": scores(tgt[testm], cams_t[testm]),
                     "cams_pm25_aqi_at_target_vs_station": scores(tgt[testm], camspm_t[testm]),
                     "station_persistence_vs_station": scores(tgt[testm], pers[testm]),
                     "forecaster_vs_cams_target": scores(cams_t[testm], fch[testm])}}
        print(h, json.dumps(res["horizons"][f"{h}h"]), flush=True)
    res["evaluated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    Path(a.out).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
