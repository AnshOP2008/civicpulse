"""Citizen-facing endpoints #1–#19 (master §9)."""
import io
import logging
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import clock, storage
from ..core.db import get_db
from ..core.errors import err
from ..core.ratelimit import limiter
from ..core.security import User, current_user, require
from ..ml import classifier, embeddings
from ..models import Appeal, ChatSession, Grievance, Media, Message, Notification
from ..pipeline import analyze as an, audit, duplicates, engagement, intake, photo_chat, safety, status_chat, workflow
from ..ai.localize import localize
from ..refdata import emergency_contacts
from ..serialize import appeal_dict, detail_dict, grievance_dict, media_dict, message_dict, paged

router = APIRouter()
log = logging.getLogger(__name__)
CHAT_LANGS = ("en", "hi", "te", "ur")      # languages the chat replies in


# ---------------- schemas ----------------
class LocationIn(BaseModel):
    lat: float | None = None
    lng: float | None = None
    address: str | None = None
    landmark: str | None = None
    source: str = "gps"
    accuracy_m: float | None = None


class ChatTurnRequest(BaseModel):
    session_id: str | None = None
    text: str | None = Field(None, max_length=4000)
    input_mode: str = "text"
    lang_hint: str | None = None
    ui_lang: str = "en"
    media_ids: list[str] = []
    location: LocationIn | None = None
    asset_id: str | None = None
    action: str | None = None
    action_payload: dict = {}
    submit_options: dict = {}


class AnalyzeIn(BaseModel):
    text: str = Field(..., min_length=3, max_length=4000)
    ui_lang: str = "en"
    media_ids: list[str] = []
    location: LocationIn | None = None


class CreateIn(BaseModel):
    draft: dict
    location: LocationIn | None = None
    media_ids: list[str] = []
    asset_id: str | None = None
    is_anonymous: bool = False
    is_private: bool = False
    text: str | None = None          # optional: original citizen text (if the client kept it)


class DupIn(BaseModel):
    text: str
    location: LocationIn
    category: str


class FeedbackIn(BaseModel):
    accepted: bool
    rating: int | None = Field(None, ge=1, le=5)
    comment: str | None = None
    media_ids: list[str] = []


class ReasonIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=2000)
    media_ids: list[str] = []


class MsgIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    ui_lang: str = "en"


# ---------------- helpers ----------------
def _imgs(db, media_ids):
    out = []
    for mid in media_ids or []:
        m = db.get(Media, mid)
        if m:
            data = storage.read(m.storage_path)
            if data:
                out.append((data, "image/webp"))
    return out or None


def get_grievance_for(db: Session, gid: str, user: User, pin: str | None = None, write=False) -> Grievance:
    g = db.get(Grievance, gid)
    if not g:
        raise err(404, "not_found", "Grievance not found.")
    if user.is_gov:
        if not workflow.in_scope(user, g):
            raise err(403, "forbidden", "This grievance belongs to another department or ward.")
        return g
    if user.authenticated and g.citizen_id == user.id:
        return g
    if pin and g.guest_pin_hash and workflow.hash_pin(g.id, pin) == g.guest_pin_hash:
        return g
    raise err(403, "forbidden", "You can only view your own grievances (or use the ticket PIN).")


def _create(db, res, user, *, media_ids, asset_id, opts, location=None) -> list[dict]:
    """Create main grievance + linked grievances for secondary departments (multi-label)."""
    g, pin = workflow.create_from_analysis(db, res, user, media_ids=media_ids, asset_id=asset_id,
                                           is_anonymous=bool(opts.get("is_anonymous")), is_private=bool(opts.get("is_private")),
                                           location_override=location)
    out = [{"grievance_id": g.id, "guest_pin": pin} if pin else {"grievance_id": g.id}]
    if user.authenticated and user.role == "citizen":
        engagement.award(db, user.id, "complaint", f"complaint:{g.id}")
    linked = []
    for sec in res["routing"].get("secondary_departments", []):
        r2 = {**res, "routing": {**res["routing"], "department": sec, "secondary_departments": [],
                                 "explanation_en": f"Linked grievance for secondary department {sec} (multi-issue complaint {g.id})"}}
        g2, _ = workflow.create_from_analysis(db, r2, user, location_override=location, is_private=bool(opts.get("is_private")))
        g2.guest_pin_hash = g.guest_pin_hash
        linked.append(g2)
    if linked:
        g.related_ids = [x.id for x in linked]
        for x in linked:
            x.related_ids = [g.id] + [y.id for y in linked if y.id != x.id]
    return out, g


