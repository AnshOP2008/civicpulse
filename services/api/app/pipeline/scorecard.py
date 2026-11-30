"""Ward / department scorecard computed only from complaints stored in this app (no official data).

Basis: complaints FILED in the last `days` days, public ones only (private complaints are left out, as in
/public/stats). Merged duplicates are counted once, through the complaint they were merged into; rejected
complaints are left out. For each group:
  open            status registered / needs_review / assigned / in_progress / reopened
  resolved        status resolved_pending_verification or closed
  median_hours    median of (resolved_at, else closed_at) - created_at over resolved complaints
  within_sla_pct  resolved complaints whose resolution came on or before sla_due_at, as % of those with a resolution time
  reopen_rate_pct complaints reopened at least once, as % of all counted complaints
  appeal_rate_pct complaints with at least one appeal, as % of all counted complaints
Percentages are None when there is nothing to divide by; `low_sample` marks groups with fewer than 5 complaints."""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import clock
from ..models import Appeal, Grievance
from ..refdata import departments, ward, wards

OPEN = ("registered", "needs_review", "assigned", "in_progress", "reopened")
RESOLVED = ("resolved_pending_verification", "closed")
LOW_SAMPLE = 5
WINDOWS = (30, 90)


def _pct(n: int, d: int) -> float | None:
    return round(100 * n / d, 1) if d else None


def metrics(rows: list[Grievance], appealed: set[str]) -> dict:
    resolved = [g for g in rows if g.status in RESOLVED]
    hours, in_sla, timed = [], 0, 0
    for g in resolved:
        done = g.resolved_at or g.closed_at
        if not done:
            continue
        timed += 1
        hours.append((done - g.created_at).total_seconds() / 3600)
        in_sla += done <= g.sla_due_at
    return {"total": len(rows), "open": sum(g.status in OPEN for g in rows), "resolved": len(resolved),
            "median_hours": round(statistics.median(hours), 1) if hours else None,
            "within_sla_pct": _pct(in_sla, timed),
            "reopen_rate_pct": _pct(sum(1 for g in rows if (g.reopen_count or 0) > 0), len(rows)),
            "appeal_rate_pct": _pct(sum(1 for g in rows if g.id in appealed), len(rows)),
            "low_sample": len(rows) < LOW_SAMPLE}


def compute(db: Session, days: int, by: str = "ward", ward_id: str | None = None, department: str | None = None) -> dict:
    now = clock.now()
    q = select(Grievance).where(Grievance.created_at >= now - timedelta(days=days), Grievance.is_private.is_(False),
                                Grievance.status.not_in(["merged", "rejected"]))
    if ward_id:
        q = q.where(Grievance.ward_id == ward_id)
    if department:
        q = q.where(Grievance.category == department)
    rows = list(db.execute(q).scalars())
    ids = [g.id for g in rows]
    appealed = set(db.execute(select(Appeal.grievance_id).where(Appeal.grievance_id.in_(ids))).scalars()) if ids else set()
    groups: dict[str, list[Grievance]] = defaultdict(list)
    for g in rows:
        groups[(g.ward_id or "unknown") if by == "ward" else g.category].append(g)
    dep_names = {d["id"]: d["name"] for d in departments()}
    out = []
    if by == "ward":
        keys = [ward_id] if ward_id else [w["id"] for w in wards()]
        keys += [k for k in groups if k not in keys]
        for k in keys:
            w = ward(k)
            out.append({"id": k, "name": {"en": w["name"], "hi": w["name"]} if w else {"en": k, "hi": k},
                        "zone": w["zone"] if w else None, **metrics(groups.get(k, []), appealed)})
    else:
        for k in sorted(set(dep_names) | set(groups)):
            if department and k != department:
                continue
            out.append({"id": k, "name": dep_names.get(k, {"en": k, "hi": k}), "zone": None,
                        **metrics(groups.get(k, []), appealed)})
    return {"days": days, "by": by, "ward": ward_id, "department": department, "generated_at": clock.iso(now),
            "basis": "app_data_only", "overall": metrics(rows, appealed), "rows": out}
