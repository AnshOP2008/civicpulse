"""Routing round 3: more realistic training data, memory-safe fine-tuning, calibration and ensembles (GPU).

Training data
  data/seed/complaints.jsonl en/hi template rows (+ their English glosses) and data/lexicon.json terms, as in round 2
  data/routing_paraphrases.jsonl: hand-written English / Hindi / Hinglish complaints (not derived from the test set)
Validation (all selection, early stopping, calibration and ensemble weights)
  template val: held-out template phrase groups (same split as round 2)
  real val:     held-out meaning groups of routing_paraphrases.jsonl (a group = one complaint and its translations)
Final test (never used for anything but the final report): data/eval/human_test.jsonl en/hi/code_mixed rows +
  data/eval/handwritten_enhi.jsonl = 131 complaints.

Fine-tuning uses batch 16 x 2 gradient-accumulation steps, bf16 autocast, so base-size encoders fit a 20 GB MIG slice.
Usage: python train_routing_v2.py --data ../data --out out [--only ft:google/muril-base-cased,...]
Writes out/results.json, out/probs/<candidate>.npz (val/test probabilities) and out/models/<candidate>/.
"""
import argparse
import itertools
import json
import random
import time
from collections import defaultdict
from datetime import datetime, UTC
from pathlib import Path

import numpy as np

LABELS = ["roads", "sanitation", "water", "streetlights", "power", "drainage", "traffic", "health", "education",
          "town_planning", "other"]
LID = {lab: i for i, lab in enumerate(LABELS)}
FROZEN = ["intfloat/multilingual-e5-small", "intfloat/multilingual-e5-large"]
FINETUNE = [("google/muril-base-cased", 3e-5), ("xlm-roberta-base", 2e-5), ("intfloat/multilingual-e5-base", 3e-5),
            ("intfloat/multilingual-e5-large", 1.5e-5)]
ENSEMBLE_MARGIN = 0.01      # an ensemble must beat the best single model's val macro-F1 by this much to be chosen


def jl(p):
    return [json.loads(line) for line in Path(p).read_text(encoding="utf-8").splitlines() if line.strip()]


def norm(s):
    return " ".join(s.lower().split())


def group_split(rows, key, strata, frac=0.25, seed=13):
    rng = random.Random(seed)
    by = defaultdict(set)
    for r in rows:
        by[strata(r)].add(r[key])
    held = set()
    for _, g in sorted(by.items()):
        g = sorted(g)
        rng.shuffle(g)
        held.update(g[:max(1, round(len(g) * frac))] if len(g) >= 2 else [])
    return [r for r in rows if r[key] not in held], [r for r in rows if r[key] in held]


def score(y, p, buckets):
    from sklearn.metrics import accuracy_score, f1_score
    per = defaultdict(lambda: [0, 0])
    for t, q, b in zip(y, p, buckets, strict=False):
        per[b][0] += int(t == q)
        per[b][1] += 1
    return {"accuracy": round(accuracy_score(y, p), 4), "macro_f1": round(f1_score(y, p, average="macro", zero_division=0), 4),
            "n": len(y), "per_language": {k: {"accuracy": round(c / n, 4), "n": n} for k, (c, n) in sorted(per.items())}}


def prefix(name):
    return "query: " if "e5" in name else ""


def fit_temperature(logp, y):
    """Temperature on log-probabilities minimising validation NLL (grid + refine; robust and dependency-free)."""
    y = np.asarray(y)

    def nll(t):
        z = logp / t
        z = z - z.max(1, keepdims=True)
        lse = np.log(np.exp(z).sum(1))
        return float(np.mean(lse - z[np.arange(len(y)), y]))
    grid = np.exp(np.linspace(np.log(0.01), np.log(10), 400))
    t = grid[int(np.argmin([nll(g) for g in grid]))]
    for g in np.linspace(t * 0.9, t * 1.1, 200):
        if nll(g) < nll(t):
            t = g
    return float(t)


def softmax(z):
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def frozen(name, Xtr, ytr, sets, device):
    from sentence_transformers import SentenceTransformer
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.linear_model import LogisticRegression
    enc = SentenceTransformer(name, device=device)
    emb = lambda X: enc.encode([prefix(name) + x for x in X], batch_size=64, normalize_embeddings=True, show_progress_bar=False)
    clf = CalibratedClassifierCV(LogisticRegression(C=64.0, class_weight="balanced", max_iter=5000), cv=3)
    clf.fit(emb(Xtr), ytr)
    order = [list(clf.classes_).index(lab) for lab in LABELS]
    probs = {k: clf.predict_proba(emb(X))[:, order] for k, (X, _, _) in sets.items()}
    enc = None        # free the encoder (the closure above reads it only before this)
    return probs, clf, None


