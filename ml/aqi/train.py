"""Train and evaluate 24/48/72-hour US AQI forecasters for Telangana cities.

Time-based split (no shuffling): train < VAL_START <= validation < TEST_START <= test. Model selection uses the
validation period only; the test period is scored once at the end. Baselines: persistence (AQI now) and
climatology (train mean for city x month x hour). Candidates: LightGBM per horizon; a GRU sequence model (GPU).

Usage: python train.py --data data/aqi --out models/aqi [--device cuda]
Outputs: lgbm_{h}h.txt, gru.pt (+ gru_scaler.npz), features.json, metrics.json (all numbers come from this run).
"""
import argparse
import json
import time
from datetime import datetime, UTC
from pathlib import Path

import numpy as np
import pandas as pd

from features import HORIZONS, build, feature_columns
from gru import SEQ, SEQ_COLS, make_net

VAL_START, TEST_START = "2025-01-01", "2025-07-01"
BANDS = [50, 100, 150, 200, 300]


def band(x):
    return np.digitize(x, BANDS, right=True)


def scores(y, p):
    y, p = np.asarray(y, float), np.asarray(p, float)
    err = p - y
    ss = ((y - y.mean()) ** 2).sum()
    return {"mae": float(np.abs(err).mean()), "rmse": float(np.sqrt((err ** 2).mean())),
            "r2": float(1 - (err ** 2).sum() / ss) if ss else None, "band_accuracy": float((band(y) == band(p)).mean()),
            "n": int(len(y))}


def load(data_dir: Path):
    cities = sorted(p.stem for p in data_dir.glob("*.csv"))
    frames = []
    for i, c in enumerate(cities):
        df = pd.read_csv(data_dir / f"{c}.csv", parse_dates=["time"])
        frames.append(build(df, i))
    return cities, pd.concat(frames, ignore_index=True)


# ---------------------------------------------------------------- LightGBM
def train_lgbm(tr, va, cols, h, seed=0):
    import lightgbm as lgb
    t = f"target_{h}"
    params = dict(objective="l1", learning_rate=0.03, num_leaves=63, min_data_in_leaf=200, feature_fraction=0.8,
                  bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0, verbose=-1, num_threads=32, seed=seed)
    dtr = lgb.Dataset(tr[cols], tr[t], categorical_feature=["city"])
    dva = lgb.Dataset(va[cols], va[t], categorical_feature=["city"], reference=dtr)
    m = lgb.train(params, dtr, num_boost_round=4000, valid_sets=[dva],
                  callbacks=[lgb.early_stopping(200, verbose=False), lgb.log_evaluation(0)])
    return m


# ---------------------------------------------------------------- GRU (sequence of the last 168 hours)
def make_windows(frame, cols, mean, std, split_mask, stride=1):
    """Windows ending at rows inside split_mask whose 168-hour history and targets are complete (every `stride` h)."""
    xs, ys, cs = [], [], []
    for city, g in frame.groupby("city"):
        g = g.sort_values("time")
        X = ((g[cols].to_numpy(float) - mean) / std).astype(np.float32)
        Y = g[[f"target_{h}" for h in HORIZONS]].to_numpy(np.float32)
        ok_rows = ~np.isnan(X).any(1)
        good = np.convolve(ok_rows.astype(int), np.ones(SEQ, int), "full")[:len(ok_rows)] == SEQ
        m = split_mask.loc[g.index].to_numpy() & good & ~np.isnan(Y).any(1)
        for i in np.nonzero(m)[0][::stride]:
            xs.append(X[i - SEQ + 1:i + 1])
            ys.append(Y[i])
            cs.append(city)
    return np.stack(xs), np.stack(ys), np.array(cs, np.int64)


def train_gru(frame, masks, device, n_cities, seed=0):
    import torch
    from torch import nn
    torch.manual_seed(seed)
    cols = [c for c in SEQ_COLS if c in frame]
    tr_vals = frame.loc[masks["train"], cols].to_numpy(float)
    mean, std = np.nanmean(tr_vals, 0), np.nanstd(tr_vals, 0) + 1e-6
    Xtr, Ytr, Ctr = make_windows(frame, cols, mean, std, masks["train"], stride=3)
    Xva, Yva, Cva = make_windows(frame, cols, mean, std, masks["val"])
    y_scale = float(np.nanstd(Ytr))

    net = make_net(len(cols), n_cities, len(HORIZONS)).to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=2e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=30)
    to = lambda a: torch.as_tensor(a, device=device)
    Xv, Yv, Cv = to(Xva), to(Yva), to(Cva)
    best, best_state, bad = 1e9, None, 0
    for epoch in range(30):
        net.train()
        perm = np.random.default_rng(seed + epoch).permutation(len(Xtr))
        for i in range(0, len(perm), 1024):
            b = perm[i:i + 1024]
            loss = (net(to(Xtr[b]), to(Ctr[b])) * y_scale - to(Ytr[b])).abs().mean()
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
        sched.step()
        net.eval()
        with torch.no_grad():
            pv = torch.cat([net(Xv[i:i + 4096], Cv[i:i + 4096]) for i in range(0, len(Xv), 4096)]) * y_scale
            val = (pv - Yv).abs().mean().item()
        print(f"gru epoch {epoch} val_mae {val:.3f}", flush=True)
        if val < best - 1e-3:
            best, bad = val, 0
            best_state = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}
        else:
            bad += 1
            if bad >= 5:
                break
    net.load_state_dict(best_state)
    return net, cols, mean, std, y_scale


