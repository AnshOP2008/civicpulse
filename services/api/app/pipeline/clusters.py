"""Location/time clusters of complaints about the same problem ("N people reported this").

A cluster is a group of complaints in the SAME department category whose locations lie within RADIUS_M of the
cluster's first complaint and that were filed within WINDOW_DAYS after it. Rejected complaints
never join. Complaints already linked to an Incident (support or officer merge) always sit in that incident's cluster.

Why these values (see docs/DECISIONS.md): text-based duplicate search (duplicates.py) looks 500 m / 30 days but needs
similar wording. Without the text signal we stay tighter: 200 m is about one city block / one street stretch in the
demo wards, so two potholes a few houses apart group while different streets do not; 14 days matches how long a
civic fault usually stays open before it is fixed or re-reported as new.

Nothing here changes the schema: clusters are computed on the fly from existing columns (category, lat/lng,
created_at, incident_id, support_count). Counting follows the existing incident rule: people = sum of support_count
over members that are not "merged" (a merge already adds the merged complaint's count into its parent).
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import clock
from ..models import Grievance, Profile, Supporter
from ..refdata import haversine_m

RADIUS_M = 200
WINDOW_DAYS = 14
_DEG = RADIUS_M / 111_000     # bbox prefilter in degrees (lat); lng gets a 1.1x margin at Hyderabad's latitude


def _greedy(rows: list[Grievance]) -> list[list[Grievance]]:
    """Deterministic grouping: oldest first; a complaint joins the first cluster whose primary is close enough in
    space and time (or shares its incident), otherwise it starts a new cluster."""
    out: list[list[Grievance]] = []
    by_incident: dict[str, list[Grievance]] = {}
    window = timedelta(days=WINDOW_DAYS)
    for g in sorted(rows, key=lambda x: (x.created_at, x.id)):
        if g.incident_id and g.incident_id in by_incident:
            by_incident[g.incident_id].append(g)
            continue
        home = None
        for c in out:
            p = c[0]
            if p.category != g.category or g.created_at - p.created_at > window:
                continue
            if haversine_m(p.lat, p.lng, g.lat, g.lng) <= RADIUS_M:
                home = c
                break
        if home is None:
            home = [g]
            out.append(home)
        else:
            home.append(g)
        if g.incident_id:
            by_incident.setdefault(g.incident_id, home)
    return [_primary_first(c) for c in out]


def _primary_first(c: list[Grievance]) -> list[Grievance]:
    """The primary is the oldest member that was not merged away (a merge keeps the parent, not the oldest)."""
    p = next((m for m in c if m.status != "merged"), c[0])
    return [p] + [m for m in c if m is not p]


def people(members: list[Grievance]) -> int:
    return sum(m.support_count or 1 for m in members if m.status != "merged") or len(members)


def _candidates(db: Session, g: Grievance) -> list[Grievance]:
    w = timedelta(days=WINDOW_DAYS * 2)
    q = select(Grievance).where(Grievance.category == g.category, Grievance.status != "rejected", Grievance.lat.is_not(None),
                                Grievance.created_at >= g.created_at - w, Grievance.created_at <= g.created_at + w,
                                Grievance.lat.between(g.lat - 2 * _DEG, g.lat + 2 * _DEG),
                                Grievance.lng.between(g.lng - 2.2 * _DEG, g.lng + 2.2 * _DEG))
    rows = {x.id: x for x in db.execute(q).scalars()}
    if g.incident_id:      # incident members can sit outside the neighbourhood box
        rows.update({x.id: x for x in db.execute(select(Grievance).where(Grievance.incident_id == g.incident_id)).scalars()})
    rows[g.id] = g
    return list(rows.values())


def cluster_of(db: Session, g: Grievance) -> list[Grievance]:
    """Members of g's cluster, primary first. A complaint without a location is its own cluster."""
    if g.lat is None or g.lng is None or g.status == "rejected":
        return [g]
    for c in _greedy(_candidates(db, g)):
        if any(m.id == g.id for m in c):
            return c
    return [g]


