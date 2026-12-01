"""Benchmark complaint-routing classifiers for English, Hindi and Hinglish (GPU).

Data (en/hi rows only): data/seed/complaints.jsonl (template-generated) + data/lexicon.json glossary terms.
Validation (model selection): held-out phrase groups of the template data (no phrase shared with training).
Final test (never used for training or selection): data/eval/human_test.jsonl en/hi rows + data/eval/handwritten_enhi.jsonl.

Candidates
  frozen:<encoder>  sentence embeddings + calibrated logistic regression (the deployed design)
  ft:<encoder>      full fine-tuning with a classification head
Usage: python train_routing.py --data ../data --out out
Writes out/results.json and, for the selected candidate, out/best/ (model files) — all numbers from this run.
"""
import argparse
import json
import random
import time
from collections import defaultdict
from datetime import datetime, UTC
from pathlib import Path

import numpy as np

LABELS = ["roads", "sanitation", "water", "streetlights", "power", "drainage", "traffic", "health", "education",
          "town_planning", "other"]
FROZEN = ["intfloat/multilingual-e5-small", "intfloat/multilingual-e5-base", "intfloat/multilingual-e5-large",
          "sentence-transformers/LaBSE", "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"]
FINETUNE = ["intfloat/multilingual-e5-small", "intfloat/multilingual-e5-base", "google/muril-base-cased",
            "xlm-roberta-base"]


def jl(p):
    return [json.loads(line) for line in Path(p).read_text(encoding="utf-8").splitlines() if line.strip()]


def group_split(rows, frac=0.25, seed=13):
    rng = random.Random(seed)
    by = defaultdict(set)
    for r in rows:
        by[(r["category"], r["lang_bucket"])].add(r["phrase_id"])
    test = set()
    for _, g in sorted(by.items()):
        g = sorted(g)
        rng.shuffle(g)
        test.update(g[:max(1, round(len(g) * frac))] if len(g) >= 2 else [])
    return [r for r in rows if r["phrase_id"] not in test], [r for r in rows if r["phrase_id"] in test]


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


def frozen(name, Xtr, ytr, sets, device):
    from sentence_transformers import SentenceTransformer
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.linear_model import LogisticRegression
    enc = SentenceTransformer(name, device=device)
    emb = lambda X: enc.encode([prefix(name) + x for x in X], batch_size=128, normalize_embeddings=True, show_progress_bar=False)
    clf = CalibratedClassifierCV(LogisticRegression(C=64.0, class_weight="balanced", max_iter=5000), cv=3)
    clf.fit(emb(Xtr), ytr)
    return {k: list(clf.predict(emb(X))) for k, (X, _, _) in sets.items()}, (enc, clf)


