"""Rough repair-cost range on a work order, only where a published figure exists (data/repair_costs.json).

Today that is potholes: GHMC's own budget (about Rs 1,600) and actual average (Rs 7,396) per pothole. The number of
potholes is read from the complaint's 'size' answer or text ("3 potholes", "two potholes"), else 1. Anything
without a published figure gets no estimate rather than a made-up one."""
import json
import re
import threading

from ..core.config import DATA_DIR

_data: dict | None = None
_lock = threading.Lock()
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "do": 2, "teen": 3, "char": 4, "paanch": 5}
POTHOLE = re.compile(r"pothole|gadd?h?[ae]|गड्ढ|గుంత|గుంటలు|گڑھا|گڑھے", re.I)


def _load() -> dict:
    global _data
    with _lock:
        if _data is None:
            _data = json.loads((DATA_DIR / "repair_costs.json").read_text(encoding="utf-8"))
    return _data


def count(text: str) -> int:
    t = (text or "").lower()
    m = re.search(r"(\d{1,2})\s*(?:potholes|pot holes|gadd?h?e|गड्ढे|గుంతలు|گڑھے)", t) or \
        re.search(r"\b(one|two|three|four|five|six|do|teen|char|paanch)\s+(?:potholes|pot holes|gadd?h?e)", t)
    if not m:
        return 1
    v = m.group(1)
    return max(1, min(50, int(v) if v.isdigit() else WORDS[v]))


def estimate(category: str, sub_department: str | None, text: str, fields: dict | None = None) -> dict | None:
    item = _load()["items"]["pothole"]
    blob = " ".join([text or "", sub_department or "", str((fields or {}).get("size", ""))])
    if category not in item["categories"] or not POTHOLE.search(blob):
        return None
    n = count(blob)
    return {"item": "pothole", "units": n, "low": n * item["per_unit_low"], "high": n * item["per_unit_high"],
            "per_unit_low": item["per_unit_low"], "per_unit_high": item["per_unit_high"],
            "currency": "INR", "basis": item["basis"], "source_url": item["source_url"]}
