"""Heatwave check on the daily forecast, using the IMD criteria for plains stations:

- heatwave:        max >= 40 °C and departure from normal >= 4.5 °C, or max >= 45 °C
- severe heatwave: max >= 40 °C and departure >= 6.5 °C, or max >= 47 °C

Normals: daily mean max temperature for Hyderabad, ERA5 2015–2021, 15-day window
(data/climate/hyd_tmax_normals.json, built by ml/waterlogging/build_heat_normals.py). They are only used within
NORMALS_RADIUS_KM of Hyderabad. IMD declares a heatwave from station observations over two consecutive days;
this is a forecast-based check, not an IMD declaration."""
import json
import math
import threading

from ..core.config import DATA_DIR

HEAT_MIN_C, HEAT_DEP_C, HEAT_ABS_C = 40.0, 4.5, 45.0
SEVERE_DEP_C, SEVERE_ABS_C = 6.5, 47.0
NORMALS_RADIUS_KM = 60
CENTRE = (17.385, 78.4867)
_normals: dict | None = None
_lock = threading.Lock()

SAFETY = {
    "en": ["Drink water often, even if you are not thirsty; carry water when you go out.",
           "Avoid going out in the sun between 12 noon and 4 pm; rest in shade.",
           "Wear light, loose cotton clothes and cover your head.",
           "Check on older people, young children and anyone who is ill or lives alone.",
           "Never leave children or pets in a parked vehicle.",
           "Dizziness, confusion, very hot dry skin or fainting can be heat stroke: get medical help immediately."],
    "hi": ["प्यास न लगे तब भी बार-बार पानी पिएँ; बाहर जाते समय पानी साथ रखें।",
           "दोपहर 12 से 4 बजे तक धूप में निकलने से बचें; छाया में आराम करें।",
           "हल्के, ढीले सूती कपड़े पहनें और सिर ढककर रखें।",
           "बुज़ुर्गों, छोटे बच्चों, बीमार और अकेले रहने वाले लोगों का हाल पूछते रहें।",
           "खड़ी गाड़ी में बच्चों या पालतू जानवरों को कभी न छोड़ें।",
           "चक्कर, उलझन, बहुत गर्म सूखी त्वचा या बेहोशी लू लगने के लक्षण हो सकते हैं: तुरंत डॉक्टर की मदद लें।"],
}
LEVEL_TEXT = {"heatwave": {"en": "Heatwave", "hi": "लू (हीटवेव)"},
              "severe": {"en": "Severe heatwave", "hi": "भीषण लू (गंभीर हीटवेव)"}}


def normals() -> dict:
    global _normals
    with _lock:
        if _normals is None:
            _normals = json.loads((DATA_DIR / "climate" / "hyd_tmax_normals.json").read_text(encoding="utf-8"))
    return _normals


def normal_for(day: str) -> float | None:
    return normals()["normal_tmax_c"].get("02-28" if day[5:10] == "02-29" else day[5:10])


def classify(t_max: float | None, normal: float | None) -> str | None:
    """'severe', 'heatwave' or None. Departure-based rules need the 40 °C floor (IMD plains)."""
    if t_max is None:
        return None
    dep = None if normal is None else t_max - normal
    if t_max >= SEVERE_ABS_C or (t_max >= HEAT_MIN_C and dep is not None and dep >= SEVERE_DEP_C):
        return "severe"
    if t_max >= HEAT_ABS_C or (t_max >= HEAT_MIN_C and dep is not None and dep >= HEAT_DEP_C):
        return "heatwave"
    return None


def _km(lat, lng, b_lat, b_lng) -> float:
    return math.hypot((lat - b_lat) * 111.0, (lng - b_lng) * 111.0 * math.cos(math.radians(lat)))


def assess(daily: list[dict], lat: float, lng: float) -> dict:
    """Heat outlook for the forecast days ({date, t_max} rows)."""
    near = _km(lat, lng, *CENTRE) <= NORMALS_RADIUS_KM
    days = []
    for d in daily:
        normal = normal_for(d["date"]) if near else None
        t = d.get("t_max")
        level = classify(t, normal)
        days.append({"date": d["date"], "t_max": t, "normal": normal,
                     "departure": None if (t is None or normal is None) else round(t - normal, 1), "level": level})
    worst = "severe" if any(x["level"] == "severe" for x in days) else "heatwave" if any(x["level"] for x in days) else None
    return {"available": True, "level": worst, "level_label": LEVEL_TEXT.get(worst), "days": days,
            "normals_apply": near, "safety": SAFETY,
            "criteria": "IMD plains: heatwave if max ≥ 40 °C and ≥ 4.5 °C above normal, or max ≥ 45 °C; severe if "
                        "≥ 6.5 °C above normal (max ≥ 40 °C), or max ≥ 47 °C.",
            "normals_basis": "Normal = ERA5 2015–2021 mean daily max for Hyderabad (15-day window). "
                             + ("" if near else "Not applied here: this location is too far from Hyderabad, so only the "
                                               "absolute 45 °C / 47 °C rules are checked. ")
                             + "Forecast-based check, not an IMD declaration."}


def warnings(heat: dict) -> list[dict]:
    out = []
    for d in heat["days"][:3]:
        if not d["level"]:
            continue
        lab = LEVEL_TEXT[d["level"]]
        dep = f" ({d['departure']:+.1f} °C vs normal)" if d["departure"] is not None else ""
        dep_hi = f" (सामान्य से {d['departure']:+.1f} °C)" if d["departure"] is not None else ""
        out.append({"kind": "heatwave", "severity": "high" if d["level"] == "severe" else "medium", "date": d["date"],
                    "value": d["t_max"], "level": d["level"],
                    "title": {"en": f"{lab['en']} forecast on {d['date']}: max {d['t_max']:.0f} °C{dep}",
                              "hi": f"{d['date']} को {lab['hi']} का पूर्वानुमान: अधिकतम {d['t_max']:.0f} °C{dep_hi}"},
                    "detail": {"en": " ".join(SAFETY["en"][:3]), "hi": " ".join(SAFETY["hi"][:3])},
                    "basis": "IMD heatwave criteria applied to the provider forecast"})
    return out
