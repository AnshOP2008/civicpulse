"""Citizen map (complaints + feed posts + ward shading), complaint clusters and the ward/department scorecard.

Privacy on the map follows /public/map and /public/nearby: private complaints are never listed, no reporter names or
descriptions, only the masked title; complaint locations are shifted by a stable, secret-keyed offset of up to ~75 m
(the same size as /public/map's jitter). Feed posts are already public with their location; they are rounded to
4 decimals (~11 m) and shown without the author name."""
import hashlib
import time
from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import clock
from ..core.db import get_db
from ..core.errors import err
from ..core.ratelimit import limiter
from ..core.security import User, app_secret, current_user, require
from ..models import Grievance, Post
from ..pipeline import clusters, scorecard
from ..pipeline.workflow import in_scope
from ..refdata import wards

router = APIRouter()

JITTER_DEG = 0.00068           # ~75 m, as in analytics.map_points(public=True)
MAP_MAX_COMPLAINTS = 1500
MAP_MAX_POSTS = 500
STATUS_GROUPS = {
    "open": ("registered", "needs_review", "assigned", "reopened"),
    "in_progress": ("in_progress",),
    "resolved": ("resolved_pending_verification", "closed"),
}
POST_GROUP = {"open": "open", "in_progress": "in_progress", "solved": "resolved"}
_cache: dict[str, tuple[float, object]] = {}


def _cached(key: str, ttl: float, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    return val


def jitter(gid: str) -> tuple[float, float]:
    """Stable per-complaint offset; keyed with the app secret so the true point can't be recomputed from the id."""
    h = hashlib.sha256(f"map-jitter:{gid}:{app_secret()}".encode()).digest()
    a = int.from_bytes(h[:4], "big") / 0xFFFFFFFF * 2 - 1
    b = int.from_bytes(h[4:8], "big") / 0xFFFFFFFF * 2 - 1
    return a * JITTER_DEG, b * JITTER_DEG


def _group_of(status: str) -> str | None:
    return next((k for k, v in STATUS_GROUPS.items() if status in v), None)


def build_map(db: Session, category: str | None, status: str | None, days: int) -> dict:
    since = clock.now() - timedelta(days=days)
    q = select(Grievance).where(Grievance.is_private.is_(False), Grievance.lat.is_not(None), Grievance.created_at >= since,
                                Grievance.status.not_in(["merged", "rejected"]))
    if category:
        q = q.where(Grievance.category == category)
    if status:
        q = q.where(Grievance.status.in_(STATUS_GROUPS[status]))
    rows = list(db.execute(q.order_by(Grievance.created_at.desc())).scalars())
    per_ward_open, per_ward_all = Counter(), Counter()
    items = []
    for g in rows:
        if g.ward_id:
            per_ward_all[g.ward_id] += 1
            per_ward_open[g.ward_id] += _group_of(g.status) in ("open", "in_progress")
        if len(items) < MAP_MAX_COMPLAINTS:
            dlat, dlng = jitter(g.id)
            items.append({"kind": "complaint", "id": g.id, "lat": round(g.lat + dlat, 5), "lng": round(g.lng + dlng, 5),
                          "category": g.category, "status": g.status, "status_group": _group_of(g.status),
                          "title": {**(g.title or {}), "lang": g.language}, "people": g.support_count or 1,
                          "ward_id": g.ward_id, "created_at": clock.iso(g.created_at)})
    pq = select(Post).where(Post.hidden.is_(False), Post.lat.is_not(None), Post.created_at >= since)
    if category:
        pq = pq.where(Post.category == category)
    if status:
        pq = pq.where(Post.status.in_([k for k, v in POST_GROUP.items() if v == status]))
    for p in db.execute(pq.order_by(Post.created_at.desc()).limit(MAP_MAX_POSTS)).scalars():
        items.append({"kind": "post", "id": p.id, "lat": round(p.lat, 4), "lng": round(p.lng, 4), "category": p.category,
                      "status": p.status, "status_group": POST_GROUP.get(p.status, "open"), "post_kind": p.kind,
                      "text": p.text[:140], "language": p.language, "place": p.place, "likes": p.like_count,
                      "comments": p.comment_count, "created_at": clock.iso(p.created_at)})
    ward_rows = [{"ward_id": w["id"], "name": w["name"], "zone": w["zone"], "count": per_ward_all.get(w["id"], 0),
                  "open": per_ward_open.get(w["id"], 0)} for w in wards()]
    return {"days": days, "category": category, "status": status, "items": items, "wards": ward_rows,
            "complaints_total": len(rows), "truncated": len(rows) > MAP_MAX_COMPLAINTS,
            "jitter_m": 75, "generated_at": clock.iso(clock.now())}


@router.get("/public/civic-map")
@limiter.limit("120/minute")
def civic_map(request: Request, category: str | None = None, status: str | None = None, days: int = 90,
              db: Session = Depends(get_db)):
    if status in ("", "all"):
        status = None
    if status and status not in STATUS_GROUPS:
        raise err(422, "bad_status", "status must be open, in_progress, resolved or all.")
    days = max(1, min(days, 365))
    return _cached(f"cmap:{category}:{status}:{days}", 30, lambda: build_map(db, category or None, status, days))


@router.get("/public/scorecard")
@limiter.limit("120/minute")
def public_scorecard(request: Request, days: int = 30, by: str = "ward", ward: str | None = None,
                     department: str | None = None, db: Session = Depends(get_db)):
    if days not in scorecard.WINDOWS:
        raise err(422, "bad_days", "days must be 30, 90 or 365.")
    if by not in ("ward", "department"):
        raise err(422, "bad_group", "by must be ward or department.")
    return _cached(f"score:{days}:{by}:{ward}:{department}", 60,
                   lambda: scorecard.compute(db, days, by, ward or None, department or None))


@router.get("/public/scorecard/wards/{ward_id}")
@limiter.limit("120/minute")
def public_ward_scorecard(request: Request, ward_id: str, days: int = 365, db: Session = Depends(get_db)):
    """One ward in detail: its (made-up) councillor, score and score parts, month-by-month filed vs fixed."""
    if days not in scorecard.WINDOWS:
        raise err(422, "bad_days", "days must be 30, 90 or 365.")
    out = _cached(f"scoreward:{ward_id}:{days}", 60, lambda: scorecard.ward_detail(db, ward_id, days))
    if out is None:
        raise err(404, "ward_not_found", "No such ward.")
    return out


@router.get("/grievances/{gid}/cluster")
def grievance_cluster(gid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """'N people reported this'. Counts are public for public complaints; member ids only for the owner and
    in-scope government users."""
    g = db.get(Grievance, gid)
    owner = bool(g and user.authenticated and g.citizen_id == user.id)
    gov = bool(g and user.is_gov and in_scope(user, g))
    if not g or (g.is_private and not (owner or gov)):
        raise err(404, "not_found", "Grievance not found.")
    return clusters.summary(db, g, with_ids=gov)


@router.get("/officer/clusters")
def officer_clusters(days: int = 30, category: str | None = None, db: Session = Depends(get_db),
                     user: User = Depends(require("officer"))):
    """Location/time clusters (same category, <= 200 m from the primary, filed within 14 days of it), same scope as
    the officer inbox: an officer sees their department in their wards."""
    days = max(1, min(days, 90))
    if user.role == "officer":
        return clusters.clusters(db, category=user.department_id, ward_ids=user.ward_ids or None, days=days)
    return clusters.clusters(db, category=category or None, days=days)
