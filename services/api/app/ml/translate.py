"""Translate between English, Hindi, Hinglish (Hindi written in English letters), Telugu and Urdu.

- English / Hindi / Telugu / Urdu, any direction: AI4Bharat's IndicTrans2 (distilled 200M/320M, ml/indictrans.py)
  when its models are downloaded: better than NLLB in all 8 directions tested and 2-3x faster. Otherwise Meta's
  NLLB-200 distilled 600M (open source, CPU; loaded on first use, about 10 s, then about 2 s per sentence). NLLB was
  chosen earlier over OPUS-MT (MarianMT), which was too inaccurate ("Charminar" -> "Fourminar").
- Hindi <-> Hinglish: rules in translit.py (no model).
- Hinglish -> anything else: Hinglish -> Hindi script (rules) -> NLLB. Anything -> Hinglish: NLLB into Hindi -> rules.
Text is translated one sentence at a time (NLLB tends to drop a sentence when given several).
Without the model (e.g. the 512 MB live demo) only Hindi <-> Hinglish works; anything else raises Unavailable.
"""
from __future__ import annotations

import logging
import re
import threading
from functools import lru_cache

from ..core.config import get_settings
from . import indictrans, translit

log = logging.getLogger(__name__)
LANGS = ("en", "hi", "hinglish", "te", "ur")
NLLB_CODE = {"en": "eng_Latn", "hi": "hin_Deva", "te": "tel_Telu", "ur": "urd_Arab"}
SENTENCE = re.compile(r"(?<=[.!?।۔؟])\s+")     # . ! ? and the Hindi / Urdu full stops, Urdu ?
TELUGU = re.compile(r"[ఀ-౿]")
ARABIC = re.compile(r"[؀-ۿ]")
OTHER_SCRIPTS = re.compile(r"[ঀ-௿ಀ-෿]")    # Bengali, Gujarati, Tamil, Kannada, Malayalam...
MAX_CHARS = 1500

_lock = threading.Lock()
_model = None
_tok = None
_failed = False


class Unavailable(RuntimeError):
    pass


def nllb_enabled() -> bool:
    if _failed or not get_settings().translate_model:
        return False
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except Exception:
        return False
    return True


def enabled() -> bool:
    """True when a translation model can be used here (IndicTrans2 downloaded, or NLLB configured)."""
    if indictrans.available():
        return True
    if _failed or not get_settings().translate_model:
        return False
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except Exception:
        return False
    return True


def _load():
    global _model, _tok, _failed
    if _model is not None:
        return _model, _tok
    with _lock:
        if _model is None:
            try:
                import torch
                from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
                name = get_settings().translate_model
                log.info("loading translation model %s", name)
                _tok = AutoTokenizer.from_pretrained(name)
                _model = AutoModelForSeq2SeqLM.from_pretrained(name).eval()
                torch.set_num_threads(max(1, min(8, torch.get_num_threads())))
            except Exception as e:      # missing download, no memory...: say so instead of failing every call slowly
                _failed = True
                log.warning("translation model unavailable: %s", e)
                raise Unavailable("translation model could not be loaded") from e
    return _model, _tok


@lru_cache(maxsize=4096)
def _mt_sentence(text: str, src: str, tgt: str) -> str:
    import torch
    model, tok = _load()
    tok.src_lang = NLLB_CODE[src]
    enc = tok([text], return_tensors="pt", truncation=True, max_length=256)
    with torch.inference_mode():
        out = model.generate(**enc, forced_bos_token_id=tok.convert_tokens_to_ids(NLLB_CODE[tgt]), num_beams=4,
                             max_new_tokens=256)
    return tok.decode(out[0], skip_special_tokens=True)


def mt_batch(texts: list[str], src: str, tgt: str, beams: int = 2) -> list[str]:
    """Many short texts at once (used offline to translate the app's screen text); no sentence splitting."""
    import torch
    model, tok = _load()
    tok.src_lang = NLLB_CODE[src]
    enc = tok(texts, return_tensors="pt", padding=True, truncation=True, max_length=256)
    with torch.inference_mode():
        out = model.generate(**enc, forced_bos_token_id=tok.convert_tokens_to_ids(NLLB_CODE[tgt]), num_beams=beams,
                             max_new_tokens=256)
    return tok.batch_decode(out, skip_special_tokens=True)


@lru_cache(maxsize=4096)
def _it2_sentences(parts: tuple[str, ...], src: str, tgt: str) -> tuple[str, ...]:
    return tuple(indictrans.translate_batch(list(parts), src, tgt))


def _mt_engine(text: str, src: str, tgt: str) -> tuple[str, str]:
    """(translation, engine): IndicTrans2 when available for this pair, else NLLB."""
    parts = [p for p in SENTENCE.split(text.strip()) if p.strip()]
    if indictrans.available(src, tgt):
        try:
            return " ".join(_it2_sentences(tuple(parts), src, tgt)), "indictrans2"
        except Exception as e:      # model failed to load: fall back to NLLB rather than fail the request
            log.warning("IndicTrans2 failed, using NLLB: %s", e)
    if not nllb_enabled():
        raise Unavailable("this translation needs the translation model")
    return " ".join(_mt_sentence(p, src, tgt) for p in parts), "nllb"


def _mt(text: str, src: str, tgt: str) -> str:
    return _mt_engine(text, src, tgt)[0]


def to_english(text: str, lang: str) -> str | None:
    """English for routing a Telugu / Urdu complaint, or None when the model is not available here."""
    if lang not in ("te", "ur") or not enabled():
        return None
    try:
        return _mt(text[:MAX_CHARS], lang, "en")
    except Unavailable:
        return None


def unsupported_script(text: str) -> bool:
    """Tamil, Bengali etc.: not offered here (English, Hindi, Hinglish, Telugu and Urdu are)."""
    return bool(OTHER_SCRIPTS.search(text)) and not (translit.DEVA.search(text) or TELUGU.search(text) or ARABIC.search(text))


def detect(text: str) -> str:
    counts = {"hi": len(translit.DEVA.findall(text)), "te": len(TELUGU.findall(text)), "ur": len(ARABIC.findall(text))}
    lang, n = max(counts.items(), key=lambda kv: kv[1])
    if n:
        return lang
    return "hinglish" if translit.looks_hinglish(text) else "en"


def translate(text: str, to: str, source: str | None = None) -> dict:
    """{text, from, to, engine}; engine is 'indictrans2' or 'nllb' (+'+rules' via Hinglish), 'rules' or 'none'."""
    if to not in LANGS:
        raise ValueError(to)
    text = (text or "").strip()[:MAX_CHARS]
    src = source if source in LANGS else detect(text)
    if not text or src == to:
        return {"text": text, "from": src, "to": to, "engine": "none"}
    if src == "hi" and to == "hinglish":
        out, eng = translit.to_hinglish(text), "rules"
    elif src == "hinglish" and to == "hi":
        out, eng = translit.to_devanagari(text), "rules"
    else:   # NLLB between the script languages; Hinglish goes through Hindi script on either side
        a, b = ("hi" if src == "hinglish" else src), ("hi" if to == "hinglish" else to)
        out, model = _mt_engine(translit.to_devanagari(text) if src == "hinglish" else text, a, b)
        if to == "hinglish":
            out = translit.to_hinglish(out)
        eng = f"{model}+rules" if "hinglish" in (src, to) else model
    return {"text": out, "from": src, "to": to, "engine": eng}
