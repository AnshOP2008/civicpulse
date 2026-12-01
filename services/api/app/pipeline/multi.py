"""Several problems in one message ("No water since Monday and the street light near the temple is broken").

The message is cut into clauses at sentence ends, commas and joining words ("and", "also", "aur", "और", "మరియు",
"اور"...). Those clauses are only candidate cut points: a joining word inside one problem ("leaves aur plastic")
must not split it. So we try every way of grouping consecutive clauses into 2 parts (or 3, for long messages),
route each part with the same model in one batch, and keep the grouping whose weakest part is the most confident.
A grouping counts only when every part
  - has at least 3 words and the model is very confident about it (>= 0.95),
  - gets some share (>= 0.002) from the model reading the whole message, and
  - is a different department from the other parts ('other' never counts).
Otherwise the message stays one complaint. The citizen always confirms the split (they can untick a part)."""
import itertools
import re

from ..ml import classifier

CLAUSE_CONF = 0.95
WHOLE_SHARE = 0.002
MAX_ISSUES = 3
MIN_WORDS = 3
MAX_CLAUSES = 8          # longer messages: clauses beyond this are glued to the last one (search stays small)

_JOINERS = [r"and also", r"and", r"also", r"plus", r"as well as", r"aur", r"aur bhi", r"saath hi", r"inka", r"inkaa",
            r"mariyu", r"और", r"तथा", r"साथ ही", r"मरियु", r"మరియు", r"ఇంకా", r"اور", r"نیز"]
_SPLIT = re.compile(r"(?:[.!?;\n।۔؟]+|,)\s*|\s+(?:" + "|".join(sorted(_JOINERS, key=len, reverse=True)) + r")\s+",
                    re.I)


def clauses(text: str) -> list[str]:
    return [c.strip(" ,.-") for c in _SPLIT.split(text or "") if c and c.strip(" ,.-")]


def _groupings(n: int):
    """Ways to cut n clauses into 2 or 3 consecutive parts, as lists of (start, end) spans."""
    for k in range(1, n):
        yield [(0, k), (k, n)]
    if n >= 3:
        for a, b in itertools.combinations(range(1, n), 2):
            yield [(0, a), (a, b), (b, n)]


def detect(text: str, whole: dict | None = None) -> list[dict]:
    """[{category, text}] with 2+ entries when the message holds separate problems for different departments,
    else []. `whole` is classifier.predict(text) when the caller already has it."""
    parts = clauses(text)
    if len(parts) < 2:
        return []
    if len(parts) > MAX_CLAUSES:
        parts = parts[:MAX_CLAUSES - 1] + [", ".join(parts[MAX_CLAUSES - 1:])]
    n = len(parts)
    whole = whole or classifier.predict(text)
    share = whole.get("proba") or {}
    groupings = list(_groupings(n))
    spans = sorted({s for g in groupings for s in g if len(" ".join(parts[s[0]:s[1]]).split()) >= MIN_WORDS})
    preds = dict(zip(spans, classifier.predict_many([", ".join(parts[a:b]) for a, b in spans]), strict=False)) if spans else {}

    def ok(s):
        p = preds.get(s)
        return p is not None and p["department"] != "other" and p["confidence"] >= CLAUSE_CONF \
            and share.get(p["department"], 0.0) >= WHOLE_SHARE

    best, best_score = None, 0.0
    for g in groupings:
        if not all(ok(s) for s in g):
            continue
        deps = [preds[s]["department"] for s in g]
        if len(set(deps)) != len(deps):
            continue
        score = min(preds[s]["confidence"] for s in g)
        if score > best_score + 1e-9 or (best and abs(score - best_score) <= 1e-9 and len(g) < len(best)):
            best, best_score = g, score
    if not best:
        return []
    return [{"category": preds[s]["department"], "text": ", ".join(parts[s[0]:s[1]])} for s in best[:MAX_ISSUES]]