def finetune(name, Xtr, ytr, sets, device, epochs=6, seed=0):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup
    torch.manual_seed(seed)
    tok = AutoTokenizer.from_pretrained(name)
    model = AutoModelForSequenceClassification.from_pretrained(name, num_labels=len(LABELS)).to(device)
    lid = {lab: i for i, lab in enumerate(LABELS)}
    ytr_i = np.array([lid[y] for y in ytr])
    counts = np.bincount(ytr_i, minlength=len(LABELS))
    weights = torch.tensor(len(ytr_i) / (len(LABELS) * np.maximum(counts, 1)), dtype=torch.float, device=device)
    opt = torch.optim.AdamW(model.parameters(), lr=3e-5, weight_decay=0.01)
    steps = epochs * ((len(Xtr) + 31) // 32)
    sched = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
    lossf = torch.nn.CrossEntropyLoss(weight=weights)

    def predict(X):
        model.eval()
        out = []
        with torch.no_grad():
            for i in range(0, len(X), 128):
                b = tok([prefix(name) + x for x in X[i:i + 128]], padding=True, truncation=True, max_length=96, return_tensors="pt").to(device)
                out += model(**b).logits.argmax(-1).tolist()
        return [LABELS[i] for i in out]

    best, best_state, best_epoch = -1, None, 0
    Xv, yv, _ = sets["val"]
    for ep in range(epochs):
        model.train()
        perm = np.random.default_rng(seed + ep).permutation(len(Xtr))
        for i in range(0, len(perm), 32):
            idx = perm[i:i + 32]
            b = tok([prefix(name) + Xtr[j] for j in idx], padding=True, truncation=True, max_length=96, return_tensors="pt").to(device)
            loss = lossf(model(**b).logits, torch.tensor(ytr_i[idx], device=device))
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
        acc = float(np.mean([p == t for p, t in zip(predict(Xv), yv, strict=False)]))
        print(f"  {name} epoch {ep} val_acc {acc:.4f}", flush=True)
        if acc > best:
            best, best_epoch = acc, ep
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    return {k: predict(X) for k, (X, _, _) in sets.items()}, (tok, model, best_epoch)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="../../data")
    ap.add_argument("--out", default="out")
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    D, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = [r for r in jl(D / "seed/complaints.jsonl") if r["language"] in ("en", "hi")]
    tr, va = group_split(rows)
    Xtr = [r["text_original"] for r in tr] + [r["text_en"] for r in tr]
    ytr = [r["category"] for r in tr] * 2
    human = [r for r in jl(D / "eval/human_test.jsonl") if r["lang_bucket"] in ("en", "hi", "code_mixed")]
    hand = jl(D / "eval/handwritten_enhi.jsonl")
    final = human + hand
    held = {normalize_text(r["text"]) for r in final}
    for cat, terms in json.loads((D / "lexicon.json").read_text(encoding="utf-8")).items():
        if cat in LABELS:
            for t in terms:
                if not any(normalize_text(t) in h for h in held):     # never let evaluation wording leak in
                    Xtr.append(t)
                    ytr.append(cat)
    sets = {"val": ([r["text_original"] for r in va], [r["category"] for r in va], [r["lang_bucket"] for r in va]),
            "test": ([r["text"] for r in final], [r["category"] for r in final], [r["lang_bucket"] for r in final])}
    print(f"train {len(Xtr)}  val {len(va)}  final test {len(final)} (human {len(human)} + handwritten {len(hand)})", flush=True)

    results, keep = {}, {}
    for name in FROZEN:
        key = f"frozen:{name}"
        t0 = time.time()
        try:
            preds, obj = frozen(name, Xtr, ytr, sets, a.device)
            results[key] = {k: score(sets[k][1], preds[k], sets[k][2]) for k in sets} | {"seconds": round(time.time() - t0, 1)}
            keep[key] = obj
        except Exception as e:
            results[key] = {"error": f"{type(e).__name__}: {e}"}
        print(key, json.dumps({k: results[key].get(k, {}).get("accuracy") for k in sets}), flush=True)
    for name in FINETUNE:
        key = f"ft:{name}"
        t0 = time.time()
        try:
            preds, obj = finetune(name, Xtr, ytr, sets, a.device)
            results[key] = {k: score(sets[k][1], preds[k], sets[k][2]) for k in sets} | {"seconds": round(time.time() - t0, 1),
                                                                                        "best_epoch": obj[2]}
            keep[key] = obj
        except Exception as e:
            results[key] = {"error": f"{type(e).__name__}: {e}"}
        print(key, json.dumps({k: results[key].get(k, {}).get("accuracy") for k in sets}), flush=True)

    ok = {k: v for k, v in results.items() if "val" in v}
    chosen = max(ok, key=lambda k: (ok[k]["val"]["macro_f1"], ok[k]["val"]["accuracy"]))   # validation only
    best = out / "best"
    best.mkdir(exist_ok=True)
    if chosen.startswith("ft:"):
        tok, model, _ = keep[chosen]
        model.save_pretrained(best)
        tok.save_pretrained(best)
    else:
        import joblib
        enc, clf = keep[chosen]
        joblib.dump(clf, best / "head.joblib")
    meta = {"trained_at": datetime.now(UTC).isoformat(timespec="seconds"), "chosen": chosen,
            "selection": "highest validation macro-F1 (held-out template phrases); final test never used for selection",
            "labels": LABELS, "n_train": len(Xtr), "n_val": len(va), "n_test": len(final), "results": results}
    (out / "results.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    print("CHOSEN", chosen, json.dumps(results[chosen]["test"]))


def normalize_text(s):
    return " ".join(s.lower().split())


if __name__ == "__main__":
    main()
