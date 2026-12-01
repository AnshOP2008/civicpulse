"""Hyperparameter search for the AQI forecasters. Same data, features and split as train.py; every choice is made on the
validation period; the test period is scored once per selected configuration.

Usage: python tune.py --data data/aqi --out models/aqi_tuned --device cuda
"""
import argparse
import json
import time
from datetime import datetime, UTC
from pathlib import Path

import numpy as np

import train as T
from features import HORIZONS, feature_columns

LGBM_GRID = [dict(num_leaves=31, min_data_in_leaf=100, learning_rate=0.03), dict(num_leaves=63, min_data_in_leaf=200, learning_rate=0.03),
             dict(num_leaves=127, min_data_in_leaf=300, learning_rate=0.02), dict(num_leaves=255, min_data_in_leaf=500, learning_rate=0.02),
             dict(num_leaves=63, min_data_in_leaf=50, learning_rate=0.05), dict(num_leaves=127, min_data_in_leaf=100, learning_rate=0.03)]
GRU_GRID = [dict(hidden=128, lr=2e-3, dropout=0.1), dict(hidden=64, lr=1e-3, dropout=0.2), dict(hidden=256, lr=1e-3, dropout=0.3),
            dict(hidden=128, lr=5e-4, dropout=0.3)]


def lgbm(tr, va, cols, h, p):
    import lightgbm as lgb
    t = f"target_{h}"
    params = dict(objective="l1", feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0, verbose=-1,
                  num_threads=32, seed=0, **p)
    dtr = lgb.Dataset(tr[cols], tr[t], categorical_feature=["city"])
    dva = lgb.Dataset(va[cols], va[t], categorical_feature=["city"], reference=dtr)
    return lgb.train(params, dtr, num_boost_round=6000, valid_sets=[dva],
                     callbacks=[lgb.early_stopping(300, verbose=False), lgb.log_evaluation(0)])