def _officer_preview(db, res) -> dict | None:
    loc = res["location"] or {}
    if not loc.get("ward_id"):
        return None
    off = workflow.pick_officer(db, res["routing"]["department"], loc["ward_id"], loc.get("zone"))
    return {"name": off.name, "office_name": off.office_name} if off else None


def _support_target(db, target_id: str | None) -> Grievance:
    """Citizens support a grievance or a whole incident (DuplicateMatch carries either id); an incident's support lands on its oldest open member."""
    g = db.get(Grievance, target_id) if target_id else None
    if not g and target_id:
        g = db.execute(select(Grievance).where(Grievance.incident_id == target_id, Grievance.status.not_in(["rejected", "merged"]))
                       .order_by(Grievance.created_at).limit(1)).scalar_one_or_none()
    if not g:
        raise err(404, "not_found", "Grievance not found.")
    return g


def _track_reply(reply, db, user: User, gid: str | None = None, query: str | None = None, lang: str = "en"):
    """track_status (Spec B §6 step 3): the caller's own grievances (or, for government users, ones in scope),
    by ticket number or ranked by similarity to the citizen's words. Never someone else's complaint.
    The reply names the best match's status, officer and deadline in the citizen's language (status_chat)."""
    q = select(Grievance)
    if gid:
        q = q.where(Grievance.id == gid)
    elif user.authenticated and not user.is_gov:
        q = q.where(Grievance.citizen_id == user.id)
    else:
        q = q.where(False)
    rows = [g for g in db.execute(q.order_by(Grievance.created_at.desc()).limit(50)).scalars()
            if (user.authenticated and g.citizen_id == user.id) or (user.is_gov and workflow.in_scope(user, g))]
    if query and not gid and len(rows) > 1:
        qv, kw = embeddings.embed(safety.mask_pii(query), "query"), query.lower()
        c = classifier.predict(safety.mask_pii(query))      # "my water complaint" -> water complaints first
        about = c["department"] if c.get("confidence", 0) >= 0.6 else None
        rows.sort(key=lambda g: -((1.0 if g.category == about else 0) + embeddings.cosine(qv, g.embedding)
                                  + (0.3 if g.category in kw or kw in (g.summary_en or "").lower() else 0)))
    tracked = [grievance_dict(g, db, user) for g in rows[:5]]
    if not rows:
        return reply("answered", "track_status", status_chat.fixed("not_found" if gid else "none", lang), tracked=[])
    off = (tracked[0].get("assigned_officer") or {}).get("name")
    return reply("answered", "track_status", status_chat.answer(rows[0], lang, off, len(tracked) - 1), tracked=tracked)


# ---------------- #1 chat ----------------
def _text_lang(text: str | None, fallback: str) -> str:
    """The language a message is written in (to answer in it), else the conversation's."""
    lid = safety.identify_language(text or "")
    return lid["language"] if text and lid["method"] != "default_latin" and lid["language"] in CHAT_LANGS else fallback
def _own_session(db: Session, session_id: str | None, user: User) -> ChatSession | None:
    """The citizen's own chat session (a session id belonging to someone else is treated as unknown)."""
    s = db.get(ChatSession, session_id) if session_id else None
    return s if s is not None and s.user_id == user.id else None