def summary(db: Session, g: Grievance, *, with_ids: bool) -> dict:
    c = cluster_of(db, g)
    out = {"grievance_id": g.id, "people": people(c), "complaints": len(c), "is_primary": c[0].id == g.id,
           "radius_m": RADIUS_M, "window_days": WINDOW_DAYS}
    if with_ids:
        out.update(primary_id=c[0].id, member_ids=[m.id for m in c])
    return out


def clusters(db: Session, *, category: str | None = None, ward_ids: list | None = None, days: int = 30,
             min_complaints: int = 2) -> list[dict]:
    """Officer view: one row per cluster with >= min_complaints complaints created in the last `days`."""
    q = select(Grievance).where(Grievance.status != "rejected", Grievance.lat.is_not(None),
                                Grievance.created_at >= clock.now() - timedelta(days=days))
    if category:
        q = q.where(Grievance.category == category)
    rows = list(db.execute(q).scalars())
    out = []
    for c in _greedy(rows):
        if len(c) < min_complaints:
            continue
        p = c[0]
        if ward_ids and p.ward_id not in ward_ids:
            continue
        open_ids = [m.id for m in c if m.status not in ("merged", "closed", "resolved_pending_verification")]
        out.append({"primary_id": p.id, "category": p.category, "ward_id": p.ward_id or "",
                    "title": {**(p.title or {}), "lang": p.language},
                    "centroid": {"lat": sum(m.lat for m in c) / len(c), "lng": sum(m.lng for m in c) / len(c)},
                    "people": people(c), "complaints": len(c), "member_ids": [m.id for m in c],
                    "unmerged_ids": [m.id for m in c[1:] if m.status != "merged" and m.id in open_ids],
                    "status": p.status, "incident_id": p.incident_id,
                    "first_at": clock.iso(min(m.created_at for m in c)), "last_at": clock.iso(max(m.created_at for m in c))})
    out.sort(key=lambda x: (-x["people"], x["primary_id"]))
    return out


def _supporter_ids(db: Session, gids: list[str]) -> set[str]:
    keys = db.execute(select(Supporter.user_key).where(Supporter.grievance_id.in_(gids))).scalars().all()
    ids = {k for k in keys if k and ":" not in k}          # guests are stored as "ip:..." / "session:..."
    if not ids:
        return set()
    return set(db.execute(select(Profile.id).where(Profile.id.in_(ids))).scalars())


TITLE = {"en": "An issue you reported was marked fixed", "hi": "आपकी बताई गई समस्या को ठीक बताया गया है"}


def notify_resolved(db: Session, g: Grievance) -> int:
    """Called when an officer submits a resolution for g. If g is its cluster's primary, every other member's citizen
    and every signed-in "+1 / me too" supporter of the cluster gets one notification (deduplicated per resolution).
    g's own citizen already gets the verification request. Merged members are skipped here: their incident fan-out
    (workflow.sync_incident) tells them when the whole incident is resolved."""
    from .workflow import notify_text
    c = cluster_of(db, g)
    members = c if c[0].id == g.id else [g]          # a non-primary member only reaches its own supporters
    recipients: dict[str, str] = {}
    for m in members:
        if m.id != g.id and m.citizen_id and m.status != "merged":
            recipients.setdefault(m.citizen_id, m.id)
    for uid in _supporter_ids(db, [m.id for m in members]):
        recipients.setdefault(uid, g.id)
    recipients.pop(g.citizen_id, None)
    n = 0
    for uid, gid in recipients.items():
        p = db.get(Profile, uid)
        body = {"en": f"The officer marked {g.id} as fixed. {people(c)} people reported this problem.",
                "hi": f"अधिकारी ने {g.id} को ठीक किया हुआ बताया है। {people(c)} लोगों ने यह समस्या बताई थी।"}
        if notify_text(db, uid, "community_update", TITLE, body, (p.preferred_language if p else None) or "en",
                       link=f"/app/complaints/{gid}", dedupe_key=f"cluster_resolved:{g.id}:{g.reopen_count}"):
            n += 1
    return n
