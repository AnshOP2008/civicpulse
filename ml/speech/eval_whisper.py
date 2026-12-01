"""Word/character error rate of faster-whisper models on real read speech (Google FLEURS test split, CC-BY-4.0).

Hindi: hi_in. English: en_us (FLEURS has no Indian-English set; this is a proxy). No open code-mixed Hindi-English
speech test set was found in a keyless form, so Hinglish is not measured here.
Same random sample of clips for every configuration. Usage: python eval_whisper.py --out results.json --n 120
"""
import argparse
import csv
import json
import random
import re
import tarfile
import time
import unicodedata
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/datasets/google/fleurs/resolve/main/data/{lang}/{path}"
CONFIGS = [  # (model, forced language, beam, vad)
    ("small", False, 5, False), ("small", True, 5, False), ("small", True, 1, False), ("small", True, 5, True),
    ("medium", True, 5, False), ("large-v3-turbo", True, 5, False), ("large-v3", True, 5, False)]


def fetch(lang, path, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        urllib.request.urlretrieve(BASE.format(lang=lang, path=path), dest)
    return dest


def load_wav(path):
    """FLEURS clips are 16 kHz float WAV; decode with soundfile (PyAV 19 breaks faster-whisper's own decoder)."""
    import numpy as np
    import soundfile as sf
    x, sr = sf.read(str(path), dtype="float32", always_2d=True)
    assert sr == 16000, sr
    return np.ascontiguousarray(x.mean(1))


def norm(s):
    s = unicodedata.normalize("NFC", s.lower())
    s = "".join(" " if unicodedata.category(c).startswith(("P", "S")) else c for c in s)
    return re.sub(r"\s+", " ", s).strip()


def sample(lang, n, work):
    tsv = fetch(lang, "test.tsv", work / lang / "test.tsv")
    rows = [r for r in csv.reader(tsv.open(encoding="utf-8"), delimiter="\t")]
    refs = {r[1]: r[2] for r in rows}                       # file name -> raw transcription
    keep = sorted(random.Random(7).sample(sorted(refs), min(n, len(refs))))
    audio = work / lang / "audio"
    if not all((audio / k).exists() for k in keep):
        tar = fetch(lang, "audio/test.tar.gz", work / lang / "test.tar.gz")
        with tarfile.open(tar) as t:
            for m in t.getmembers():
                if Path(m.name).name in keep:
                    m.name = Path(m.name).name
                    t.extract(m, audio)
        tar.unlink()
    return [(audio / k, refs[k]) for k in keep]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results.json")
    ap.add_argument("--n", type=int, default=120)
    ap.add_argument("--work", default="data")
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    import jiwer
    from faster_whisper import WhisperModel
    work = Path(a.work)
    sets = {"hi": sample("hi_in", a.n, work), "en": sample("en_us", a.n, work)}
    out = {"dataset": "google/fleurs test (hi_in, en_us)", "n_per_language": a.n, "results": []}
    models = {}
    for name, forced, beam, vad in CONFIGS:
        if name not in models:
            models.clear()
            try:
                models[name] = WhisperModel(name, device=a.device, compute_type="float16" if a.device == "cuda" else "int8")
            except Exception as e:                      # noqa: BLE001
                out["results"].append({"model": name, "error": f"{type(e).__name__}: {e}"[:300]})
                continue
        m = models[name]
        for lang, clips in sets.items():
            hyp, ref, t0 = [], [], time.time()
            for path, text in clips:
                segs, _ = m.transcribe(load_wav(path), language=lang if forced else None, beam_size=beam, vad_filter=vad)
                hyp.append(norm(" ".join(s.text for s in segs)) or "<empty>")
                ref.append(norm(text))
            r = {"model": name, "forced_language": forced, "beam": beam, "vad": vad, "lang": lang,
                 "wer": round(jiwer.wer(ref, hyp), 4), "cer": round(jiwer.cer(ref, hyp), 4),
                 "sec_per_clip": round((time.time() - t0) / len(clips), 3), "device": a.device}
            out["results"].append(r)
            print(json.dumps(r), flush=True)
            Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
