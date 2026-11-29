"""Official NDMA Sachet CAP alerts, checked against a location. Read-only: the app never issues official warnings."""
from . import alert_context, official_alerts
from .providers import cached

REGION_WORDS = ("telangana", "hyderabad", "rangareddy", "medchal", "sangareddy")


def official_for(lat: float, lng: float) -> dict:
    report = cached(("sachet",), 900, lambda: official_alerts.official_alerts(limit=12))
    out = alert_context.annotate(report, lat, lng)
    for a in out.get("alerts", []):
        areas = " ".join(a.get("areas", [])).lower()
        a["relevant"] = a.get("location_match") == "inside-published-geometry" or any(w in areas for w in REGION_WORDS)
        a["active"] = a.get("validity") in ("within-validity-period", "validity-unknown") and not a.get("superseded_by") \
            and a.get("message_type") != "Cancel"
    out["alerts"].sort(key=lambda a: a.get("issued_at") or "", reverse=True)          # newest first ...
    out["alerts"].sort(key=lambda a: (not a["relevant"], not a["active"]))          # ... relevant and active on top
    return out
