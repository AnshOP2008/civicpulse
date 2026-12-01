"""'I need help' during a disaster (flood, heavy rain, heatwave): anyone (signed in or not) says who they are and
what they need; supervisors and admins see one list, most urgent first, and mark people as being helped or safe.

Urgency (for sorting only, never to refuse help): the most vulnerable "who" + the most urgent "need" + group size +
waiting time. Phone numbers and names are shown to staff only and never in open data."""
from datetime import datetime, UTC

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import clock
from ..core.db import get_db
from ..core.errors import err
from ..core.ratelimit import limiter
from ..core.security import User, current_user, require
from ..models import HelpRequest, Profile
from ..pipeline.workflow import notify_text
from ..refdata import ward_for_point

router = APIRouter()
WHO = {"elderly": 3, "child": 2, "pregnant": 3, "disabled": 3, "ill": 3, "alone": 2, "other": 1}
NEEDS = {"rescue": 4, "medical": 3, "food_water": 2, "shelter": 2, "power": 1, "other": 1}
HAZARDS = ("flood", "rain", "heat", "other")
STATUSES = ("open", "helping", "safe")


class HelpIn(BaseModel):
    who: list[str] = Field(default_factory=list, max_length=6)
    needs: list[str] = Field(default_factory=list, max_length=6)
    people: int = Field(1, ge=1, le=50)
    note: str | None = Field(None, max_length=500)
    name: str | None = Field(None, max_length=120)
    phone: str | None = Field(None, max_length=20, pattern=r"^[0-9+\- ]{6,20}$")
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    place: str | None = Field(None, max_length=160)
    hazard: str = Field("other", pattern="^(flood|rain|heat|other)$")
    language: str = Field("en", pattern="^(en|hi|te|ur)$")


class HelpUpdate(BaseModel):
    status: str = Field(pattern="^(open|helping|safe)$")
    staff_note: str | None = Field(None, max_length=500)


def urgency(h: HelpRequest, now: datetime | None = None) -> float:
    now = now or datetime.now(UTC)
    created = h.created_at if h.created_at.tzinfo else h.created_at.replace(tzinfo=UTC)
    hours = max(0.0, (now - created).total_seconds() / 3600)
    return round(max([WHO.get(w, 1) for w in h.who] or [1]) + max([NEEDS.get(n, 1) for n in h.needs] or [1])
                 + 0.5 * min(h.people, 6) + min(6.0, 0.25 * hours), 2)


def _out(h: HelpRequest, staff: bool) -> dict:
    d = {"id": h.id, "who": h.who, "needs": h.needs, "people": h.people, "note": h.note, "hazard": h.hazard,
         "status": h.status, "place": h.place, "ward_id": h.ward_id, "lat": h.lat, "lng": h.lng,
         "language": h.language, "created_at": clock.iso(h.created_at), "updated_at": clock.iso(h.updated_at)}
    if staff:
        d.update(name=h.name, phone=h.phone, handled_by=h.handled_by, staff_note=h.staff_note, urgency=urgency(h))
    return d


