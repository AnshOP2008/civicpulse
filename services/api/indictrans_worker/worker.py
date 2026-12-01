"""IndicTrans2 translation worker: runs in its own Python environment (.venv-mt, transformers 4.46, see
requirements.txt next to this file) because the models' code does not work with the transformers 5 the app uses.

Protocol: one JSON object per line on stdin -> one JSON object per line on stdout.
  {"id": 1, "texts": ["..."], "src": "en", "tgt": "te", "beams": 4}  ->  {"id": 1, "out": ["..."]}
  {"id": 2, "ping": true}                                              ->  {"id": 2, "ok": true, "loaded": [...]}
Errors come back as {"id": ..., "error": "..."}. Models load on first use of each direction and stay in memory.
Nothing is written to stdout except replies (logs go to stderr)."""
import importlib.util
import json
import sys
import types
from pathlib import Path

CODE = {"en": "eng_Latn", "hi": "hin_Deva", "te": "tel_Telu", "ur": "urd_Arab"}
REPOS = {"en-indic": "ai4bharat/indictrans2-en-indic-dist-200M",
         "indic-en": "ai4bharat/indictrans2-indic-en-dist-200M",
         "indic-indic": "ai4bharat/indictrans2-indic-indic-dist-320M"}
BATCH = 8

# urduhack's package __init__ imports TensorFlow; the Urdu normaliser only needs its plain cleaning modules.
_spec = importlib.util.find_spec("urduhack")
if _spec and "urduhack" not in sys.modules:
    _pkg = types.ModuleType("urduhack")
    _pkg.__path__ = list(_spec.submodule_search_locations)
    sys.modules["urduhack"] = _pkg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from indic_processor import IndicProcessor  # noqa: E402

import torch  # noqa: E402
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # noqa: E402

torch.set_num_threads(max(1, min(8, torch.get_num_threads())))
_proc = IndicProcessor(inference=True)
_models: dict = {}


def kind(src, tgt):
    return "en-indic" if src == "en" else "indic-en" if tgt == "en" else "indic-indic"


def load(k):
    if k not in _models:
        repo = REPOS[k]
        tok = AutoTokenizer.from_pretrained(repo, trust_remote_code=True)
        model = AutoModelForSeq2SeqLM.from_pretrained(repo, trust_remote_code=True).eval()
        _models[k] = (tok, model)
        print(f"loaded {repo}", file=sys.stderr, flush=True)
    return _models[k]


def translate(texts, src, tgt, beams=4):
    tok, model = load(kind(src, tgt))
    out = []
    for i in range(0, len(texts), BATCH):
        batch = _proc.preprocess_batch(texts[i:i + BATCH], src_lang=CODE[src], tgt_lang=CODE[tgt])
        enc = tok(batch, truncation=True, padding="longest", return_tensors="pt", return_attention_mask=True)
        with torch.inference_mode():
            gen = model.generate(**enc, num_beams=beams, max_length=256, use_cache=True)
        dec = tok.batch_decode(gen, skip_special_tokens=True, clean_up_tokenization_spaces=True)
        out += _proc.postprocess_batch(dec, lang=CODE[tgt])
    return out


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        req = {}
        try:
            req = json.loads(line)
            if req.get("ping"):
                reply = {"id": req.get("id"), "ok": True, "loaded": sorted(_models)}
            else:
                src, tgt = req["src"], req["tgt"]
                if src not in CODE or tgt not in CODE or src == tgt:
                    raise ValueError(f"unsupported pair {src}->{tgt}")
                reply = {"id": req.get("id"), "out": translate(list(req["texts"]), src, tgt, int(req.get("beams", 4)))}
        except Exception as e:      # report, keep serving
            reply = {"id": req.get("id"), "error": f"{type(e).__name__}: {e}"}
        sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