def finetune(name, lr, Xtr, ytr, sets, device, save_dir, epochs=8, seed=0, bs=16, accum=2):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup
    torch.manual_seed(seed)
    tok = AutoTokenizer.from_pretrained(name)
    model = AutoModelForSequenceClassification.from_pretrained(name, num_labels=len(LABELS)).to(device)
    model.config.id2label = dict(enumerate(LABELS))
    model.config.label2id = LID
    ytr_i = np.array([LID[y] for y in ytr])
    counts = np.bincount(ytr_i, minlength=len(LABELS))
    weights = torch.tensor(len(ytr_i) / (len(LABELS) * np.maximum(counts, 1)), dtype=torch.float, device=device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    steps = epochs * ((len(Xtr) + bs * accum - 1) // (bs * accum))
    sched = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
    lossf = torch.nn.CrossEntropyLoss(weight=weights, label_smoothing=0.05)

    def logits(X):
        model.eval()
        out = []
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
            for i in range(0, len(X), 64):
                b = tok([prefix(name) + x for x in X[i:i + 64]], padding=True, truncation=True, max_length=96, return_tensors="pt").to(device)
                out.append(model(**b).logits.float().cpu().numpy())
        return np.concatenate(out)

    from sklearn.metrics import f1_score
    Xv, yv, _ = sets["val"]
    best, best_epoch, curve = -1.0, 0, []
    for ep in range(epochs):
        model.train()
        perm = np.random.default_rng(seed + ep).permutation(len(Xtr))
        opt.zero_grad()
        for k, i in enumerate(range(0, len(perm), bs)):
            idx = perm[i:i + bs]
            b = tok([prefix(name) + Xtr[j] for j in idx], padding=True, truncation=True, max_length=96, return_tensors="pt").to(device)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                lg = model(**b).logits
            loss = lossf(lg.float(), torch.tensor(ytr_i[idx], device=device)) / accum
            loss.backward()
            if (k + 1) % accum == 0 or i + bs >= len(perm):
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step()
                sched.step()
                opt.zero_grad()
        pv = [LABELS[i] for i in logits(Xv).argmax(1)]
        f1 = float(f1_score(yv, pv, average="macro", zero_division=0))
        curve.append(round(f1, 4))
        print(f"  {name} epoch {ep} val_macro_f1 {f1:.4f}", flush=True)
        if f1 > best:
            best, best_epoch = f1, ep
            model.save_pretrained(save_dir)
            tok.save_pretrained(save_dir)
    model = opt = None     # free GPU memory before reloading the best checkpoint
    torch.cuda.empty_cache()
    model = AutoModelForSequenceClassification.from_pretrained(save_dir).to(device)
    lg = {k: logits(X) for k, (X, _, _) in sets.items()}
    model = None
    torch.cuda.empty_cache()
    return lg, best_epoch, curve


def conf_buckets(p, y):
    conf, pred = p.max(1), p.argmax(1)
    out = {}
    for name, lo, hi in (("high>=0.75", 0.75, 1.01), ("mid0.5-0.75", 0.5, 0.75), ("low<0.5", 0.0, 0.5)):
        m = (conf >= lo) & (conf < hi)
        out[name] = {"n": int(m.sum()), "accuracy": round(float((pred[m] == y[m]).mean()), 4) if m.any() else None}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="../../data")
    ap.add_argument("--out", default="out")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--only", default="")
    ap.add_argument("--no-paraphrases", action="store_true", help="ablation: round-2 training data only")
    a = ap.parse_args()
    D, out = Path(a.data), Path(a.out)
    for sub in ("probs", "models"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    rows = [r for r in jl(D / "seed/complaints.jsonl") if r["language"] in ("en", "hi")]
    tr, va = group_split(rows, "phrase_id", lambda r: (r["category"], r["lang_bucket"]))
    para = jl(D / "routing_paraphrases.jsonl")
    ptr, pva = group_split(para, "group_id", lambda r: r["category"], seed=7)
    human = [r for r in jl(D / "eval/human_test.jsonl") if r["lang_bucket"] in ("en", "hi", "code_mixed")]
    hand = jl(D / "eval/handwritten_enhi.jsonl")
    final = human + hand
    held = {norm(r["text"]) for r in final}

    Xtr = [r["text_original"] for r in tr] + [r["text_en"] for r in tr]
    ytr = [r["category"] for r in tr] * 2
    if not a.no_paraphrases:
        Xtr += [r["text"] for r in ptr]
        ytr += [r["category"] for r in ptr]
    for cat, terms in json.loads((D / "lexicon.json").read_text(encoding="utf-8")).items():
        if cat in LABELS:
            for t in terms:
                if not any(norm(t) in h for h in held):
                    Xtr.append(t)
                    ytr.append(cat)
    assert not ({norm(x) for x in Xtr} & held), "test text leaked into training"

    vrows = [(r["text_original"], r["category"], r["lang_bucket"], "template") for r in va] + \
            [(r["text"], r["category"], r["lang_bucket"], "real") for r in pva]
    sets = {"val": ([v[0] for v in vrows], [v[1] for v in vrows], [v[2] for v in vrows]),
            "test": ([r["text"] for r in final], [r["category"] for r in final], [r["lang_bucket"] for r in final])}
    vsrc = np.array([v[3] for v in vrows])
    y = {k: np.array([LID[c] for c in sets[k][1]]) for k in sets}
    print(f"train {len(Xtr)} (paraphrase train {0 if a.no_paraphrases else len(ptr)})  val {len(vrows)} "
          f"(template {len(va)} + real {len(pva)})  final test {len(final)}", flush=True)

    def report(p):
        r = {}
        for k in sets:
            pred = [LABELS[i] for i in p[k].argmax(1)]
            r[k] = score(sets[k][1], pred, sets[k][2])
            r[k]["confidence"] = conf_buckets(p[k], y[k])
        for src in ("template", "real"):
            m = vsrc == src
            r[f"val_{src}"] = score(list(np.array(sets["val"][1])[m]), [LABELS[i] for i in p["val"][m].argmax(1)],
                                    list(np.array(sets["val"][2])[m]))
        return r

    only = set(filter(None, a.only.split(",")))
    results, probs = {}, {}
    cands = [(f"frozen:{n}", n, None) for n in FROZEN] + [(f"ft:{n}", n, lr) for n, lr in FINETUNE]
    for key, name, lr in cands:
        if only and key not in only:
            continue
        t0 = time.time()
        safe = key.replace(":", "__").replace("/", "_")
        try:
            if lr is None:
                p, clf, _ = frozen(name, Xtr, ytr, sets, a.device)
                import joblib
                joblib.dump(clf, out / "models" / f"{safe}.joblib")
                logp = {k: np.log(np.clip(v, 1e-9, 1)) for k, v in p.items()}
                extra = {}
            else:
                lg, ep, curve = finetune(name, lr, Xtr, ytr, sets, a.device, out / "models" / safe)
                logp = {k: v - np.log(np.exp(v - v.max(1, keepdims=True)).sum(1, keepdims=True)) - v.max(1, keepdims=True)
                        for k, v in lg.items()}
                extra = {"best_epoch": ep, "val_curve": curve, "lr": lr, "batch": "16x2 accum, bf16"}
            T = fit_temperature(logp["val"], y["val"])
            cal = {k: softmax(v / T) for k, v in logp.items()}
            probs[key] = cal
            np.savez(out / "probs" / f"{safe}.npz", **cal)
            results[key] = report(cal) | {"temperature": round(T, 5), "seconds": round(time.time() - t0, 1)} | extra
        except Exception as e:
            import traceback
            traceback.print_exc()
            results[key] = {"error": f"{type(e).__name__}: {e}"[:400]}
        r = results[key]
        print(key, json.dumps({k: (r[k]["accuracy"], r[k]["macro_f1"]) for k in ("val", "test") if k in r}), flush=True)
        (out / "results_partial.json").write_text(json.dumps(results, indent=1))

    # ensembles: weighted average of calibrated probabilities, weights on a 0.1 grid, chosen on validation only
    from sklearn.metrics import f1_score
    vf1 = lambda p: f1_score(y["val"], p.argmax(1), average="macro")
    keys = sorted(probs)
    ens = {}
    for r_ in (2, 3):
        for combo in itertools.combinations(keys, r_):
            best = None
            for w in itertools.product(range(1, 10), repeat=r_ - 1):
                if sum(w) >= 10:
                    continue
                ws = [x / 10 for x in w] + [1 - sum(w) / 10]
                pv = sum(wi * probs[k]["val"] for wi, k in zip(ws, combo, strict=False))
                s = vf1(pv)
                if best is None or s > best[0]:
                    best = (s, ws)
            ens[" + ".join(combo)] = {"members": list(combo), "weights": [round(x, 2) for x in best[1]], "val_macro_f1": round(best[0], 4)}
    single = max(keys, key=lambda k: (results[k]["val"]["macro_f1"], results[k]["val"]["accuracy"]))
    top_ens = max(ens, key=lambda k: ens[k]["val_macro_f1"]) if ens else None
    for name in sorted(ens, key=lambda k: -ens[k]["val_macro_f1"])[:8]:
        e = ens[name]
        p = {k: sum(w * probs[m][k] for w, m in zip(e["weights"], e["members"], strict=False)) for k in sets}
        e.update(report(p))
        results[f"ens:{name}"] = e
    chosen = single
    if top_ens and ens[top_ens]["val_macro_f1"] >= results[single]["val"]["macro_f1"] + ENSEMBLE_MARGIN:
        chosen = f"ens:{top_ens}"
    meta = {"trained_at": datetime.now(UTC).isoformat(timespec="seconds"), "chosen": chosen,
            "best_single": single,
            "selection": f"highest validation macro-F1 (template + real held-out groups); an ensemble needs +{ENSEMBLE_MARGIN} "
                         "over the best single model; final test never used for selection",
            "labels": LABELS, "n_train": len(Xtr), "n_val": len(vrows), "n_val_template": len(va), "n_val_real": len(pva),
            "n_test": len(final), "paraphrases_used": not a.no_paraphrases, "results": results}
    (out / "results.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    print("BEST SINGLE", single, json.dumps({k: results[single][k]["accuracy"] for k in ("val", "test")}))
    print("CHOSEN", chosen, json.dumps({k: results[chosen][k]["accuracy"] for k in ("val", "test")}))


if __name__ == "__main__":
    main()
