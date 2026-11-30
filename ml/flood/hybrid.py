"""Can anything beat persistence ("flooded today -> flooded tomorrow") honestly? Compares, per horizon, on the same rows:

  persistence                      flood_today as the forecast
  shipped@0.5                      the shipped XGBoost recipe (12 features), threshold 0.5
  <base>@tuned                     XGBoost, decision threshold tuned
  <base>|persist                   "flooded today OR p >= t"
  <base>:two-thr                   p >= t1 if flooded today else p >= t0 (contains both rules above)
  <base>:stack                     logistic regression on [flood_today, logit p, flood_today * logit p]

for two XGBoost bases: "base" (the shipped 12 features and hyperparameters) and "plus" (the same plus five
persistence-type features that live inference can also build: discharge / threshold today and yesterday, days above
threshold in the last 4 days, flood_today, 1-day change / threshold).

Honest protocol (no peeking at test, no tuning on the rows a choice is judged on):
  1. tune   thresholds / the stacker on forward-chained out-of-fold predictions for 2017, 2018, 2019 (each year
            predicted by a model trained only on earlier years);
  2. select the candidate with the best F2 on validation 2020-2021 (base refit on 2015-2019);
  3. final  refit on 2015-2021, re-tune the chosen rule's parameters on forward-chained OOF 2017-2021, and score
            every candidate once on test (2022 onwards, same rows).

Usage: python hybrid.py --data ../models/flood/retrain_2026/districts.csv --shipped ../models/flood \
           --out ../models/flood/hybrid_results.json [--save ../models/flood]
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, fbeta_score, precision_score, recall_score, roc_auc_score
from xgboost import XGBClassifier

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from features import FEATURE_NAMES, engineer_features_for_district  # noqa: E402

HORIZONS = ("24h", "48h", "72h")
EXTRA = ["q_ratio", "q_ratio_lag_1d", "days_above_4d", "flood_today", "q_diff_ratio"]
PLUS = FEATURE_NAMES + EXTRA
GRID = np.round(np.arange(0.02, 0.99, 0.02), 2)
PARAMS = dict(n_estimators=120, max_depth=4, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8)   # shipped recipe


def add_extra(df: pd.DataFrame, thr: float) -> pd.DataFrame:
    """Persistence-type features. Must match services/api/app/climate/flood.py (features_for)."""
    q = df["river_discharge"]
    df["q_ratio"] = q / thr
    df["q_ratio_lag_1d"] = df["river_discharge_lag_1d"] / thr
    df["days_above_4d"] = sum((df[c] > thr).astype(int) for c in
                              ("river_discharge", "river_discharge_lag_1d", "river_discharge_lag_2d", "river_discharge_lag_3d"))
    df["q_diff_ratio"] = df["river_discharge_diff_1d"] / thr
    return df


def f2(y, yhat):
    return fbeta_score(y, yhat, beta=2, zero_division=0)


def scores(y, yhat):
    return {"f2": round(f2(y, yhat), 4), "precision": round(precision_score(y, yhat, zero_division=0), 4),
            "recall": round(recall_score(y, yhat, zero_division=0), 4), "false_alarms": int(((yhat == 1) & (y == 0)).sum()),
            "missed": int(((yhat == 0) & (y == 1)).sum()), "positives": int(y.sum()), "n": int(len(y))}


def fit_xgb(d, cols, t):
    y = d[t]
    m = XGBClassifier(**PARAMS, scale_pos_weight=(len(y) - y.sum()) / max(1, y.sum()), random_state=42,
                      eval_metric="logloss", n_jobs=8)
    m.fit(d[cols], y)
    return m


def oof(d, cols, t, years):
    """Forward-chained out-of-fold probabilities: each year predicted by a model trained on all earlier years."""
    parts = []
    for y in years:
        tr, te = d[d["year"] < y], d[d["year"] == y]
        parts.append(pd.DataFrame({"p": fit_xgb(tr, cols, t).predict_proba(te[cols])[:, 1], "y": te[t].to_numpy(),
                                   "ft": te["flood_today"].to_numpy()}, index=te.index))
    return pd.concat(parts)


def logit(p):
    p = np.clip(p, 1e-5, 1 - 1e-5)
    return np.log(p / (1 - p))


def stack_x(p, ft):
    lp = logit(p)
    return np.column_stack([ft, lp, ft * lp])


# Each rule: tune(oof_frame) -> params ; apply(params, p, ft) -> 0/1
def tune_thr(o):
    return {"t": float(max(GRID, key=lambda t: f2(o.y, (o.p >= t).astype(int))))}


def tune_or(o):
    return {"t": float(max(GRID, key=lambda t: f2(o.y, ((o.p >= t) | (o.ft == 1)).astype(int))))}


def tune_two(o):
    best = max(((t0, t1) for t0 in GRID for t1 in np.r_[0.0, GRID]),
               key=lambda tt: f2(o.y, np.where(o.ft == 1, o.p >= tt[1], o.p >= tt[0]).astype(int)))
    return {"t0": float(best[0]), "t1": float(best[1])}


def tune_stack(o):
    lr = LogisticRegression(C=1.0, max_iter=1000).fit(stack_x(o.p.to_numpy(), o.ft.to_numpy()), o.y)
    s = lr.predict_proba(stack_x(o.p.to_numpy(), o.ft.to_numpy()))[:, 1]
    t = float(max(GRID, key=lambda t: f2(o.y, (s >= t).astype(int))))
    return {"coef": [float(c) for c in lr.coef_[0]], "intercept": float(lr.intercept_[0]), "t": t}


def stack_prob(prm, p, ft):
    z = stack_x(p, ft) @ np.array(prm["coef"]) + prm["intercept"]
    return 1 / (1 + np.exp(-z))


def apply_rule(kind, prm, p, ft):
    if kind == "thr":
        return (p >= prm["t"]).astype(int)
    if kind == "or":
        return ((p >= prm["t"]) | (ft == 1)).astype(int)
    if kind == "two":
        return np.where(ft == 1, p >= prm["t1"], p >= prm["t0"]).astype(int)
    if kind == "stack":
        return (stack_prob(prm, p, ft) >= prm["t"]).astype(int)
    raise ValueError(kind)


TUNERS = {"thr": tune_thr, "or": tune_or, "two": tune_two, "stack": tune_stack}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--shipped", default="../models/flood")
    ap.add_argument("--out", required=True)
    ap.add_argument("--save", default=None, help="write the winning models + decision rules here")
    a = ap.parse_args()
    thresholds = json.loads((Path(a.shipped) / "thresholds.json").read_text())
    raw = pd.read_csv(a.data)
    df = pd.concat([add_extra(engineer_features_for_district(g, thresholds[s]), thresholds[s])
                    for s, g in raw.groupby("district_slug")], ignore_index=True)
    df["year"] = df["date"].str[:4].astype(int)
    print("rows", len(df), df["date"].min(), df["date"].max(), flush=True)
    bases = {"base": FEATURE_NAMES, "plus": PLUS}
    report = {"protocol": __doc__.split("Honest protocol")[1].split("Usage")[0].strip(), "data_end": df["date"].max(),
              "horizons": {}}
    shipped_rules, csv_rows = {}, []
    for h in HORIZONS:
        t = f"target_{h}"
        d = df[df[f"valid_target_{h}"]]
        fit, val = d[d["year"] <= 2019], d[d["year"].between(2020, 2021)]
        train, test = d[d["year"] <= 2021], d[d["year"] >= 2022]
        yv, yt = val[t].to_numpy(), test[t].to_numpy()
        ftv, ftt = val["flood_today"].to_numpy(), test["flood_today"].to_numpy()
        res = {"persistence": {"val": scores(yv, ftv), "test": scores(yt, ftt)}}
        old = joblib.load(Path(a.shipped) / f"flood_{h}.joblib")
        # shipped artefact on test (its training included 2020-2021, so its validation score would be in-sample)
        res["shipped_artifact@0.5"] = {"val": None, "test": scores(yt, (old.predict_proba(test[FEATURE_NAMES])[:, 1] >= .5).astype(int))}
        final_models, test_p = {}, {}
        for bname, cols in bases.items():
            o_tune = oof(d, cols, t, (2017, 2018, 2019))
            pv = fit_xgb(fit, cols, t).predict_proba(val[cols])[:, 1]
            o_final = oof(d, cols, t, (2017, 2018, 2019, 2020, 2021))
            mt = fit_xgb(train, cols, t)
            final_models[bname] = mt
            pt = mt.predict_proba(test[cols])[:, 1]
            test_p[bname] = pt
            res[f"{bname}@0.5"] = {"val": scores(yv, (pv >= .5).astype(int)), "test": scores(yt, (pt >= .5).astype(int)),
                                   "params": {"t": 0.5}, "rule": "thr", "base": bname}
            for kind, tuner in TUNERS.items():
                prm_v, prm_t = tuner(o_tune), tuner(o_final)
                res[f"{bname}:{kind}"] = {"val": scores(yv, apply_rule(kind, prm_v, pv, ftv)),
                                          "test": scores(yt, apply_rule(kind, prm_t, pt, ftt)),
                                          "params_for_val": prm_v, "params": prm_t, "rule": kind, "base": bname}
        ranked = sorted((k for k in res if res[k]["val"] is not None), key=lambda k: -res[k]["val"]["f2"])
        win = ranked[0]
        report["horizons"][h] = {"selected_on_validation": win, "validation_ranking": [(k, res[k]["val"]["f2"]) for k in ranked],
                                 "candidates": res}
        print(h, "winner", win, "val", res[win]["val"]["f2"], "test", res[win]["test"]["f2"], flush=True)
        for k in ranked:
            print(f"   {k:22s} val {res[k]['val']['f2']:.4f}  test {res[k]['test']['f2']:.4f}", flush=True)
        def row(label, y, yhat, score):
            tp, fp = int(((yhat == 1) & (y == 1)).sum()), int(((yhat == 1) & (y == 0)).sum())
            fn, tn = int(((yhat == 0) & (y == 1)).sum()), int(((yhat == 0) & (y == 0)).sum())
            return {"Horizon": h, "Model": label, "Precision": round(precision_score(y, yhat, zero_division=0), 4),
                    "Recall": round(recall_score(y, yhat, zero_division=0), 4), "F1-Score": round(f1_score(y, yhat), 4),
                    "F2-Score": round(f2(y, yhat), 4), "ROC-AUC": round(roc_auc_score(y, score), 4),
                    "False Alarms (FP)": fp, "Missed Events (FN)": fn, "True Positives (TP)": tp, "True Negatives (TN)": tn}
        w = res[win]
        if win != "persistence":
            pw = test_p[w["base"]]
            sw = stack_prob(w["params"], pw, ftt) if w["rule"] == "stack" else pw
            csv_rows.append(row("XGBoost + persistence stack (selected)" if w["rule"] == "stack" else f"Selected: {win}",
                                yt, apply_rule(w["rule"], w["params"], pw, ftt), sw))
        po = old.predict_proba(test[FEATURE_NAMES])[:, 1]
        csv_rows.append(row("Previous XGBoost (shipped before)", yt, (po >= .5).astype(int), po))
        csv_rows.append(row("Naive Baseline (Persistence)", yt, ftt, ftt.astype(float)))
        if a.save and win != "persistence":
            shipped_rules[h] = {"base": res[win]["base"], "rule": res[win]["rule"], "params": res[win]["params"],
                                "validation_f2": res[win]["val"]["f2"], "test": res[win]["test"]}
            joblib.dump(final_models[res[win]["base"]], Path(a.save) / f"flood_{h}_{res[win]['base']}.joblib")
        elif a.save:
            shipped_rules[h] = {"base": None, "rule": "persistence", "params": {}, "validation_f2": res[win]["val"]["f2"],
                                "test": res[win]["test"]}
    report["trained_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    Path(a.out).write_text(json.dumps(report, indent=1))
    if a.save:
        pd.DataFrame(csv_rows).to_csv(Path(a.save) / "metrics.csv", index=False)
        (Path(a.save) / "decision_rules.json").write_text(json.dumps(
            {"extra_features": EXTRA, "plus_features": PLUS, "selected_on": "validation F2 2020-2021",
             "trained_through": "2021-12-31", "test_period": f"2022-01-01 to {df['date'].max()}", "horizons": shipped_rules},
            indent=1))


if __name__ == "__main__":
    main()
