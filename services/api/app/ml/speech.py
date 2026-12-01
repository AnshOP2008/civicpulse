"""Local speech-to-text fallback (faster-whisper). The browser's own speech input is the primary path; this runs when
the browser has none. The model is loaded lazily on the first request and stays in memory."""
import io
import logging
import threading

from ..core.config import get_settings

log = logging.getLogger("app.speech")
_model = None
_lock = threading.Lock()


def enabled() -> bool:
    if not get_settings().whisper_model:
        return False
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False
    return True


def _load():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            s = get_settings()
            compute = "float16" if s.whisper_device == "cuda" else "int8"
            log.info("loading whisper model %s on %s", s.whisper_model, s.whisper_device)
            _model = WhisperModel(s.whisper_model, device=s.whisper_device, compute_type=compute)
    return _model


def decode(audio: bytes, rate: int = 16000):
    """Any browser recording (WebM/Opus, Ogg, MP4, WAV) → mono float32 samples at 16 kHz."""
    import av
    import numpy as np
    chunks = []
    with av.open(io.BytesIO(audio), mode="r") as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):         # flush
            chunks.append(out.to_ndarray().reshape(-1))
    if not chunks:
        raise ValueError("no audio")
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def transcribe(audio: bytes, language: str | None = None) -> dict:
    """Returns {text, language, duration_s}. `language` is "en", "hi", "te", "ur" or None (auto-detect)."""
    model = _load()
    segments, info = model.transcribe(decode(audio), language=language, beam_size=5, vad_filter=True)
    text = " ".join(seg.text.strip() for seg in segments).strip()
    lang = info.language if info.language in ("en", "hi", "te", "ur") else "other"
    return {"text": text, "language": lang, "duration_s": round(float(info.duration or 0), 2)}
