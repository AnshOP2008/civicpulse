"""Text embeddings for duplicate detection.

Preferred: multilingual-e5-small via sentence-transformers (semantic, cross-lingual, 384-d).
Fallback: hashed character 2–4-gram TF vectors (384-d to match vector(384), l2-normalised). The fallback is LEXICAL —
it matches paraphrases that share words/spellings, not meaning across languages — and every vector
is tagged with `kind` so the API and duplicate explanations report which mode was used."""
import logging
import threading
import unicodedata

import numpy as np

from ..core.config import get_settings

log = logging.getLogger("app.embeddings")
_lock = threading.Lock()
_model = None
_mode = None  # "semantic" | "lexical"
_hasher = None
_encoders: dict = {}
_encoders_lock = threading.Lock()


def _encoder(name: str):
    with _encoders_lock:
        if name not in _encoders:
            from sentence_transformers import SentenceTransformer
            _encoders[name] = SentenceTransformer(name)
        return _encoders[name]


def encode(texts: list[str], name: str | None = None) -> np.ndarray:
    """Normalised vectors from a sentence-transformers model (prefixes are the caller's choice)."""
    model = _encoder(name or get_settings().embedding_model)
    return model.encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False)


def _norm(t: str) -> str:
    return unicodedata.normalize("NFC", t or "").lower()


def load():
    global _model, _mode, _hasher
    with _lock:
        if _mode:
            return _mode
        s = get_settings()
        if s.use_embeddings:
            try:
                _model = _encoder(s.embedding_model)
                _model.encode(["query: warm up"], normalize_embeddings=True, show_progress_bar=False)
                _mode = "semantic"
                log.info("embeddings: semantic (%s)", s.embedding_model)
                return _mode
            except Exception as e:  # missing package / no network for model download
                log.warning("embeddings: semantic model unavailable (%s); using lexical fallback", type(e).__name__)
        from sklearn.feature_extraction.text import HashingVectorizer
        _hasher = HashingVectorizer(analyzer="char_wb", ngram_range=(2, 4), n_features=384,
                                    alternate_sign=False, norm="l2", preprocessor=_norm)
        _mode = "lexical"
        return _mode


def mode() -> str:
    return _mode or load()


def embed(text: str, kind: str = "passage") -> list[float]:
    m = load()
    if m == "semantic":
        v = encode([f"{kind}: {text}"])[0]
    else:
        v = _hasher.transform([text]).toarray()[0]
    return [round(float(x), 5) for x in v]


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va, vb = np.asarray(a), np.asarray(b)
    d = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(va @ vb / d) if d else 0.0