@router.get("/chat/sessions/{session_id}")
def chat_session(session_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Lets a reopened chat check that its conversation still exists, so it can carry on instead of starting over."""
    s = _own_session(db, session_id, user)
    if s is None:
        raise err(404, "session_not_found", "This conversation is no longer available.")
    return {"session_id": s.id, "stage": (s.state or {}).get("stage", "collecting")}


@router.post("/chat/turn")
@limiter.limit("30/minute")
def chat_turn(request: Request, body: ChatTurnRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = _own_session(db, body.session_id, user)
    if s is None:
        s = ChatSession(id=str(uuid.uuid4()), user_id=user.id, state={"stage": "collecting", "texts": []})
        db.add(s)
    st = dict(s.state or {})
    lang = st.get("language") or body.lang_hint or body.ui_lang     # the language the citizen writes / speaks
    # Replies follow the screen language the citizen chose (an English screen gets English replies, even to Hindi
    # speech); the complaint itself keeps the language it was said in.
    ui = body.ui_lang if body.ui_lang in CHAT_LANGS else None

    def reply(stage, intent, text_en, **extra):
        msg = text_en if isinstance(text_en, dict) else localize(text_en, ui or lang)     # str = English to localize
        st["history"] = (st.get("history", []) + [{"from": "bot", "text": msg.get("en", "")[:300]}])[-8:]
        s.state = st | {"stage": stage}
        db.add(Message(session_id=s.id, sender="bot", text=msg))
        db.commit()
        return {"session_id": s.id, "intent": intent, "stage": stage, "detected_language": lang,
                "is_code_mixed": st.get("is_code_mixed", False), "reply": msg,
                "quick_replies": extra.pop("quick_replies", []), "missing_fields": extra.pop("missing_fields", []), **extra}

    act = body.action
    if act == "cancel":
        st = {"stage": "collecting", "texts": []}
        return reply("collecting", "smalltalk", "Cancelled. You can start a new complaint any time.")
    payload = body.action_payload or {}
    edited_text = (payload.get("text") or "").strip() if act == "edit" else ""
    if act == "edit" and not edited_text and not body.location:
        st["stage"] = "collecting"
        return reply("collecting", "new_complaint", "What would you like to change?")
    if edited_text:     # the corrected text replaces what the citizen said before
        st["texts"] = []
    if act == "support_existing":
        g = _support_target(db, payload.get("grievance_id") or payload.get("incident_id"))
        workflow.add_support(db, g, user.id or f"session:{s.id}", user)
        return reply("submitted", "new_complaint", "Thank you. Your voice was added to the existing complaint.",
                     submitted=[{"grievance_id": g.id}])
    if act == "split_confirm" and st.get("split"):
        chosen = [st["split"][i] for i in payload.get("draft_ids", list(st["split"])) if i in st["split"]]
        if not chosen:
            raise err(409, "nothing_to_confirm", "None of the selected drafts are in this session.")
        submitted, created = [], []
        for r in chosen:
            out, g = _create(db, r, user, media_ids=st.get("media_ids", []), asset_id=st.get("asset_id"), opts=body.submit_options or {})
            submitted += out
            created.append(g)
        for g in created:
            g.related_ids = [x.id for x in created if x.id != g.id]
        st.pop("split")
        st.pop("analysis_result", None)
        return reply("submitted", "new_complaint", "Your complaint has been submitted.", submitted=submitted)
    if act in ("confirm", "file_new_anyway", "split_confirm"):
        res = st.get("analysis_result")
        if not res and st.get("texts") and act != "split_confirm":   # confirmed mid-intake: file what is known (§5.2)
            res = an.analyze(" ".join(st["texts"]), st.get("location"), _imgs(db, st.get("media_ids", [])))
            res["analysis"]["fields"] = {**(res["analysis"].get("fields") or {}), **st.get("fields", {})}
            st["analysis_result"], st["draft"] = res, an.to_draft(res, st.get("media_ids", []), _officer_preview(db, res))
        if not res:
            raise err(409, "nothing_to_confirm", "No draft to confirm in this session.")
        loc = res["location"]
        if act == "confirm":
            dups = duplicates.find(db, res["embedding"], (loc or {}).get("lat"), (loc or {}).get("lng"),
                                   res["routing"]["department"], strong_only=True)
            if dups:
                st["stage"] = "duplicate_check"
                return reply("duplicate_check", "new_complaint",
                             "Similar complaints were already reported nearby. Would you like to add your voice to one of them?",
                             duplicates=dups, draft=st.get("draft"),
                             quick_replies=[{"label": intake.label("add_voice", ui or lang), "value": "support_existing"},
                                            {"label": intake.label("file_new", ui or lang), "value": "file_new_anyway"}])
        submitted, _ = _create(db, res, user, media_ids=st.get("media_ids", []), asset_id=st.get("asset_id"),
                               opts=body.submit_options or {})
        st.pop("analysis_result", None)
        return reply("submitted", "new_complaint", "Your complaint has been submitted.", submitted=submitted)

    def emergency_reply(terms):
        msg = "We are sorry. This looks like an emergency. Please call the numbers below right now."
        return reply("emergency", "emergency", msg,
                     emergency={"matched_terms": terms, "contacts": emergency_contacts(), "message": localize(msg, ui or lang)},
                     quick_replies=[{"label": intake.label("continue", ui or lang), "value": "continue_after_emergency"}])

    text = (body.text or edited_text).strip()
    # A turn without new words carries on from what the citizen already said (continue, new location, new photo).
    resuming = st.get("texts") and (act in ("continue_after_emergency", "edit") or body.location or body.media_ids)
    if not text and not resuming:
        if body.media_ids and not st.get("texts"):     # photo to complaint: the chat starts with a photo
            st["media_ids"] = list(dict.fromkeys(st.get("media_ids", []) + body.media_ids))
            imgs = _imgs(db, body.media_ids[:1])
            msg, quick, guess = photo_chat.first_photo_turn(imgs[0][0] if imgs else None, ui or lang)
            st["photo_guess"] = guess
            return reply("collecting", "new_complaint", msg, quick_replies=quick, photo_guess=guess)
        return reply("collecting", "smalltalk", "Please tell me about the problem you are facing.")
    guess = st.pop("photo_guess", None) if text else None
    if guess and not st.get("texts"):
        if photo_chat.declined(text):
            return reply("collecting", "new_complaint", photo_chat.describe_it(ui or lang))
        if photo_chat.affirmed(text):       # a typed or spoken "yes" means the photo's description, not the word "yes"
            text = photo_chat.description(guess, lang)
    st["media_ids"] = list(dict.fromkeys(st.get("media_ids", []) + (body.media_ids or [])))
    st["asset_id"] = body.asset_id or st.get("asset_id")
    if body.location:
        st["location"] = body.location.model_dump()
    if text:
        db.add(Message(session_id=s.id, sender="citizen", text={"original": safety.mask_pii(text), "en": "", "lang": lang}))
        em = safety.detect_emergency(text)
        # Mid-conversation, short answers ("5", "No", "बस") are replies to a question, not spam.
        spam, why = (0.0, None) if st.get("pending") or st.get("texts") else safety.spam_score(text)
        if not em["is_emergency"] and spam >= 0.8:
            return reply("collecting", "smalltalk", "Please tell me about the problem you are facing.")
        if em["is_emergency"] and act != "continue_after_emergency" and not st.get("emergency_ack"):
            st.update(emergency=True, emergency_ack=True, texts=st.get("texts", []) + [text])
            lid = safety.identify_language(text)
            lang = lid["language"] if lid["language"] in CHAT_LANGS else lang
            st["language"] = lang
            return emergency_reply(em["matched_terms"])
        m = re.search(r"GRV-\d{4}-\d{6}", text, re.I)
        if m:       # an explicit ticket number needs no AI
            return _track_reply(reply, db, user, gid=m.group(0).upper(), lang=ui or _text_lang(text, lang))
        st["history"] = (st.get("history", []) + [{"from": "citizen", "text": safety.mask_pii(text)[:300]}])[-8:]
        if not st.get("language"):
            lid = safety.identify_language(text)
            lang = lid["language"] if lid["language"] in CHAT_LANGS else lang
            st["is_code_mixed"] = lid["is_code_mixed"]

    # Conversational intake (Spec B §5.2): intent, fields, one follow-up question at a time
    full = " ".join(st.get("texts", []) + ([text] if text else []))
    masked_full = safety.mask_pii(full)
    hazards = safety.detect_emergency(masked_full)["hazards"]
    dep = ((st.get("draft") or {}).get("category") or next((d for h, d in an.HAZARD_DEPARTMENT.items() if h in hazards), None)
           or classifier.predict(masked_full)["department"])
    has_location = bool(st.get("location")) or an.resolve_location(None, [], masked_full) is not None
    turn = intake.run(st, text or None, dep=dep, has_location=has_location, has_photo=bool(st["media_ids"]), lang=ui or lang)
    if turn["intent"] == "track_status":
        return _track_reply(reply, db, user, query=turn["track_query"], lang=ui or _text_lang(text, lang))
    if turn["intent"] == "ask_info":
        g = _guide(text, ui or lang)
        return reply("answered", "ask_info", {**g["answer"], "lang": g["answer"].get("lang", ui or lang)})
    if turn["intent"] == "smalltalk":
        return reply("collecting", "smalltalk", turn["reply"])
    if text:
        st["texts"] = st.get("texts", []) + [text]
    st["language"] = lang
    if not turn["ready_to_confirm"]:
        return reply("collecting", "new_complaint", turn["reply"], missing_fields=turn["missing_fields"],
                     quick_replies=turn["quick_replies"])

    texts = st["texts"]
    st.pop("split", None)
    full = " ".join(texts)
    # Continuing after an emergency with nothing new reuses the analysis already made.
    unchanged = act == "continue_after_emergency" and not text and not body.location and not body.media_ids
    res = (unchanged and st.get("analysis_result")) or an.analyze(full, st.get("location"), _imgs(db, st["media_ids"]))
    res["analysis"]["fields"] = {**(res["analysis"].get("fields") or {}), **st.get("fields", {})}
    if st.get("emergency"):
        res["analysis"]["is_emergency"] = True
    lang = res["analysis"]["language"] if res["analysis"]["language"] in CHAT_LANGS else body.ui_lang
    st.update(language=lang, is_code_mixed=res["analysis"]["is_code_mixed"])
    if res["analysis"].get("is_emergency") and not st.get("emergency_ack"):   # the analysis flagged danger
        st.update(emergency=True, emergency_ack=True, analysis_result=res)
        return emergency_reply(res["emergency"]["matched_terms"] or res["analysis"].get("hazards", []))
    draft = an.to_draft(res, st["media_ids"], _officer_preview(db, res))
    st["analysis_result"], st["draft"] = res, draft
    asked = st.get("asked", [])
    if not res["location"] and "location_detail" not in asked:     # asked even past the question limit
        st.update(asked=asked + ["location_detail"], pending="location_detail")   # the one thing a draft cannot lack
        return reply("collecting", "new_complaint", intake.question("location_detail", draft["category"], ui or lang), draft=draft,
                     missing_fields=["location_detail"], quick_replies=intake.quick_replies("location_detail", ui or lang))
    drafts = None
    issues = res["analysis"].get("issues") or []
    if len(issues) > 1:
        drafts, st["split"] = [], {}
        for issue in issues:
            r_i = an.split_issue(res, issue)
            d_i = an.to_draft(r_i, st["media_ids"], _officer_preview(db, r_i))
            st["split"][d_i["draft_id"]] = r_i
            drafts.append(d_i)
    return reply("confirming", "new_complaint", "Thank you. Please check the details and confirm your complaint.",
                 draft=draft, drafts=drafts, missing_fields=draft["missing_fields"],
                 quick_replies=[{"label": intake.label("confirm", ui or lang), "value": "confirm"},
                                {"label": intake.label("edit", ui or lang), "value": "edit"}])


# ---------------- #2–#6 grievances ----------------
_drafts: dict[str, dict] = {}   # draft_id -> full analysis result (process-local; drafts are short-lived)


@router.post("/grievances/analyze")
@limiter.limit("30/minute")
def analyze_ep(request: Request, body: AnalyzeIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    res = an.analyze(body.text, body.location.model_dump() if body.location else None, _imgs(db, body.media_ids))
    draft = an.to_draft(res, body.media_ids)
    _drafts[draft["draft_id"]] = res
    if len(_drafts) > 500:
        _drafts.pop(next(iter(_drafts)))
    return draft


@router.post("/grievances")
@limiter.limit("10/hour")
def create_ep(request: Request, body: CreateIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    res = _drafts.get(body.draft.get("draft_id"))
    if res is None:
        text = body.text or body.draft.get("cleaned_original") or body.draft.get("summary_en")
        if not text:
            raise err(422, "draft_expired", "Draft not found; send the original text again via /grievances/analyze.")
        res = an.analyze(text, body.location.model_dump() if body.location else body.draft.get("location"))
    loc = an.resolve_location(body.location.model_dump(), [], "") if body.location and body.location.lat is not None else None
    if isinstance(body.draft.get("fields"), dict):     # values the citizen filled in on the quick form
        res = {**res, "analysis": {**res["analysis"], "fields": {**(res["analysis"].get("fields") or {}),
                                                                 **{k: str(v) for k, v in body.draft["fields"].items()}}}}
    cat = body.draft.get("category")
    if cat and cat != res["routing"]["department"]:   # citizen edited category: record as human vote, keep review
        res = {**res, "routing": {**res["routing"], "department": cat,
                                  "votes": res["routing"]["votes"] + [{"source": "human", "department": cat}],
                                  "explanation_en": res["routing"]["explanation_en"] + f" Citizen selected {cat}."}}
    where = loc or res["location"] or {}
    dups = duplicates.find(db, res["embedding"], where.get("lat"), where.get("lng"), res["routing"]["department"], strong_only=True)
    submitted, g = _create(db, res, user, media_ids=body.media_ids, asset_id=body.asset_id,
                           opts={"is_anonymous": body.is_anonymous, "is_private": body.is_private}, location=loc)
    db.commit()
    _drafts.pop(body.draft.get("draft_id"), None)
    out = {"grievance": grievance_dict(g, db, user)}
    if submitted[0].get("guest_pin"):
        out["guest_pin"] = submitted[0]["guest_pin"]
    if dups:
        out["duplicates"] = dups
    return out


@router.post("/grievances/check-duplicates")
def check_dups(body: DupIn, db: Session = Depends(get_db)):
    return duplicates.find(db, embeddings.embed(safety.mask_pii(body.text)), body.location.lat, body.location.lng, body.category)


@router.post("/grievances/{gid}/support")
def support(gid: str, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    g = _support_target(db, gid)
    key = user.id or f"ip:{request.client.host if request.client else 'anon'}"
    out = workflow.add_support(db, g, key, user)
    if g.id != gid:    # supported through the incident id: report the incident's total
        out["support_count"] = db.scalar(select(func.sum(Grievance.support_count)).where(Grievance.incident_id == gid))
    db.commit()
    return out


@router.get("/grievances/{gid}")
def get_one(gid: str, pin: str | None = None, lang: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return detail_dict(get_grievance_for(db, gid, user, pin), db, user)


@router.get("/me/grievances")
def mine(status: str | None = None, q: str | None = None, page: int = 1, page_size: int = 20,
         db: Session = Depends(get_db), user: User = Depends(require("guest"))):
    qq = select(Grievance).where(Grievance.citizen_id == user.id)
    if status:
        qq = qq.where(Grievance.status == status)
    if q:
        qq = qq.where(or_(Grievance.summary_en.ilike(f"%{q}%"), Grievance.id.ilike(f"%{q}%")))
    total = db.scalar(select(func.count()).select_from(qq.subquery()))
    rows = db.execute(qq.order_by(Grievance.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).scalars()
    return paged([grievance_dict(g, db, user) for g in rows], total, page, page_size)


def _owner(db, gid, user):
    g = db.get(Grievance, gid)
    if not g:
        raise err(404, "not_found", "Grievance not found.")
    if not (user.authenticated and g.citizen_id == user.id):
        raise err(403, "forbidden", "Only the citizen who filed this grievance can do this.")
    return g


@router.post("/grievances/{gid}/feedback")
def feedback(gid: str, body: FeedbackIn, db: Session = Depends(get_db), user: User = Depends(require("guest"))):
    g = _owner(db, gid, user)
    workflow.citizen_feedback(db, g, user, body.accepted, body.rating, body.comment)
    db.commit()
    return detail_dict(g, db, user)


@router.post("/grievances/{gid}/reopen")
def reopen(gid: str, body: ReasonIn, db: Session = Depends(get_db), user: User = Depends(require("guest"))):
    g = _owner(db, gid, user)
    workflow.reopen(db, g, user, body.reason)
    db.commit()
    return detail_dict(g, db, user)


@router.post("/grievances/{gid}/appeal")
def appeal(gid: str, body: ReasonIn, db: Session = Depends(get_db), user: User = Depends(require("guest"))):
    g = _owner(db, gid, user)
    a = Appeal(grievance_id=g.id, reason={"original": body.reason, "en": "", "lang": g.language})
    db.add(a)
    audit.add_event(db, g.id, "appeal_filed", "Citizen filed an appeal", actor_role=user.role, actor_id=user.id)
    workflow.live(db, "role:admin", "grievance_updated", g.id)
    db.commit()
    return appeal_dict(a)


@router.post("/grievances/{gid}/messages")
def citizen_msg(gid: str, body: MsgIn, db: Session = Depends(get_db), user: User = Depends(require("guest"))):
    g = _owner(db, gid, user)
    m = Message(grievance_id=g.id, sender="citizen", sender_name=None if g.is_anonymous else user.name,
                text={"original": safety.mask_pii(body.text), "en": "", "lang": body.ui_lang})
    db.add(m)
    audit.add_event(db, g.id, "message", "Citizen sent a message", actor_role=user.role, actor_id=user.id)
    if g.assigned_officer_id:
        workflow.notify(db, g.assigned_officer_id, g.id, "message", "New citizen message", f"New message on {g.id}")
    db.commit()
    return message_dict(m)


# ---------------- #12 uploads ----------------
@router.post("/uploads")
@limiter.limit("30/hour")
async def upload(request: Request, file: UploadFile = File(...), purpose: str = Form("evidence"),
                 grievance_id: str | None = Form(None), lat: float | None = Form(None), lng: float | None = Form(None),
                 db: Session = Depends(get_db), user: User = Depends(current_user)):
    from PIL import Image, ImageOps, ImageStat
    if purpose not in ("evidence", "resolution_proof", "verification", "post"):
        raise err(422, "bad_purpose", "purpose must be evidence, resolution_proof, verification or post.")
    if purpose == "post" and not user.authenticated:
        raise err(401, "unauthorized", "Sign in to add photos to a post.")
    if file.content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise err(415, "unsupported_type", "Only JPEG, PNG or WebP images are allowed.")
    data = await file.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise err(413, "too_large", "Images must be 8 MB or smaller.")
    try:
        im = Image.open(io.BytesIO(data))
        im.verify()
        im = Image.open(io.BytesIO(data))
    except Exception:
        raise err(422, "invalid_image", "The file is not a valid image.")
    exif_geo = _exif_gps(im)
    im = ImageOps.exif_transpose(im).convert("RGB")       # re-encode drops all EXIF
    im.thumbnail((1600, 1600))
    gray = im.convert("L")
    bright = ImageStat.Stat(gray).mean[0]
    from PIL import ImageFilter
    lap = ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).var[0]
    issue = "too_small" if min(im.size) < 200 else "dark" if bright < 40 else "blurry" if lap < 30 else "none"
    now = clock.now()
    mid = str(uuid.uuid4())
    webp = io.BytesIO()
    im.save(webp, "WEBP", quality=82)
    geo = {"lat": lat, "lng": lng} if lat is not None and lng is not None else exif_geo
    if purpose == "resolution_proof" and not user.is_gov:
        raise err(403, "forbidden", "Only officers can upload resolution proof.")
    if grievance_id:     # attaching needs the same access as viewing: owner, or a government user in scope
        get_grievance_for(db, grievance_id, user)
    try:
        stored = storage.save(storage.object_name(mid, now), webp.getvalue())
    except OSError:
        raise err(503, "upload_unavailable", "Could not store the photo. Please try again.")
    m = Media(id=mid, grievance_id=grievance_id, storage_path=stored, uploaded_by_role=user.role, uploaded_by=user.id,
              purpose=purpose, quality={"ok": issue == "none", "issue": issue}, geo=geo)
    try:        # perceptual hash for the "re-used photo" check; optional here, recomputed at resolve time if missing
        import imagehash
        m.phash = str(imagehash.phash(im))
    except Exception as e:
        log.debug("phash skipped for %s: %s", mid, e)
    db.add(m)
    if grievance_id:
        audit.add_event(db, grievance_id, "evidence_added", f"Photo added ({purpose})", actor_role=user.role, actor_id=user.id)
    db.commit()
    return media_dict(m)


def _exif_gps(im):
    try:
        gps = im.getexif().get_ifd(0x8825)
        if not gps:
            return None

        def dec(v, ref):
            d = float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600
            return -d if ref in ("S", "W") else d
        return {"lat": dec(gps[2], gps[1]), "lng": dec(gps[4], gps[3])}
    except Exception:
        return None


@router.get("/uploads/{mid}")
def get_upload(mid: str, exp: int = 0, sig: str = "", db: Session = Depends(get_db)):
    """Target of Media.url: a link that expires; serves the local file."""
    problem = storage.check_signature(mid, exp, sig)
    if problem:
        raise err(403, f"link_{problem}", "This photo link has expired. Please reload the page." if problem == "expired" else "Invalid photo link.")
    m = db.get(Media, mid)
    if not m:
        raise err(404, "not_found", "Media not found.")
    cache = {"Cache-Control": "private, max-age=3600"}
    if not Path(m.storage_path).exists():
        raise err(404, "not_found", "Media not found.")
    return FileResponse(m.storage_path, media_type="image/webp", headers=cache)


# ---------------- #13–#17 speech, translate, search, guide ----------------
@router.post("/speech/transcribe")
@limiter.limit("30/hour")
async def transcribe(request: Request, audio: UploadFile = File(...), language: str | None = Form(None)):
    from ..ml import speech
    if not speech.enabled():
        raise err(501, "not_configured", "Server transcription is turned off; use the browser speech input or type.")
    data = await audio.read(25 * 1024 * 1024 + 1)
    if len(data) > 25 * 1024 * 1024:
        raise err(413, "too_large", "Audio is larger than 25 MB.")
    try:
        return await run_in_threadpool(speech.transcribe, data, language if language in CHAT_LANGS else None)
    except Exception:
        raise err(502, "transcription_failed", "Transcription failed. Please type your complaint instead.")


class TTSIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    lang: str = Field("en", pattern="^(en|hi|hinglish|te|ur)$")


@router.post("/speech/tts")
@limiter.limit("60/minute")
async def tts(request: Request, body: TTSIn):
    """Read text aloud (WAV) when the browser has no voice for the language. Offline MMS-TTS voices (ml/tts.py)."""
    from fastapi.responses import Response
    from ..ml import tts as tts_model
    if not tts_model.enabled():
        raise err(501, "not_configured", "Server read-aloud is off on this server; use the browser's voice.")
    try:
        audio = await run_in_threadpool(tts_model.speak, body.text, body.lang)
    except Exception:
        raise err(503, "tts_unavailable", "Read-aloud is not available right now.") from None
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/search")
def search(q: str, scope: str = "public", lang: str = "en", db: Session = Depends(get_db), user: User = Depends(current_user)):
    qv = embeddings.embed(safety.mask_pii(q), "query")
    base = select(Grievance)
    if scope == "mine":
        base = base.where(Grievance.citizen_id == (user.id or "-"))
    elif scope == "gov" and user.is_gov:
        if user.role == "officer":
            base = base.where(Grievance.category == user.department_id)
    else:
        base = base.where(Grievance.is_private.is_(False))
    rows = list(db.execute(base.order_by(Grievance.created_at.desc()).limit(2000)).scalars())
    kw = q.lower()
    scored = sorted(((embeddings.cosine(qv, g.embedding) + (0.5 if kw in (g.summary_en or "").lower() or kw in g.id.lower() else 0), g)
                     for g in rows), key=lambda x: -x[0])
    viewer = user if scope != "public" else None
    gs = [grievance_dict(g, db, viewer) for s_, g in scored[:10] if s_ > 0.2]
    if scope == "public":
        for d in gs:
            d.pop("description", None)
            d.pop("citizen_display_name", None)
            d.pop("fields", None)
    return {"grievances": gs, "guide": _guide_hits(q)[:3]}


def _guide_sections():
    from ..core.config import DATA_DIR
    p = DATA_DIR / "knowledge" / "service_guide.md"
    if not p.exists():
        return []
    secs, cur = [], None
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            cur = {"title": line[3:].strip(), "anchor": re.sub(r"[^a-z0-9]+", "-", line[3:].lower()).strip("-"), "text": ""}
            secs.append(cur)
        elif cur:
            cur["text"] += line + "\n"
    return secs


_STOP = {"which", "what", "who", "how", "where", "when", "department", "handles", "handle", "the", "and", "for", "about",
          "does", "can", "should", "complaint", "complain", "report", "problem", "issue", "our", "my", "there", "with", "is"}


def _stem(w):
    for suf in ("ies", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def _guide_hits(q):
    words = [_stem(w) for w in re.findall(r"\w+", q.lower()) if len(w) > 2 and w not in _STOP]
    hits = []
    for s_ in _guide_sections():
        score = sum(s_["text"].lower().count(w) + 3 * s_["title"].lower().count(w) for w in words)
        if score:
            hits.append((score, {"title": s_["title"], "snippet": s_["text"].strip()[:200], "anchor": s_["anchor"]}))
    return [h for _, h in sorted(hits, key=lambda x: -x[0])]


class GuideIn(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    ui_lang: str = "en"


@router.post("/guide/ask")
def guide_ask(body: GuideIn):
    return _guide(body.question, body.ui_lang)


def _guide(question: str, ui_lang: str) -> dict:
    """Guide answer grounded on service_guide.md; also used for the chat's ask_info intent."""
    hits = _guide_hits(question)[:3]
    if not hits:
        return {"answer": localize("Sorry, I could not find this in the service guide.", ui_lang), "sources": []}
    top = hits[0]
    return {"answer": {"original": top["snippet"], "en": top["snippet"], "lang": "en"},
            "sources": [{"title": h["title"], "anchor": h["anchor"]} for h in hits]}


# ---------------- #18–#19 notifications ----------------
NOTIF_GROUPS = {"social": ("like", "comment", "post_status"), "climate": ("climate",)}


@router.get("/notifications")
def notifications(page: int = 1, page_size: int = 20, group: str | None = None, db: Session = Depends(get_db),
                  user: User = Depends(require("citizen"))):
    """Inbox. `group`: social (likes, comments), climate (weather/flood/air alerts) or complaints (everything else)."""
    q = select(Notification).where(Notification.user_id == user.id)
    if group in NOTIF_GROUPS:
        q = q.where(Notification.type.in_(NOTIF_GROUPS[group]))
    elif group == "complaints":
        q = q.where(Notification.type.not_in([t for ts in NOTIF_GROUPS.values() for t in ts]))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id,
                                                                           Notification.read.is_(False)))
    out = []
    for n in db.execute(q.order_by(Notification.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).scalars():
        out.append({"id": n.id, "grievance_id": n.grievance_id, "post_id": n.post_id, "link": n.link, "type": n.type,
                    "title": n.title, "body": n.body, "read": n.read, "created_at": clock.iso(n.created_at)})
    return {**paged(out, total, page, page_size), "unread": unread}


@router.post("/notifications/{nid}/read")
def read_notif(nid: str, db: Session = Depends(get_db), user: User = Depends(require("citizen"))):
    q = select(Notification).where(Notification.user_id == user.id)
    if nid != "all":
        q = q.where(Notification.id == nid)
    for n in db.execute(q).scalars():
        n.read = True
    db.commit()
    return {"ok": True}
