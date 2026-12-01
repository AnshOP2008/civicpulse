"""IndicTrans2 (AI4Bharat) translation between English, Hindi, Telugu and Urdu, on the CPU.

Three distilled models: English -> Indian language (indictrans2-en-indic-dist-200M), Indian language -> English
(indictrans2-indic-en-dist-200M), Indian <-> Indian (indictrans2-indic-indic-dist-320M). Chosen over NLLB-200 600M
after a side-by-side test on 100 FLEURS/FLORES sentences per direction (chrF++, same beam size 4): better in all
8 directions tested and 2-3x faster (docs/DECISIONS.md).

The models' code needs transformers 4.x while this app uses transformers 5, so they run in a separate worker process
with its own environment (.venv-mt, services/api/indictrans_worker/). This module starts the worker on first use and
talks to it over stdin/stdout (one JSON line each way). If the worker environment or the model downloads are missing,
available() is False and translate.py uses NLLB instead.
"""
from __future__ import annotations

import atexit
import json
import logging
import os
import subprocess
import threading
from pathlib import Path

from ..core.config import REPO_DIR, get_settings

log = logging.getLogger(__name__)
LANGS = ("en", "hi", "te", "ur")
WORKER = Path(__file__).resolve().parents[2] / "indictrans_worker" / "worker.py"
REPOS = ("ai4bharat/indictrans2-en-indic-dist-200M", "ai4bharat/indictrans2-indic-en-dist-200M",
         "ai4bharat/indictrans2-indic-indic-dist-320M")
TIMEOUT_S = 120          # first call of a direction loads its model (~10 s); later calls take about a second

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_next_id = 0
_failed = False
_checked: bool | None = None


def _python() -> Path:
    p = Path(get_settings().indictrans_python)
    return p if p.is_absolute() else REPO_DIR / p


def _models_cached() -> bool:
    try:
        from huggingface_hub import snapshot_download
        for r in REPOS:
            snapshot_download(r, allow_patterns=["config.json"], local_files_only=True)
        return True
    except Exception:
        return False


def available(src: str = "en", tgt: str = "hi") -> bool:
    """True when IndicTrans2 can translate src -> tgt here (worker environment and models present)."""
    global _checked
    if _failed or not get_settings().indictrans or src not in LANGS or tgt not in LANGS or src == tgt:
        return False
    if _checked is None:
        _checked = _python().exists() and WORKER.exists() and _models_cached()
    return _checked


def _start():
    global _proc
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "HF_HUB_OFFLINE": "1",
           "TRANSFORMERS_OFFLINE": "1"}
    _proc = subprocess.Popen([str(_python()), "-X", "utf8", str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1, env=env,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log.info("IndicTrans2 worker started (pid %s)", _proc.pid)


def _ask(req: dict) -> dict:
    """Send one request and wait for its reply (one request at a time)."""
    global _next_id, _failed
    with _lock:
        if _proc is None or _proc.poll() is not None:
            _start()
        _next_id += 1
        req = {**req, "id": _next_id}
        result: dict = {}

        def read():
            line = _proc.stdout.readline()
            result["line"] = line
        try:
            _proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            _proc.stdin.flush()
            t = threading.Thread(target=read, daemon=True)
            t.start()
            t.join(TIMEOUT_S)
        except OSError as e:
            _failed = True
            raise RuntimeError(f"IndicTrans2 worker unavailable: {e}") from e
        if not result.get("line"):
            _proc.kill()
            raise RuntimeError("IndicTrans2 worker did not answer in time")
    reply = json.loads(result["line"])
    if reply.get("error"):
        raise RuntimeError(reply["error"])
    return reply


def translate_batch(texts: list[str], src: str, tgt: str, beams: int = 4) -> list[str]:
    if not texts:
        return []
    return _ask({"texts": list(texts), "src": src, "tgt": tgt, "beams": beams})["out"]


def stop():
    global _proc
    if _proc is not None and _proc.poll() is None:
        _proc.kill()
    _proc = None


atexit.register(stop)      # never leave the worker running after the app exits
