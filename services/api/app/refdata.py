"""Reference data loaded from data/*.json (departments, wards, SLA, keywords, contacts)."""
import json
import math
import re
import unicodedata
from functools import lru_cache

from .core.config import DATA_DIR

DEPARTMENT_IDS = ["roads", "sanitation", "water", "streetlights", "power", "drainage",
                  "traffic", "health", "education", "town_planning", "other"]


def _load(name):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


@lru_cache
def departments() -> list[dict]:
    qs = _load("field_questions.json")
    out = []
    for d in _load("departments.json"):
        d = dict(d)
        d["required_fields"] = [{"key": k, "label_en": qs[k]["label_en"], "question": qs[k]["question"]}
                                for k in d["required_fields"]]
        out.append(d)
    return out


def department(dep_id: str) -> dict:
    return next((d for d in departments() if d["id"] == dep_id), departments()[-1])


@lru_cache
def wards() -> list[dict]:
    return _load("geo/localities.json")


@lru_cache
def civic_officials() -> dict:
    """Made-up city officials (mayor, deputy mayor, commissioner) and one councillor per ward, for the scorecard."""
    return _load("civic_officials.json")


def ward(ward_id: str | None) -> dict | None:
    return next((w for w in wards() if w["id"] == ward_id), None)


@lru_cache
def sla_config() -> dict:
    return _load("sla.json")


@lru_cache
def emergency_keywords() -> dict:
    return _load("emergency_keywords.json")


@lru_cache
def emergency_contacts() -> list[dict]:
    return _load("emergency_contacts.json")