def gru(frame, masks, device, n_cities, p, seed=0):
    import torch
    from torch import nn
    from gru import SEQ_COLS
    torch.manual_seed(seed)
    cols = [c for c in SEQ_COLS if c in frame]
    trv = frame.loc[masks["train"], cols].to_numpy(float)
    mean, std = np.nanmean(trv, 0), np.nanstd(trv, 0) + 1e-6
    Xtr, Ytr, Ctr = T.make_windows(frame, cols, mean, std, masks["train"], stride=3)
    Xva, Yva, Cva = T.make_windows(frame, cols, mean, std, masks["val"])
    ys = float(np.nanstd(Ytr))

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.emb = nn.Embedding(n_cities, 8)
            self.gru = nn.GRU(len(cols) + 8, p["hidden"], num_layers=2, batch_first=True, dropout=p["dropout"])
            self.head = nn.Sequential(nn.Linear(p["hidden"], 64), nn.GELU(), nn.Linear(64, len(HORIZONS)))

        def forward(self, x, c):
            e = self.emb(c)[:, None, :].expand(-1, x.shape[1], -1)
            o, _ = self.gru(torch.cat([x, e], -1))
            return self.head(o[:, -1])

    net = Net().to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=p["lr"], weight_decay=1e-4)
    to = lambda a: torch.as_tensor(a, device=device)
    Xv, Yv, Cv = to(Xva), to(Yva), to(Cva)
    best, state, bad = 1e9, None, 0
    for ep in range(40):
        net.train()
        perm = np.random.default_rng(seed + ep).permutation(len(Xtr))
        for i in range(0, len(perm), 1024):
            b = perm[i:i + 1024]
            loss = (net(to(Xtr[b]), to(Ctr[b])) * ys - to(Ytr[b])).abs().mean()
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
        net.eval()
        with torch.no_grad():
            pv = torch.cat([net(Xv[i:i + 4096], Cv[i:i + 4096]) for i in range(0, len(Xv), 4096)]) * ys
        val = [(pv[:, j] - Yv[:, j]).abs().mean().item() for j in range(len(HORIZONS))]
        if np.mean(val) < best - 1e-3:
            best, bad, state = float(np.mean(val)), 0, {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}
        else:
            bad += 1
            if bad >= 6:
                break
    net.load_state_dict(state)
    return net, cols, mean, std, ys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/aqi")
    ap.add_argument("--out", default="models/aqi_tuned")
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    t0 = time.time()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cities, frame = T.load(Path(a.data))
    cols = feature_columns(frame)
    has = frame["aqi_lag0"].notna()
    masks = {"train": has & (frame["time"] < T.VAL_START), "val": has & (frame["time"] >= T.VAL_START) & (frame["time"] < T.TEST_START),
             "test": has & (frame["time"] >= T.TEST_START)}
    res = {"lightgbm": {}, "gru": {}}
    for h in HORIZONS:
        t = f"target_{h}"
        sel = {k: frame[m & frame[t].notna()] for k, m in masks.items()}
        trials = []
        for p in LGBM_GRID:
            m = lgbm(sel["train"], sel["val"], cols, h, p)
            trials.append((T.scores(sel["val"][t], m.predict(sel["val"][cols], num_iteration=m.best_iteration))["mae"], p, m))
            print(h, "lgbm", p, round(trials[-1][0], 3), flush=True)
        v, p, m = min(trials, key=lambda x: x[0])
        res["lightgbm"][f"{h}h"] = {"params": p, "val": T.scores(sel["val"][t], m.predict(sel["val"][cols], num_iteration=m.best_iteration)),
                                    "test": T.scores(sel["test"][t], m.predict(sel["test"][cols], num_iteration=m.best_iteration)),
                                    "trials": [{"params": q, "val_mae": round(x, 3)} for x, q, _ in trials]}
        m.save_model(str(out / f"lgbm_{h}h.txt"), num_iteration=m.best_iteration)
    import torch
    dev = a.device if torch.cuda.is_available() else "cpu"
    gtrials = []
    for p in GRU_GRID:
        net, gcols, mean, std, ys = gru(frame, masks, dev, len(cities), p)
        Y, P = T.gru_predict(net, frame, gcols, mean, std, ys, masks["val"], dev)
        v = {f"{h}h": T.scores(Y[:, i], P[:, i]) for i, h in enumerate(HORIZONS)}
        gtrials.append((np.mean([x["mae"] for x in v.values()]), p, net, gcols, mean, std, ys, v))
        print("gru", p, {k: round(x["mae"], 3) for k, x in v.items()}, flush=True)
    _, p, net, gcols, mean, std, ys, v = min(gtrials, key=lambda x: x[0])
    Y, P = T.gru_predict(net, frame, gcols, mean, std, ys, masks["test"], dev)
    res["gru"] = {"params": p, "val": v, "test": {f"{h}h": T.scores(Y[:, i], P[:, i]) for i, h in enumerate(HORIZONS)},
                  "trials": [{"params": q, "val_mae_mean": round(float(x), 3)} for x, q, *_ in gtrials]}
    torch.save(net.state_dict(), out / "gru.pt")
    np.savez(out / "gru_scaler.npz", mean=mean, std=std, y_scale=ys, cols=np.array(gcols))
    chosen = {}
    for h in HORIZONS:
        k = f"{h}h"
        chosen[k] = "gru" if res["gru"]["val"][k]["mae"] < res["lightgbm"][k]["val"]["mae"] else "lightgbm"
    meta = {"trained_at": datetime.now(UTC).isoformat(timespec="seconds"), "cities": cities, "chosen": chosen,
            "gru_params": p, "selection": "validation MAE only", "results": res, "runtime_s": round(time.time() - t0, 1)}
    (out / "features.json").write_text(json.dumps(cols, indent=1))
    (out / "tune_results.json").write_text(json.dumps(meta, indent=1))
    print("CHOSEN", chosen, {k: (res["lightgbm"][k]["test"]["mae"], res["gru"]["test"][k]["mae"]) for k in chosen})


if __name__ == "__main__":
    main()
