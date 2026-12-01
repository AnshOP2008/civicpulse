"""Open data: public complaints as CSV / GeoJSON, and a read-only Open311 GeoReport v2 API
(http://wiki.open311.org/GeoReport_v2) so existing city systems and 311 tools can read them.

Privacy: private complaints are never included; no names, phone numbers or the citizen's own words (only the
generated title); coordinates are rounded to 3 decimals (about 100 m). Creating requests through Open311 (POST) is
not offered: complaints are filed through the app, where the safety and duplicate checks run."""
import csv
import io
import json
from datetime import datetime, UTC

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..core.errors import err
from ..models import Grievance
from ..refdata import department, departments

router = APIRouter()
CLOSED = {"closed", "rejected", "merged", "resolved_pending_verification"}
MAX_ROWS = 5000


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat(timespec="seconds")


def _row(g: Grievance) -> dict:
    t = g.title or {}
    dep = department(g.category) or {}
    return {"id": g.id, "category": g.category, "department": (dep.get("name") or {}).get("en", g.category),
            "title": t.get("en") or t.get("original") or "", "status": g.status, "priority": g.priority,
            "ward": (g.location or {}).get("ward_name"), "zone": g.zone,
            "lat": round(g.lat, 3) if g.lat is not None else None, "lng": round(g.lng, 3) if g.lng is not None else None,
            "support_count": g.support_count, "created_at": _iso(g.created_at), "updated_at": _iso(g.updated_at),
            "sla_due_at": _iso(g.sla_due_at), "resolved_at": _iso(g.resolved_at), "closed_at": _iso(g.closed_at)}


def _public(db: Session, *, category: str | None = None, status: str | None = None, start: datetime | None = None,
            end: datetime | None = None, ids: list[str] | None = None, limit: int = MAX_ROWS) -> list[Grievance]:
    q = select(Grievance).where(Grievance.is_private.is_(False))
    if category:
        q = q.where(Grievance.category == category)
    if start:
        q = q.where(Grievance.created_at >= start)
    if end:
        q = q.where(Grievance.created_at <= end)
    if ids:
        q = q.where(Grievance.id.in_(ids))
    rows = db.execute(q.order_by(Grievance.created_at.desc()).limit(limit)).scalars().all()
    if status == "open":
        rows = [g for g in rows if g.status not in CLOSED]
    elif status == "closed":
        rows = [g for g in rows if g.status in CLOSED]
    return rows


@router.get("/open-data/complaints.csv")
def complaints_csv(db: Session = Depends(get_db)):
    rows = [_row(g) for g in _public(db)]
    buf = io.StringIO()
    cols = list(rows[0]) if rows else ["id"]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="civicpulse-complaints.csv"'})


@router.get("/open-data/complaints.geojson")
def complaints_geojson(db: Session = Depends(get_db)):
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lng"], r["lat"]]},
              "properties": {k: v for k, v in r.items() if k not in ("lat", "lng")}}
             for r in (_row(g) for g in _public(db)) if r["lat"] is not None]
    return Response(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False),
                    media_type="application/geo+json")


@router.get("/open-data/summary")
def summary(db: Session = Depends(get_db)):
    rows = _public(db)
    by = {}
    for g in rows:
        c = by.setdefault(g.category, {"total": 0, "open": 0, "closed": 0})
        c["total"] += 1
        c["closed" if g.status in CLOSED else "open"] += 1
    return {"total": len(rows), "by_category": by, "licence": "CC BY 4.0",
            "privacy": "Public complaints only; no names or contact details; locations rounded to ~100 m.",
            "formats": {"csv": "/api/v1/open-data/complaints.csv", "geojson": "/api/v1/open-data/complaints.geojson",
                        "open311": "/api/v1/open311/v2/discovery.json"}}


# ------------------------------------------------------------------ Open311 GeoReport v2 (read-only)
def _service(dep: dict) -> dict:
    return {"service_code": dep["id"], "service_name": dep["name"]["en"], "description": dep["name"]["en"],
            "metadata": False, "type": "realtime", "keywords": dep["id"], "group": "civic"}


def _request(g: Grievance) -> dict:
    r = _row(g)
    return {"service_request_id": g.id, "status": "closed" if g.status in CLOSED else "open", "status_notes": g.status,
            "service_name": r["department"], "service_code": g.category, "description": r["title"],
            "agency_responsible": r["department"], "service_notice": f"Due by {r['sla_due_at']}",
            "requested_datetime": r["created_at"], "updated_datetime": r["updated_at"], "expected_datetime": r["sla_due_at"],
            "address": r["ward"] or "", "address_id": None, "zipcode": None, "lat": r["lat"], "long": r["lng"],
            "media_url": None}


@router.get("/open311/v2/discovery.json")
def discovery():
    return {"changeset": "2026-12-01T00:00:00Z", "contact": "See the project README.", "key_service": "No key needed (read-only).",
            "endpoints": [{"specification": "http://wiki.open311.org/GeoReport_v2", "url": "/api/v1/open311/v2",
                           "changeset": "2026-12-01T00:00:00Z", "type": "production", "formats": ["application/json"]}]}


@router.get("/open311/v2/services.json")
def services():
    return [_service(d) for d in departments()]


@router.get("/open311/v2/services/{code}.json")
def service_definition(code: str):
    if not department(code):
        raise err(404, "not_found", "Unknown service_code.")
    return {"service_code": code, "attributes": []}


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise err(400, "bad_date", "Dates must be ISO 8601 (e.g. 2026-11-01T00:00:00Z).") from None


@router.get("/open311/v2/requests.json")
def requests_(service_request_id: str | None = None, service_code: str | None = None,
              status: str | None = Query(None, pattern="^(open|closed)$"), start_date: str | None = None,
              end_date: str | None = None, db: Session = Depends(get_db)):
    ids = [x.strip() for x in service_request_id.split(",")] if service_request_id else None
    rows = _public(db, category=service_code, status=status, start=_dt(start_date), end=_dt(end_date), ids=ids,
                   limit=1000)
    return [_request(g) for g in rows]


@router.get("/open311/v2/requests/{rid}.json")
def request_one(rid: str, db: Session = Depends(get_db)):
    rows = _public(db, ids=[rid], limit=1)
    if not rows:
        raise err(404, "not_found", "No public request with that id.")
    return [_request(rows[0])]