def haversine_m(lat1, lng1, lat2, lng2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


BBOX = (17.30, 78.29, 17.56, 78.60)


def ward_for_point(lat: float, lng: float) -> dict | None:
    """Nearest-centroid lookup == membership in the Voronoi cell of that centroid
    (the demo ward polygons are Voronoi cells of these centroids)."""
    if not (BBOX[0] <= lat <= BBOX[2] and BBOX[1] <= lng <= BBOX[3]):
        return None
    return min(wards(), key=lambda w: haversine_m(lat, lng, w["lat"], w["lng"]))


def is_whole_word(text: str, start: int, end: int) -> bool:
    is_word = lambda ch: unicodedata.category(ch)[0] in "LM"
    return not (start > 0 and is_word(text[start - 1])) and not (end < len(text) and is_word(text[end]))


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").replace("‌", "").replace("‍", "").lower()


@lru_cache
def _ward_aliases() -> list[tuple[str, dict]]:
    names = _load("geo/locality_aliases.json")
    return [(_fold(a), w) for w in wards() for a in names.get(w["name"], [])]


def _alias_in(text: str, alias: str) -> bool:
    if re.search(r"[ఀ-౿]", alias):     # Telugu suffixes attach to the name: మియాపూర్లో
        return alias in text
    return any(is_whole_word(text, m.start(), m.end()) for m in re.finditer(re.escape(alias), text))


# Spelling-tolerant fallback: compare consonant skeletons. Speech recognition and people split or re-spell names
# ("चार मिनार", "चारमिनार", "Char Minar", "Kukatpalli"), so spaces, vowel signs, nukta, anusvara, virama,
# Latin vowels and doubled letters are ignored. Only skeletons of 4+ letters are used, to avoid chance matches.
_SKEL_DROP = re.compile(r"[\s\-'’.ऀ-ःऺ-ॏ॑-ॗॢॣ"     # Devanagari signs
                        r"ఀ-ః఼-ౖౢౣ"                          # Telugu signs
                        r"ً-ٰٟۖ-ۭ"                                # Arabic-script marks
                        r"aeiouy]")
_SKEL_SAME = str.maketrans({"ा": "", "ी": "", "ِ": "", "ٰ": "",                              # long/short vowel letters
                            "ی": "", "ے": "", "و": "", "ا": "", "آ": "ا",                    # Urdu matres lectionis
                            "w": "v", "z": "j", "q": "k", "c": "k"})
SKEL_MIN = 4


def _skeleton(text: str) -> str:
    s = _SKEL_DROP.sub("", _fold(text)).translate(_SKEL_SAME)
    return re.sub(r"(.)\1+", r"\1", s)


@lru_cache
def _ward_skeletons() -> list[tuple[str, dict]]:
    out = [(_skeleton(w["name"]), w) for w in wards()] + [(_skeleton(a), w) for a, w in _ward_aliases()]
    return [(s, w) for s, w in out if len(s) >= SKEL_MIN]


def ward_by_mention(text: str) -> dict | None:
    t = (text or "").lower()
    best = None
    for w in wards():
        if w["name"].lower() in t:
            if best is None or len(w["name"]) > len(best["name"]):
                best = w
    if best:
        return best
    folded = _fold(text)
    hits = [(a, w) for a, w in _ward_aliases() if _alias_in(folded, a)]
    if hits:
        return max(hits, key=lambda h: len(h[0]))[1]
    # whole words only: 1-3 consecutive words must spell the name ("चार मिनार" = Charminar, but "complaint" is
    # not Kompally); Telugu attaches suffixes to names (మియాపూర్లో), so there a word group may start with it.
    words = re.findall(r"[^\s,.;:!?।۔()\"']+", _fold(text))
    groups = [(_skeleton("".join(words[i:i + n])), bool(re.search(r"[ఀ-౿]", words[i])))
              for n in (1, 2, 3) for i in range(len(words) - n + 1)]
    hits = [(s, w) for s, w in _ward_skeletons()
            for g, telugu in groups if g == s or (telugu and g.startswith(s))]
    return max(hits, key=lambda h: len(h[0]))[1] if hits else None


def wards_geojson() -> dict:
    """Voronoi polygons clipped to the demo bounding box (scipy if present, else centroid points)."""
    feats = []
    try:
        import numpy as np
        from scipy.spatial import Voronoi
        pts = np.array([[w["lng"], w["lat"]] for w in wards()])
        far = [[BBOX[1] - 5, BBOX[0] - 5], [BBOX[3] + 5, BBOX[0] - 5], [BBOX[1] - 5, BBOX[2] + 5], [BBOX[3] + 5, BBOX[2] + 5]]
        vor = Voronoi(np.vstack([pts, far]))
        for i, w in enumerate(wards()):
            region = vor.regions[vor.point_region[i]]
            poly = [list(vor.vertices[j]) for j in region if j != -1]
            poly = _clip_box(poly)
            if poly:
                poly.append(poly[0])
                feats.append({"type": "Feature", "properties": {"id": w["id"], "name": w["name"], "zone": w["zone"],
                              "note": "Approximate demo boundaries"},
                              "geometry": {"type": "Polygon", "coordinates": [poly]}})
    except Exception:
        feats = [{"type": "Feature", "properties": {"id": w["id"], "name": w["name"], "zone": w["zone"],
                  "note": "Approximate demo boundaries"},
                  "geometry": {"type": "Point", "coordinates": [w["lng"], w["lat"]]}} for w in wards()]
    return {"type": "FeatureCollection", "features": feats}


def _clip_box(poly):
    """Sutherland–Hodgman clip of a convex polygon to the bbox (lng/lat)."""
    import math as _m
    if len(poly) < 3:
        return poly
    cx = sum(p[0] for p in poly) / len(poly)
    cy = sum(p[1] for p in poly) / len(poly)
    poly = sorted(poly, key=lambda p: _m.atan2(p[1] - cy, p[0] - cx))
    lo_x, lo_y, hi_x, hi_y = BBOX[1], BBOX[0], BBOX[3], BBOX[2]
    edges = [(lambda p: p[0] >= lo_x, lambda a, b: _ix(a, b, 0, lo_x)),
             (lambda p: p[0] <= hi_x, lambda a, b: _ix(a, b, 0, hi_x)),
             (lambda p: p[1] >= lo_y, lambda a, b: _ix(a, b, 1, lo_y)),
             (lambda p: p[1] <= hi_y, lambda a, b: _ix(a, b, 1, hi_y))]
    out = poly
    for inside, inter in edges:
        inp, out = out, []
        for i, cur in enumerate(inp):
            prev = inp[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(inter(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(inter(prev, cur))
    return [[round(x, 6), round(y, 6)] for x, y in out]


def _ix(a, b, axis, val):
    t = (val - a[axis]) / ((b[axis] - a[axis]) or 1e-12)
    return [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]
