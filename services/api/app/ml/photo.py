"""Photo to complaint: guess what a citizen's photo shows (pothole, garbage, blocked drain...) and which department
owns it, with OpenAI's CLIP ViT-B/32 (open source, 151M parameters, CPU) used zero-shot: the photo is compared with
short descriptions of each problem ("a photo of a pothole in a road"); several descriptions per problem are averaged
(prompt ensembling). No training on our side. Photos that look like none of them (a selfie, food, a document) match
the "not a civic problem" descriptions and get no suggestion. The citizen always confirms the guess.

Without the model (the 512 MB live demo) enabled() is False and the chat simply asks the citizen to describe it."""
from __future__ import annotations

import io
import logging
import threading

from ..core.config import get_settings

log = logging.getLogger(__name__)

PROBLEMS = {
    "pothole": ("roads", ["a photo of a pothole in a road", "a damaged road full of potholes",
                          "a broken and cracked road surface"]),
    "garbage": ("sanitation", ["a photo of a pile of garbage on the street", "an overflowing garbage bin",
                               "plastic waste and litter dumped on the roadside"]),
    "drain": ("drainage", ["a photo of a blocked drain full of garbage", "an open sewer drain with dirty water",
                           "sewage water overflowing onto the street", "a flooded waterlogged street after heavy rain",
                           "an open manhole on the road"]),
    "water_leak": ("water", ["a photo of a burst water pipe spraying water",
                             "a broken water main with water bubbling up through the road",
                             "workers repairing a leaking water pipeline in the street",
                             "drinking water leaking and running down the road"]),
    "streetlight": ("streetlights", ["a photo of a broken street light", "a fallen street lamp pole",
                                     "a damaged lamp post"]),
    "power": ("power", ["a photo of fallen electric wires", "an electric pole with tangled power lines",
                        "an electrical transformer on a pole", "a tree fallen on power lines"]),
    "traffic": ("traffic", ["a photo of a traffic jam", "heavy traffic congestion on a city road"]),
    "none": (None, ["a photo of a person's face", "a photo of food", "a photo of a document or a screenshot",
                    "a photo of a clean, tidy street", "a photo of a pet animal at home", "a photo of the inside of a room"]),
}
MIN_CONFIDENCE = 0.45

_lock = threading.Lock()
_state: dict = {}
_failed = False


def enabled() -> bool:
    if _failed or not get_settings().photo_model:
        return False
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except Exception:
        return False
    return True


def _vec(out):
    """Projected CLIP embedding (newer transformers return an output object, older a tensor)."""
    return out if hasattr(out, "norm") else out.pooler_output


def _load():
    global _failed
    if _state:
        return _state
    with _lock:
        if not _state:
            try:
                import torch
                from transformers import CLIPModel, CLIPProcessor
                name = get_settings().photo_model
                model = CLIPModel.from_pretrained(name).eval()
                proc = CLIPProcessor.from_pretrained(name)
                keys = list(PROBLEMS)
                texts = [t for k in keys for t in PROBLEMS[k][1]]
                with torch.inference_mode():
                    tin = proc(text=texts, return_tensors="pt", padding=True)
                    temb = _vec(model.get_text_features(**tin))
                    temb = temb / temb.norm(dim=-1, keepdim=True)
                per, i = [], 0
                for k in keys:            # prompt ensembling: the average of each problem's descriptions
                    n = len(PROBLEMS[k][1])
                    v = temb[i:i + n].mean(0)
                    per.append(v / v.norm())
                    i += n
                _state.update(model=model, proc=proc, keys=keys, text=torch.stack(per),
                              scale=float(model.logit_scale.exp()))
            except Exception as e:
                _failed = True
                log.warning("photo model unavailable: %s", e)
                raise
    return _state


# What the same place looks like once fixed (used to check an officer's "after" photo).
FIXED = {
    "pothole": ["a smooth, freshly repaired asphalt road", "a newly paved road with no potholes", "a road with a neat new patch"],
    "garbage": ["a clean street with no garbage", "a swept, tidy footpath", "an empty clean roadside"],
    "drain": ["a clean, clear drain grate", "a dry street with clear drains", "a clean empty drain channel"],
    "water_leak": ["a repaired water pipe with no leak", "a dry road with no water leaking"],
    "streetlight": ["a working street light", "a new street lamp on a pole"],
    "power": ["neat, intact power lines on an upright pole", "a repaired electric pole"],
    "traffic": ["an empty road with smoothly moving traffic"],
}
CATEGORY_PROBLEM = {v[0]: k for k, v in PROBLEMS.items() if v[0]}
_fixed: dict = {}


def still_visible(image_bytes: bytes, problem: str) -> float | None:
    """P(the problem is still visible) for one photo: CLIP zero-shot between the problem's descriptions and the
    'fixed' descriptions for that problem (two-way softmax over the averaged embeddings). None without the model."""
    if not enabled() or problem not in FIXED:
        return None
    import torch
    from PIL import Image
    try:
        s = _load()
        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception:
        return None
    with torch.inference_mode():
        if problem not in _fixed:
            tin = s["proc"](text=FIXED[problem], return_tensors="pt", padding=True)
            t = _vec(s["model"].get_text_features(**tin))
            v = (t / t.norm(dim=-1, keepdim=True)).mean(0)
            _fixed[problem] = v / v.norm()
        emb = _vec(s["model"].get_image_features(**s["proc"](images=im, return_tensors="pt")))
        emb = emb / emb.norm(dim=-1, keepdim=True)
        pair = torch.stack([s["text"][s["keys"].index(problem)], _fixed[problem]])
        p = (s["scale"] * emb @ pair.T).softmax(-1)[0, 0].item()
    return round(p, 3)


def classify(image_bytes: bytes) -> dict | None:
    """{problem, department, confidence, ranked: [(problem, p)...]} or None when the model is not available here.
    `department` is None when the photo does not look like a civic problem or the model is unsure."""
    if not enabled():
        return None
    import torch
    from PIL import Image
    try:
        s = _load()
        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception:
        return None
    with torch.inference_mode():
        emb = _vec(s["model"].get_image_features(**s["proc"](images=im, return_tensors="pt")))
        emb = emb / emb.norm(dim=-1, keepdim=True)
        p = (s["scale"] * emb @ s["text"].T).softmax(-1)[0].tolist()
    ranked = sorted(zip(s["keys"], p, strict=False), key=lambda kv: -kv[1])
    top, conf = ranked[0]
    dep = PROBLEMS[top][0] if conf >= MIN_CONFIDENCE else None
    return {"problem": top if dep else None, "department": dep, "confidence": round(conf, 3),
            "ranked": [(k, round(v, 3)) for k, v in ranked[:3]]}
