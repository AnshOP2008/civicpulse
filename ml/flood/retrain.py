"""Retrain the 24/48/72 h flood classifiers on data through the latest available day and compare with the shipped models.

Same 12 features and the same flood thresholds (95th percentile of 2015–2021 discharge) as the shipped models, so the
app's live inference is unchanged. Hyperparameters are tuned with training 2015–2019 / validation 2020–2021; the chosen
setting is refit on 2015–2021 and scored once on 2022 onwards, next to the shipped models on the very same rows.

Usage: python retrain.py --shipped ../models/flood --out out [--end 2026-11-20]
"""
import argparse
import itertools
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import requests
from sklearn.metrics import fbeta_score, precision_score, recall_score, roc_auc_score
from xgboost import XGBClassifier

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from features import FEATURE_NAMES, engineer_features_for_district  # noqa: E402

DISTRICTS = {"bhadradri_kothagudem": (17.55, 80.62), "mulugu": (18.19, 80.00), "nizamabad": (18.67, 78.09),
             "adilabad": (19.67, 78.53)}
HORIZONS = ("24h", "48h", "72h")


def get(url, params):
    for i in range(6):
        try:
            r = requests.get(url, params=params, timeout=120)
            if r.status_code == 429:
                time.sleep(30 * (i + 1)); continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            time.sleep(5 * (i + 1))
    raise RuntimeError("download failed")


def download(slug, lat, lon, end):
    parts = []
    for y in range(2015, int(end[:4]) + 1):
        a, b = f"{y}-01-01", min(f"{y}-12-31", end)
        w = get("https://archive-api.open-meteo.com/v1/archive", {"latitude": lat, "longitude": lon, "start_date": a,
                "end_date": b, "daily": "precipitation_sum", "hourly": "soil_moisture_0_to_7cm", "timezone": "Asia/Kolkata"})
        f = get("https://flood-api.open-meteo.com/v1/flood", {"latitude": lat, "longitude": lon, "start_date": a,
                "end_date": b, "daily": "river_discharge"})
        d = pd.DataFrame({"date": w["daily"]["time"], "precip_mm": w["daily"]["precipitation_sum"]})
        h = pd.DataFrame({"time": w["hourly"]["time"], "sm": w["hourly"]["soil_moisture_0_to_7cm"]})
        h["date"] = h["time"].str[:10]
        d = d.merge(h.groupby("date")["sm"].mean().rename("soil_moisture").reset_index(), on="date", how="left")
        d = d.merge(pd.DataFrame({"date": f["daily"]["time"], "river_discharge": f["daily"]["river_discharge"]}), on="date", how="left")
        parts.append(d)
        time.sleep(1)
    df = pd.concat(parts).dropna(subset=["river_discharge"])
    df["district_slug"] = slug
    return df


def metrics(y, p, thr=0.5):
    yhat = (p >= thr).astype(int)
    return {"precision": round(precision_score(y, yhat, zero_division=0), 4), "recall": round(recall_score(y, yhat, zero_division=0), 4),
            "f2": round(fbeta_score(y, yhat, beta=2, zero_division=0), 4), "roc_auc": round(roc_auc_score(y, p), 4) if len(set(y)) > 1 else None,
            "positives": int(y.sum()), "n": int(len(y))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shipped", default="../models/flood")
    ap.add_argument("--out", default="out")
    ap.add_argument("--end", default=(date.today() - timedelta(days=7)).isoformat())
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    thresholds = json.loads((Path(a.shipped) / "thresholds.json").read_text())
    cache = out / "districts.csv"
    if cache.exists():
        raw = pd.read_csv(cache)
    else:
        raw = pd.concat([download(s, *ll, a.end) for s, ll in DISTRICTS.items()])
        raw.to_csv(cache, index=False)
    frames = [engineer_features_for_district(g, thresholds[s]) for s, g in raw.groupby("district_slug")]
    df = pd.concat(frames, ignore_index=True)
    print("rows", len(df), "range", df["date"].min(), df["date"].max(), flush=True)

    grid = list(itertools.product([120, 300, 600], [3, 4, 6], [0.03, 0.05, 0.1], [1, 5]))
    result = {"data_end": df["date"].max(), "test_period": f"2022-01-01 to {df['date'].max()}", "horizons": {}}
    for h in HORIZONS:
        t, v = f"target_{h}", f"valid_target_{h}"
        d = df[df[v]]
        fit, val = d[d["date"] <= "2019-12-31"], d[(d["date"] >= "2020-01-01") & (d["date"] <= "2021-12-31")]
        train, test = d[d["date"] <= "2021-12-31"], d[d["date"] >= "2022-01-01"]
        spw = lambda y: (len(y) - y.sum()) / max(1, y.sum())
        best = None
        for n, depth, lr, mcw in grid:
            m = XGBClassifier(n_estimators=n, max_depth=depth, learning_rate=lr, min_child_weight=mcw, subsample=0.8,
                              colsample_bytree=0.8, scale_pos_weight=spw(fit[t]), random_state=42, eval_metric="logloss", n_jobs=32)
            m.fit(fit[FEATURE_NAMES], fit[t])
            s = metrics(val[t].to_numpy(), m.predict_proba(val[FEATURE_NAMES])[:, 1])["f2"]
            if best is None or s > best[0]:
                best = (s, dict(n_estimators=n, max_depth=depth, learning_rate=lr, min_child_weight=mcw))
        new = XGBClassifier(**best[1], subsample=0.8, colsample_bytree=0.8, scale_pos_weight=spw(train[t]), random_state=42,
                            eval_metric="logloss", n_jobs=32)
        new.fit(train[FEATURE_NAMES], train[t])
        old = joblib.load(Path(a.shipped) / f"flood_{h}.joblib")
        y = test[t].to_numpy()
        result["horizons"][h] = {"chosen_params": best[1], "validation_f2": best[0],
                                 "new": metrics(y, new.predict_proba(test[FEATURE_NAMES])[:, 1]),
                                 "shipped": metrics(y, old.predict_proba(test[FEATURE_NAMES])[:, 1]),
                                 "persistence": metrics(y, test["flood_today"].to_numpy().astype(float))}
        joblib.dump(new, out / f"flood_{h}.joblib")
        print(h, json.dumps(result["horizons"][h]), flush=True)
    result["trained_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (out / "retrain_results.json").write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
