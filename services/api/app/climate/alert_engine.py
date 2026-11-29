"""Turns climate risks into inbox notifications (deduplicated, so a repeat run never spams).

- Flood model: a district at high risk (≥ 0.60) notifies every citizen; medium risk (≥ 0.30) notifies citizens whose
  home is within 100 km of the district.
- Forecast warnings at each citizen's home (default Hyderabad): poor air (US AQI > 150 in the next 24 h),
  thunderstorm, heavy rain, gale-force gusts, very hot day. At most one per kind per day.
- Official NDMA Sachet alerts that are active and relevant to the home location (one per alert id)."""
import logging
import math
from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Profile
from ..pipeline.workflow import notify_text
from . import flood, service
from .official import official_for

log = logging.getLogger("app.alerts")
NEAR_KM = 100


def _km(a_lat, a_lng, b_lat, b_lng) -> float:
    r = math.radians
    h = math.sin(r(b_lat - a_lat) / 2) ** 2 + math.cos(r(a_lat)) * math.cos(r(b_lat)) * math.sin(r(b_lng - a_lng) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _home(p: Profile) -> tuple[float, float]:
    if p.home_lat is not None:
        return p.home_lat, p.home_lng
    return service.HYDERABAD["lat"], service.HYDERABAD["lng"]


def run(db: Session) -> dict:
    citizens = db.execute(select(Profile).where(Profile.role == "citizen", Profile.is_active.is_(True))).scalars().all()
    today = datetime.now().date().isoformat()
    sent = defaultdict(int)

    # 1. Flood model
    fc = flood.forecast_all()
    for d in fc["districts"]:
        if not d.get("available"):
            continue
        h72 = d["horizons"]["72h"]
        if h72["risk"] == "low":
            continue
        why = ", ".join(f["label"]["en"].lower() for f in h72["factors"][:2])
        why_hi = ", ".join(f["label"]["hi"] for f in h72["factors"][:2])
        pct = round(h72["probability"] * 100)
        for p in citizens:
            near = _km(*_home(p), d["lat"], d["lng"]) <= NEAR_KM
            if h72["risk"] == "medium" and not near:
                continue
            level = ("High", "उच्च") if h72["risk"] == "high" else ("Medium", "मध्यम")
            if notify_text(db, p.id, "climate",
                           {"en": f"{level[0]} flood risk: {d['name']['en']}", "hi": f"{level[1]} बाढ़ जोखिम: {d['name']['hi']}"},
                           {"en": f"Our flood model gives a {pct}% chance of high river flow within 72 hours. Main factors: {why}. "
                                  "Follow official advice.",
                            "hi": f"हमारे बाढ़ मॉडल के अनुसार 72 घंटों में नदी के तेज़ बहाव की संभावना {pct}% है। मुख्य कारण: {why_hi}। "
                                  "आधिकारिक सलाह का पालन करें।"},
                           p.preferred_language, link="/app/climate#floods", dedupe_key=f"flood:{d['id']}:{h72['risk']}:{today}"):
                sent["flood"] += 1

    # 2. Forecast warnings + official alerts, grouped by ~10 km home cell to limit provider calls
    cells: dict[tuple, list[Profile]] = defaultdict(list)
    for p in citizens:
        lat, lng = _home(p)
        cells[(round(lat, 1), round(lng, 1))].append(p)
    for (lat, lng), people in cells.items():
        try:
            summary = service.summarize(lat, lng)
        except Exception:
            log.exception("climate summary failed for a cell")
            continue
        for w in summary["warnings"]:
            for p in people:
                if notify_text(db, p.id, "climate", w["title"], w["detail"], p.preferred_language, link="/app/climate",
                               dedupe_key=f"wx:{w['kind']}:{w.get('date', today)}"):
                    sent[w["kind"]] += 1
        try:
            official = official_for(lat, lng)
        except Exception:
            log.exception("official alerts failed for a cell")
            continue
        for a in official.get("alerts", []):
            if not (a.get("relevant") and a.get("active")):
                continue
            title = {"en": f"Official alert: {a.get('event') or a.get('headline')}"}
            body = {"en": (a.get("headline") or a.get("description") or "")[:240] + " (NDMA Sachet)"}
            for p in people:
                if notify_text(db, p.id, "climate", title, body, p.preferred_language, link="/app/climate#official",
                               dedupe_key=f"sachet:{a.get('id')}"):
                    sent["official"] += 1
    return dict(sent)
