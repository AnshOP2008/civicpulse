"""Turns climate risks into inbox notifications (deduplicated, so a repeat run never spams).

- Flood model: a district at high risk (≥ 0.60) notifies every citizen; medium risk (at or above the per-horizon warning threshold in decision_rules.json) notifies citizens whose
  home is within 100 km of the district.
- Forecast warnings at each citizen's home (default Hyderabad): poor air (US AQI > 150 in the next 24 h),
  thunderstorm, heavy rain, gale-force gusts, very hot day, IMD heatwave / severe heatwave. At most one per kind per day.
- Heavy rain expected (≥ 64.5 mm/day today or tomorrow, or an intense hour): one pre-emptive "report blocked
  drains" nudge per citizen per rain event, and a waterlogging warning to citizens whose saved home is within
  2 km of a high/medium waterlogging-risk locality (one per locality per event).
- Official NDMA Sachet alerts that are active and relevant to the home location (one per alert id)."""
import logging
import math
from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Profile
from ..pipeline.workflow import notify_text
from . import flood, service, waterlogging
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
    try:
        spots = waterlogging.hotspots(db)
    except Exception:
        log.exception("waterlogging index unavailable")
        spots = None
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
        outlook = summary.get("rain_outlook") or waterlogging.outlook_from_summary(summary)
        if outlook.get("heavy_rain_expected"):
            for kind, n in rain_alerts(db, people, outlook["event"], spots).items():
                sent[kind] += n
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
    try:
        if n := crew_prealert(db):
            sent["crew_prealert"] += n
    except Exception:
        log.exception("rain pre-alert for officers failed")
    return dict(sent)


def crew_prealert(db: Session) -> int:
    """Rain forecast: tell drainage and sanitation officers which localities to clear first (once per rain day)."""
    from . import prealert
    r = prealert.ranking(db)
    if not r["active"]:
        return 0
    top = r["localities"][:3]
    when, mm = r["forecast"].get("date"), r["forecast"].get("rain_mm")
    names = ", ".join(x["name"] for x in top)
    officers = db.execute(select(Profile).where(Profile.role == "officer", Profile.is_active.is_(True),
                                                Profile.department_id.in_(("drainage", "sanitation")))).scalars().all()
    n = 0
    for o in officers:
        if notify_text(db, o.id, "climate",
                       {"en": f"Rain pre-alert for {when}: clear drains first at {top[0]['name']}",
                        "hi": f"{when} के लिए बारिश पूर्व-चेतावनी: पहले {top[0]['name']} में नालियाँ साफ़ करें"},
                       {"en": f"About {mm:.0f} mm of rain is forecast. Start with: {names}. Full list on the Command Center.",
                        "hi": f"लगभग {mm:.0f} mm बारिश का पूर्वानुमान है। शुरुआत करें: {names}। पूरी सूची कमांड सेंटर पर।"},
                       o.preferred_language, link="/gov/command", dedupe_key=f"crew-prealert:{when}"):
            n += 1
    return n


def rain_alerts(db: Session, people: list[Profile], ev: dict, spots: dict | None) -> dict:
    """Pre-emptive nudge + hotspot warning for one heavy-rain event (deduplicated per event date)."""
    sent = defaultdict(int)
    mm = f"{ev['rain_mm']:.0f} mm" if ev.get("rain_mm") is not None else ""
    when = ev["date"]
    for p in people:
        if notify_text(db, p.id, "climate",
                       {"en": "Rain expected — report blocked drains now", "hi": "बारिश की संभावना — बंद नालियों की शिकायत अभी करें"},
                       {"en": f"Heavy rain is forecast for {when}{' (' + mm + ')' if mm else ''}. Blocked drains, open manholes "
                              "and broken culverts near you? Report them now so they can be cleared before the rain.",
                        "hi": f"{when} को भारी बारिश का पूर्वानुमान है{' (' + mm + ')' if mm else ''}। आपके पास बंद नालियाँ, खुले मैनहोल "
                              "या टूटी पुलिया हैं? अभी शिकायत करें ताकि बारिश से पहले सफ़ाई हो सके।"},
                       p.preferred_language, link="/app/report", dedupe_key=f"rain-nudge:{when}"):
            sent["rain_nudge"] += 1
        if spots is None or p.home_lat is None:
            continue
        near = waterlogging.nearest_hotspot(spots, p.home_lat, p.home_lng)
        if not near:
            continue
        level = ("high", "उच्च") if near["level"] == "high" else ("medium", "मध्यम")
        if notify_text(db, p.id, "climate",
                       {"en": f"Waterlogging risk near {near['name']} on {when}",
                        "hi": f"{when} को {near['name']} के पास जलभराव का जोखिम"},
                       {"en": f"Heavy rain is forecast and your home is {near['distance_km']} km from {near['name']}, a "
                              f"{level[0]}-risk locality on our waterlogging risk index (terrain, past reports and the GHMC "
                              "list; not a prediction). Avoid underpasses and flooded roads; keep drains clear.",
                        "hi": f"भारी बारिश का पूर्वानुमान है और आपका घर {near['name']} से {near['distance_km']} km दूर है, जो हमारे "
                              f"जलभराव जोखिम सूचकांक में {level[1]} जोखिम वाला इलाका है (ज़मीन की बनावट, पुरानी शिकायतें और GHMC "
                              "सूची; यह भविष्यवाणी नहीं है)। अंडरपास और पानी भरी सड़कों से बचें; नालियाँ साफ़ रखें।"},
                       p.preferred_language, link="/app/climate#waterlogging", dedupe_key=f"wlog:{near['id']}:{when}"):
            sent["waterlogging"] += 1
    return dict(sent)
