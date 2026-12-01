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
Percentages are None when there is nothing to divide by; `low_sample` marks groups with fewer than 5 complaints.

Ward score (0-100), shown next to each ward's councillor and for the city (mayor, deputy mayor, commissioner). Every
name is made up (data/civic_officials.json). It is a share-based mix, so a busy ward is not punished for volume:
  40%  fixed          resolved / filed
  35%  on time        within_sla_pct
  15%  speed          100 when the typical fix takes 2 days or less, falling to 0 at 14 days
  10%  stays fixed    100 - reopen_rate_pct
No score for fewer than 5 complaints. Grade: 80+ doing well, 70-79 average, below 70 needs attention.
`trend` compares with the score of the period just before (same length); a change of 5 points or more counts."""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import clock
from ..models import Appeal, Grievance
from ..refdata import civic_officials, departments, ward, wards

OPEN = ("registered", "needs_review", "assigned", "in_progress", "reopened")
RESOLVED = ("resolved_pending_verification", "closed")
LOW_SAMPLE = 5
WINDOWS = (30, 90, 365)
GOOD, AVERAGE = 80, 70
FAST_H, SLOW_H = 48, 336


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


def score_parts(m: dict) -> dict | None:
    """The four parts of the 0-100 score (each 0-100), or None for fewer than 5 complaints."""
    if m["low_sample"] or not m["total"]:
        return None
    med = m["median_hours"]
    speed = 0.0 if med is None else max(0.0, min(100.0, 100 * (SLOW_H - med) / (SLOW_H - FAST_H)))
    return {"fixed": round(100 * m["resolved"] / m["total"], 1), "on_time": m["within_sla_pct"] or 0.0,
            "speed": round(speed, 1), "stays_fixed": round(100 - (m["reopen_rate_pct"] or 0.0), 1)}


def score(m: dict) -> int | None:
    p = score_parts(m)
    if p is None:
        return None
    return round(0.40 * p["fixed"] + 0.35 * p["on_time"] + 0.15 * p["speed"] + 0.10 * p["stays_fixed"])


def grade(s: int | None) -> str | None:
    return None if s is None else "good" if s >= GOOD else "average" if s >= AVERAGE else "attention"


def trend(now_score: int | None, prev_score: int | None) -> str | None:
    if now_score is None or prev_score is None:
        return None
    return "up" if now_score - prev_score >= 5 else "down" if prev_score - now_score >= 5 else "same"


def _scored(m: dict, prev: dict | None) -> dict:
    s = score(m)
    p = score(prev) if prev is not None else None
    return {**m, "score": s, "grade": grade(s), "score_parts": score_parts(m), "prev_score": p, "trend": trend(s, p)}


def _rows(db: Session, start, end, ward_id: str | None = None, department: str | None = None) -> list[Grievance]:
    # The city is Hyderabad: only its wards count (demo issues elsewhere, e.g. for the Nearby page, are left out).
    q = select(Grievance).where(Grievance.created_at >= start, Grievance.created_at < end,
                                Grievance.is_private.is_(False), Grievance.status.not_in(["merged", "rejected"]),
                                Grievance.ward_id.in_([w["id"] for w in wards()]))
    if ward_id:
        q = q.where(Grievance.ward_id == ward_id)
    if department:
        q = q.where(Grievance.category == department)
    return list(db.execute(q).scalars())


def _appealed(db: Session, rows: list[Grievance]) -> set[str]:
    ids = [g.id for g in rows]
    return set(db.execute(select(Appeal.grievance_id).where(Appeal.grievance_id.in_(ids))).scalars()) if ids else set()


def _top_problems(rows: list[Grievance], n: int = 3) -> list[dict]:
    c = Counter(g.category for g in rows)
    return [{"department": k, "count": v} for k, v in c.most_common(n)]


def _oldest_open_days(rows: list[Grievance], now) -> int | None:
    ages = [(now - g.created_at).days for g in rows if g.status in OPEN]
    return max(ages) if ages else None


def _trim_leading_empty(months: list[dict]) -> list[dict]:
    """Months before the first complaint (before the app had any data) are left out of the chart."""
    i = next((n for n, m in enumerate(months) if m["filed"] or m["fixed"]), len(months))
    return months[i:]


def city_block(overall: dict) -> dict:
    c = civic_officials()["city"]
    return {"id": c["id"], "name": c["name"], "body": c["body"], "officials": c["officials"], **overall}


def compute(db: Session, days: int, by: str = "ward", ward_id: str | None = None, department: str | None = None) -> dict:
    now = clock.now()
    start = now - timedelta(days=days)
    rows = _rows(db, start, now, ward_id, department)
    prev_rows = _rows(db, start - timedelta(days=days), start, ward_id, department)
    appealed = _appealed(db, rows) | _appealed(db, prev_rows)
    key = (lambda g: g.ward_id or "unknown") if by == "ward" else (lambda g: g.category)
    groups: dict[str, list[Grievance]] = defaultdict(list)
    prev_groups: dict[str, list[Grievance]] = defaultdict(list)
    for g in rows:
        groups[key(g)].append(g)
    for g in prev_rows:
        prev_groups[key(g)].append(g)
    dep_names = {d["id"]: d["name"] for d in departments()}
    councillors = civic_officials()["councillors"]
    out = []
    if by == "ward":
        keys = [ward_id] if ward_id else [w["id"] for w in wards()]
        keys += [k for k in groups if k not in keys]
        for k in keys:
            w = ward(k)
            g = groups.get(k, [])
            out.append({"id": k, "name": {"en": w["name"], "hi": w["name"]} if w else {"en": k, "hi": k},
                        "zone": w["zone"] if w else None, "councillor": councillors.get(k),
                        "top_problems": _top_problems(g), "oldest_open_days": _oldest_open_days(g, now),
                        **_scored(metrics(g, appealed), metrics(prev_groups.get(k, []), appealed))})
    else:
        for k in sorted(set(dep_names) | set(groups)):
            if department and k != department:
                continue
            g = groups.get(k, [])
            out.append({"id": k, "name": dep_names.get(k, {"en": k, "hi": k}), "zone": None, "councillor": None,
                        "top_problems": [], "oldest_open_days": _oldest_open_days(g, now),
                        **_scored(metrics(g, appealed), metrics(prev_groups.get(k, []), appealed))})
    overall = _scored(metrics(rows, appealed), metrics(prev_rows, appealed))
    return {"days": days, "by": by, "ward": ward_id, "department": department, "generated_at": clock.iso(now),
            "basis": "app_data_only", "overall": overall, "city": city_block(overall), "rows": out}


def ward_detail(db: Session, ward_id: str, days: int) -> dict | None:
    """One ward over the period: councillor, score with its parts, month-by-month filed vs fixed, top problems."""
    w = ward(ward_id)
    if w is None:
        return None
    now = clock.now()
    start = now - timedelta(days=days)
    rows = _rows(db, start, now, ward_id)
    prev_rows = _rows(db, start - timedelta(days=days), start, ward_id)
    appealed = _appealed(db, rows) | _appealed(db, prev_rows)
    months: dict[str, dict] = {}
    m = start.replace(day=1)
    while m <= now:
        months[m.strftime("%Y-%m")] = {"month": m.strftime("%Y-%m"), "filed": 0, "fixed": 0}
        m = (m + timedelta(days=32)).replace(day=1)
    for g in rows:
        months[g.created_at.strftime("%Y-%m")]["filed"] += 1
        done = g.resolved_at or g.closed_at
        if g.status in RESOLVED and done and done.strftime("%Y-%m") in months:
            months[done.strftime("%Y-%m")]["fixed"] += 1
    return {"id": ward_id, "name": {"en": w["name"], "hi": w["name"]}, "zone": w["zone"], "days": days,
            "councillor": civic_officials()["councillors"].get(ward_id), "generated_at": clock.iso(now),
            "top_problems": _top_problems(rows, 5), "oldest_open_days": _oldest_open_days(rows, now),
            "months": _trim_leading_empty(list(months.values())), **_scored(metrics(rows, appealed), metrics(prev_rows, appealed))}
