"""Loads the trained department classifier and serves predictions. Preferred, in order, whichever has its weights
present: the fine-tuned multilingual-e5-large in ml/models/routing_ft_e5l (round 3, ml/routing/train_routing_v2.py),
then the fine-tuned MuRIL in ml/models/routing_ft (round 2). Fallbacks: e5-small embeddings + logistic regression, then
TF-IDF when the embedding model cannot load. Raises nothing at import; `available()` reports readiness."""
import json
import logging
import threading

import joblib

from ..core.config import MODELS_DIR, get_settings
from . import embeddings

log = logging.getLogger("app.classifier")
_lock = threading.Lock()
_model = None
_metrics: dict = {}
_features: str | None = None
MODEL_FILES = {"e5": ("classifier.joblib", "metrics.json"), "tfidf": ("classifier_tfidf.joblib", "metrics_tfidf.json")}
FT_DIRS = [MODELS_DIR / "routing_ft_e5l", MODELS_DIR / "routing_ft"]     # preference order; weights are git-ignored
FT_DIR = next((d for d in FT_DIRS if (d / "model.safetensors").exists()), FT_DIRS[-1])   # the one load() will use


class FineTuned:
    """Sequence-classification model with a sklearn-like predict_proba / classes_ interface (CPU inference)."""

    def __init__(self, path):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSequenceClassification.from_pretrained(path).eval()
        res = json.loads((path / "results.json").read_text(encoding="utf-8"))
        self.classes_ = res["labels"]
        self.prefix = "query: " if "e5" in res["chosen"] else ""
        cal = path / "calibration.json"      # temperature fitted on the validation split (not the test set)
        self.temperature = json.loads(cal.read_text(encoding="utf-8"))["temperature"] if cal.exists() else 1.0

    def predict_proba(self, texts):
        with self.torch.no_grad():
            b = self.tok([self.prefix + t for t in texts], padding=True, truncation=True, max_length=96, return_tensors="pt")
            return self.torch.softmax(self.model(**b).logits / self.temperature, -1).numpy()


def _ft_metrics(path=None) -> dict:
    res = json.loads(((path or FT_DIR) / "results.json").read_text(encoding="utf-8"))
    r = res["results"][res["chosen"]]
    return {"model_version": f"ft-{res['trained_at'][:10]}", "trained_at": res["trained_at"],
            "embedding_model": res["chosen"].split(":", 1)[1], "features": "finetuned",
            "algorithm": "fine-tuned transformer (sequence classification), selected on validation macro-F1",
            "n_train": res["n_train"], "n_test": res["n_test"], "accuracy": r["test"]["accuracy"],
            "macro_f1": r["test"]["macro_f1"], "per_language": r["test"]["per_language"],
            "validation": r["val"], "human_test": {"accuracy": r["test"]["accuracy"], "n": r["test"]["n"],
                                                   "per_language": r["test"]["per_language"]},
            "confusion": {"labels": [], "matrix": []}, "corrections_used": 0,
            "test_set": "hand-written English/Hindi/Hinglish complaints (never used for training or selection)"}


def _choose_features() -> str:
    """e5 only when its encoder runs here and is the one the head was trained on; a different model's vectors would be meaningless."""
    if embeddings.mode() != "semantic":
        return "tfidf"
    model_file, metrics_file = MODEL_FILES["e5"]
    trained_on = None
    if (MODELS_DIR / model_file).exists() and (MODELS_DIR / metrics_file).exists():
        trained_on = json.loads((MODELS_DIR / metrics_file).read_text(encoding="utf-8")).get("embedding_model")
    if trained_on == get_settings().embedding_model:
        return "e5"
    log.warning("classifier was trained on %s but EMBEDDING_MODEL is %s; using TF-IDF", trained_on, get_settings().embedding_model)
    return "tfidf"


def active_features() -> str:
    load()
    return _features or "tfidf"


def load(force: bool = False):
    global _model, _metrics, _features
    with _lock:
        if _model is not None and not force:
            return _model
        for d in (FT_DIRS if get_settings().use_finetuned_router else []):
            if not (d / "model.safetensors").exists():
                continue
            try:
                _model, _metrics, _features = FineTuned(d), _ft_metrics(d), "finetuned"
                log.info("classifier loaded: fine-tuned %s from %s", _metrics["embedding_model"], d.name)
                return _model
            except Exception:
                log.exception("fine-tuned router in %s failed to load; falling back", d.name)
        _features = _choose_features()
        model_file, metrics_file = MODEL_FILES[_features]
        path = MODELS_DIR / model_file
        if not path.exists():
            log.error("classifier not found at %s — run ml/train_classifier.py", path)
            return None
        _model = joblib.load(path)
        mp = MODELS_DIR / metrics_file
        _metrics = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
        log.info("classifier loaded: %s (%s)", _metrics.get("model_version"), _features)
        return _model


def swap(model, metrics: dict):
    """Hot-swap after an admin retrain (e5/TF-IDF head). The fine-tuned router stays active; it is retrained offline."""
    global _model, _metrics
    with _lock:
        if _features == "finetuned":
            return
        _model, _metrics = model, metrics


def available() -> bool:
    return load() is not None


def metrics() -> dict:
    load()
    return _metrics


def predict(text: str) -> dict:
    """Returns {"department", "confidence", "proba": {label: p}} or a needs-review fallback."""
    m = load()
    if m is None or not (text or "").strip():
        return {"department": "other", "confidence": 0.0, "proba": {}, "available": False}
    probs = m.predict_proba([text])[0]
    labels = list(m.classes_)
    proba = {lab: round(float(p), 4) for lab, p in zip(labels, probs, strict=False)}
    best = max(proba, key=proba.get)
    return {"department": best, "confidence": proba[best], "proba": proba, "available": True}


def predict_many(texts: list[str]) -> list[dict]:
    """predict() for several texts in one batch (same output shape)."""
    m = load()
    if m is None or not texts:
        return [predict(t) for t in texts]
    labels = list(m.classes_)
    out = []
    for probs in m.predict_proba(list(texts)):
        proba = {lab: round(float(p), 4) for lab, p in zip(labels, probs, strict=False)}
        best = max(proba, key=proba.get)
        out.append({"department": best, "confidence": proba[best], "proba": proba, "available": True})
    return out
