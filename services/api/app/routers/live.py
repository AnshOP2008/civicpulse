"""Live-event log polled by the web app. Events are signals only (kind + id); clients refetch through the API."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import clock
from ..core.db import get_db
from ..core.security import User, require
from ..models import LiveEvent

router = APIRouter()
MAX_EVENTS = 100


def audiences(user: User) -> list[str]:
    out = ["public", f"user:{user.id}"]
    if user.role == "officer" and user.department_id:
        out.append(f"dept:{user.department_id}")
    if user.role in ("supervisor", "admin"):
        out.append("role:admin")
    return out


@router.get("/live/events")
def live_events(after: int | None = None, db: Session = Depends(get_db), user: User = Depends(require("citizen"))):
    """Without `after`, returns only the current cursor. With it, the caller's events newer than the cursor."""
    newest = db.scalar(select(func.max(LiveEvent.id))) or 0
    if after is None:
        return {"cursor": newest, "events": []}
    cond = LiveEvent.audience.in_(audiences(user))
    if user.role in ("supervisor", "admin"):
        cond = or_(cond, LiveEvent.audience.like("dept:%"))
    rows = db.execute(select(LiveEvent).where(LiveEvent.id > after, cond).order_by(LiveEvent.id).limit(MAX_EVENTS)).scalars().all()
    return {"cursor": rows[-1].id if len(rows) == MAX_EVENTS else newest,
            "events": [{"id": r.id, "audience": r.audience, "kind": r.kind, "grievance_id": r.grievance_id,
                        "created_at": clock.iso(r.created_at)} for r in rows]}
