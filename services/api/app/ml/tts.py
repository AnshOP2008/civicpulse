"""Server read-aloud (text to speech) for when the citizen's browser has no voice for the language.

Meta's MMS-TTS (VITS, one ~36M-parameter model per language, offline on the CPU): English, Hindi, Telugu, Urdu.
Hinglish is read by the Hindi voice after rule-based conversion to Devanagari. About 0.5-1 s per sentence after the
first load (~5 s per language). Licence of the voices: CC BY-NC 4.0 (non-commercial use).
The browser's own voice is always tried first (lib/tts/useSpeak.ts); this is the fallback."""
from __future__ import annotations

import io
import logging
import re
import threading
import wave

from ..core.config import get_settings
from . import translit

log = logging.getLogger(__name__)
VOICES = {"en": "facebook/mms-tts-eng", "hi": "facebook/mms-tts-hin", "te": "facebook/mms-tts-tel",
          "ur": "facebook/mms-tts-urd-script_arabic"}
MAX_CHARS = 600
SENTENCE = re.compile(r"(?<=[.!?।۔؟])\s+")
_lock = threading.Lock()
_voices: dict = {}


def enabled() -> bool:
    if not get_settings().tts:
        return False
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except Exception:
        return False
    return True


def _load(lang: str):
    if lang not in _voices:
        with _lock:
            if lang not in _voices:
                from transformers import AutoTokenizer, VitsModel
                repo = VOICES[lang]
                _voices[lang] = (AutoTokenizer.from_pretrained(repo), VitsModel.from_pretrained(repo).eval())
                log.info("voice %s loaded", repo)
    return _voices[lang]


def speak(text: str, lang: str) -> bytes:
    """WAV bytes (16-bit mono) reading `text` in `lang` (en, hi, hinglish, te, ur)."""
    import numpy as np
    import torch
    if lang == "hinglish":
        text, lang = translit.to_devanagari(text), "hi"
    if lang not in VOICES:
        lang = "en"
    tok, model = _load(lang)
    sr = model.config.sampling_rate
    gap = np.zeros(int(sr * 0.25), dtype=np.float32)
    parts = []
    for s in [p for p in SENTENCE.split((text or "").strip()[:MAX_CHARS]) if p.strip()]:
        enc = tok(s, return_tensors="pt")
        if enc["input_ids"].shape[-1] < 2:        # nothing this voice can read (e.g. only symbols)
            continue
        with torch.inference_mode():
            parts += [model(**enc).waveform[0].numpy(), gap]
    audio = np.concatenate(parts) if parts else np.zeros(int(sr * 0.2), dtype=np.float32)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()
