"""Rain pre-alert for officers: when rain is forecast for Hyderabad, which localities should crews clear first?

Each of the 30 waterlogging-index localities gets a priority from
  0.6 × its waterlogging risk score (climate/waterlogging.py: terrain, past heavy rain, the 2019 GHMC list, reports)
  0.4 × percentile rank of OPEN drainage/sanitation complaints within 1 km (blocked drains that are still blocked).
The pre-alert is "active" when the forecast for today or tomorrow reaches RAIN_DAY_MM (IMD "moderate" rain,
15.6 mm/day) or the heavy-rain trigger fires. Officers can always see the ranking ("if it rains, start here").
It is a ranking to plan work with, not a prediction of where water will stand."""
from datetime import datetime, timedelta, UTC

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Grievance
from ..pipeline.workflow import OPEN
from . import service, waterlogging

RAIN_DAY_MM = 15.6
OPEN_RADIUS_KM = 1.0
WEIGHTS = {"risk": 0.6, "open": 0.4}
OPEN_CATEGORIES = ("drainage", "sanitation")
TOP_N = 10

ACTION = {"en": "Clear drains and inlets at {name} before the rain; {n} open drainage complaint(s) within 1 km.",
          "hi": "बारिश से पहले {name} में नालियाँ और इनलेट साफ़ करें; 1 किमी के भीतर {n} खुली नाली शिकायत(ें)।",
          "te": "వర్షానికి ముందు {name} వద్ద కాలువలు, ఇన్లెట్లు శుభ్రం చేయండి; 1 కి.మీ. లోపల {n} తెరిచి ఉన్న డ్రైనేజీ ఫిర్యాదులు.",
          "ur": "بارش سے پہلے {name} میں نالیاں اور انلیٹ صاف کریں؛ 1 کلومیٹر کے اندر {n} کھلی نکاسی شکایات۔"}


def _forecast() -> dict:
    h = service.HYDERABAD
    s = service.summarize(h["lat"], h["lng"], h["label"])
    w = s.get("weather") or {}
    if not w.get("available"):
        return {"available": False}
    today = datetime.now(waterlogging.IST).date()
    days = {d["date"]: d.get("rain_mm") for d in w.get("daily", [])}
    nxt = [(k, days.get(k)) for k in (today.isoformat(), (today + timedelta(days=1)).isoformat())]
    wettest = max(nxt, key=lambda x: x[1] or 0)
    heavy = (s.get("rain_outlook") or {}).get("heavy_rain_expected", False)
    return {"available": True, "date": wettest[0], "rain_mm": wettest[1], "heavy": heavy,
            "active": heavy or (wettest[1] or 0) >= RAIN_DAY_MM}


def ranking(db: Session, forecast: dict | None = None) -> dict:
    fc = forecast if forecast is not None else _forecast()
    spots = waterlogging.hotspots(db)["localities"]
    since = datetime.now(UTC) - timedelta(days=365)
    open_pts = db.execute(select(Grievance.lat, Grievance.lng).where(
        Grievance.category.in_(OPEN_CATEGORIES), Grievance.status.in_(OPEN),
        Grievance.created_at >= since, Grievance.lat.is_not(None))).all()
    counts = [sum(1 for la, ln in open_pts if waterlogging.km(s["lat"], s["lng"], la, ln) <= OPEN_RADIUS_KM) for s in spots]
    ranks = waterlogging._pct_rank([float(c) for c in counts]) if any(counts) else [0.0] * len(spots)
    rows = []
    for s, c, r in zip(spots, counts, ranks, strict=False):
        score = WEIGHTS["risk"] * s["score"] + WEIGHTS["open"] * r
        rows.append({"id": s["id"], "name": s["name"], "zone": s["zone"], "lat": s["lat"], "lng": s["lng"],
                     "risk_level": s["level"], "risk_score": s["score"], "open_drainage_1km": c,
                     "priority": round(score, 3),
                     "action": {k: v.format(name=s["name"], n=c) for k, v in ACTION.items()}})
    rows.sort(key=lambda x: -x["priority"])
    return {"forecast": fc, "active": bool(fc.get("active")), "threshold_mm": RAIN_DAY_MM, "weights": WEIGHTS,
            "open_radius_km": OPEN_RADIUS_KM,
            "localities": rows[:TOP_N], "total_localities": len(rows),
            "basis": f"Priority = {WEIGHTS['risk']} × waterlogging risk score + {WEIGHTS['open']} × rank of open "
                     f"drainage/sanitation complaints within {OPEN_RADIUS_KM:.0f} km. A work-planning ranking, not a "
                     "prediction of flooding."}