def gru_predict(net, frame, cols, mean, std, y_scale, mask, device):
    import torch
    X, Y, C = make_windows(frame, cols, mean, std, mask)
    net.eval()
    with torch.no_grad():
        P = torch.cat([net(torch.as_tensor(X[i:i + 4096], device=device), torch.as_tensor(C[i:i + 4096], device=device))
                       for i in range(0, len(X), 4096)]).cpu().numpy() * y_scale
    return Y, P


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/aqi")
    ap.add_argument("--out", default="models/aqi")
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    t0 = time.time()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cities, frame = load(Path(a.data))
    cols = feature_columns(frame)
    has = frame["aqi_lag0"].notna()
    masks = {"train": has & (frame["time"] < VAL_START), "val": has & (frame["time"] >= VAL_START) & (frame["time"] < TEST_START),
             "test": has & (frame["time"] >= TEST_START)}
    clim = frame[masks["train"]].groupby(["city", "month", "hour"])["aqi_lag0"].mean().rename("clim")
    frame = frame.join(clim, on=["city", "month", "hour"])
    print({k: int(v.sum()) for k, v in masks.items()}, "rows;", len(cols), "features;", cities, flush=True)

    results = {"baselines": {}, "lightgbm": {}, "gru": {}}
    lgbm = {}
    for h in HORIZONS:
        t = f"target_{h}"
        sel = {k: frame[m & frame[t].notna()] for k, m in masks.items()}
        for k in ("val", "test"):
            d = sel[k]
            results["baselines"].setdefault("persistence", {}).setdefault(k, {})[f"{h}h"] = scores(d[t], d["aqi_lag0"])
            dc = d[d["clim"].notna()]
            results["baselines"].setdefault("climatology", {}).setdefault(k, {})[f"{h}h"] = scores(dc[t], dc["clim"])
        m = train_lgbm(sel["train"], sel["val"], cols, h)
        lgbm[h] = m
        for k in ("val", "test"):
            results["lightgbm"].setdefault(k, {})[f"{h}h"] = scores(sel[k][t], m.predict(sel[k][cols], num_iteration=m.best_iteration))
        m.save_model(str(out / f"lgbm_{h}h.txt"), num_iteration=m.best_iteration)
        imp = sorted(zip(cols, m.feature_importance("gain"), strict=False), key=lambda x: -x[1])[:10]
        results["lightgbm"].setdefault("top_features", {})[f"{h}h"] = [c for c, _ in imp]
        print(h, "lgbm val", results["lightgbm"]["val"][f"{h}h"], "persistence val", results["baselines"]["persistence"]["val"][f"{h}h"], flush=True)

    try:
        import torch
        dev = a.device if (a.device != "cuda" or torch.cuda.is_available()) else "cpu"
        net, scols, mean, std, ys = train_gru(frame, masks, dev, len(cities))
        for k in ("val", "test"):
            Y, P = gru_predict(net, frame, scols, mean, std, ys, masks[k], dev)
            results["gru"][k] = {f"{h}h": scores(Y[:, i], P[:, i]) for i, h in enumerate(HORIZONS)}
        torch.save(net.state_dict(), out / "gru.pt")
        np.savez(out / "gru_scaler.npz", mean=mean, std=std, y_scale=ys, cols=np.array(scols))
        results["gru"]["device"] = dev
    except Exception as e:     # recorded, never hidden
        results["gru"] = {"error": f"{type(e).__name__}: {e}"}

    # choose per horizon on VALIDATION mean absolute error only
    chosen = {}
    for h in HORIZONS:
        k = f"{h}h"
        cands = {"lightgbm": results["lightgbm"]["val"][k]["mae"]}
        if "val" in results["gru"]:
            cands["gru"] = results["gru"]["val"][k]["mae"]
        chosen[k] = min(cands, key=cands.get)
    meta = {"trained_at": datetime.now(UTC).isoformat(timespec="seconds"), "cities": cities,
            "split": {"train": f"< {VAL_START}", "validation": f"{VAL_START} to {TEST_START}", "test": f">= {TEST_START}"},
            "target": "US AQI (CAMS model estimate via Open-Meteo) at t+24/48/72 h", "horizons": list(HORIZONS),
            "selection": "per horizon, lowest validation MAE", "chosen": chosen, "results": results,
            "rows": {k: int(v.sum()) for k, v in masks.items()}, "runtime_s": round(time.time() - t0, 1),
            "deployed": chosen}
    (out / "features.json").write_text(json.dumps(cols, indent=1))
    (out / "metrics.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps({"chosen": chosen, "test": {m: results[m].get("test") for m in ("lightgbm", "gru")},
                      "persistence_test": results["baselines"]["persistence"]["test"]}, indent=1))


if __name__ == "__main__":
    main()