@router.post("/help")
@limiter.limit("5/hour")
def ask_for_help(request: Request, body: HelpIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    who = [w for w in body.who if w in WHO] or ["other"]
    needs = [n for n in body.needs if n in NEEDS] or ["other"]
    if body.lat is None and not (body.place or "").strip():
        raise err(422, "location_required", "Share your location or type where you are, so help can reach you.")
    ward = ward_for_point(body.lat, body.lng) if body.lat is not None and body.lng is not None else None
    name = body.name
    if not name and user.authenticated:
        p = db.get(Profile, user.id)
        name = p.name if p else None
    h = HelpRequest(user_id=user.id if user.authenticated else None, name=name, phone=body.phone, who=who, needs=needs,
                    people=body.people, note=body.note, language=body.language, lat=body.lat, lng=body.lng,
                    place=body.place, ward_id=ward["id"] if ward else None, hazard=body.hazard)
    db.add(h)
    db.flush()
    staff = db.execute(select(Profile.id).where(Profile.role.in_(("supervisor", "admin")), Profile.is_active.is_(True))).scalars()
    for sid in staff:
        notify_text(db, sid, "help_request", {"en": "Someone needs help", "hi": "किसी को मदद चाहिए"},
                    {"en": f"{', '.join(who)} · needs {', '.join(needs)} · {body.people} people",
                     "hi": f"{', '.join(who)} · ज़रूरत: {', '.join(needs)} · {body.people} लोग"},
                    "en", link="/admin/help")
    db.commit()
    return {**_out(h, staff=False), "message": {
        "en": "Your request has reached the city's disaster team. Stay where you are if it is safe. In danger to life, call 112.",
        "hi": "आपका अनुरोध शहर की आपदा टीम तक पहुँच गया है। सुरक्षित हो तो वहीं रहें। जान का ख़तरा हो तो 112 पर कॉल करें।",
        "te": "మీ అభ్యర్థన నగర విపత్తు బృందానికి చేరింది. సురక్షితమైతే అక్కడే ఉండండి. ప్రాణాపాయం ఉంటే 112కు కాల్ చేయండి.",
        "ur": "آپ کی درخواست شہر کی آفات ٹیم تک پہنچ گئی ہے۔ محفوظ ہو تو وہیں رہیں۔ جان کا خطرہ ہو تو 112 پر کال کریں۔"}}


@router.get("/help/mine")
def my_requests(db: Session = Depends(get_db), user: User = Depends(require("citizen"))):
    rows = db.execute(select(HelpRequest).where(HelpRequest.user_id == user.id)
                      .order_by(HelpRequest.created_at.desc()).limit(20)).scalars().all()
    return {"items": [_out(h, staff=False) for h in rows]}


@router.get("/staff/help")
def list_requests(status: str | None = None, db: Session = Depends(get_db), user: User = Depends(require("supervisor"))):
    q = select(HelpRequest)
    if status in STATUSES:
        q = q.where(HelpRequest.status == status)
    rows = db.execute(q.order_by(HelpRequest.created_at.desc()).limit(500)).scalars().all()
    items = sorted((_out(h, staff=True) for h in rows), key=lambda x: (x["status"] == "safe", -x["urgency"]))
    counts = {s: sum(1 for h in rows if h.status == s) for s in STATUSES}
    vulnerable = sum(1 for h in rows if h.status != "safe" and set(h.who) & {"elderly", "child", "pregnant", "disabled", "ill"})
    return {"items": items, "counts": counts, "vulnerable_waiting": vulnerable,
            "urgency_rule": "most vulnerable person + most urgent need + 0.5 × people (max 6) + 0.25 × hours waiting (max 6)"}


@router.patch("/staff/help/{hid}")
def update_request(hid: str, body: HelpUpdate, db: Session = Depends(get_db), user: User = Depends(require("supervisor"))):
    h = db.get(HelpRequest, hid)
    if h is None:
        raise err(404, "not_found", "No such help request.")
    h.status, h.handled_by = body.status, user.name or user.role
    if body.staff_note is not None:
        h.staff_note = body.staff_note
    if h.user_id:
        msg = {"helping": ({"en": "Help is on the way", "hi": "मदद आ रही है"},
                           {"en": "The disaster team is handling your request.", "hi": "आपदा टीम आपके अनुरोध पर काम कर रही है।"}),
               "safe": ({"en": "Marked safe", "hi": "सुरक्षित चिह्नित"},
                        {"en": "Your request is marked as safe. Ask again if you still need help.",
                         "hi": "आपका अनुरोध सुरक्षित चिह्नित किया गया। फिर भी मदद चाहिए तो दोबारा माँगें।"})}.get(h.status)
        if msg:
            notify_text(db, h.user_id, "help_update", msg[0], msg[1], h.language)
    db.commit()
    return _out(h, staff=True)
