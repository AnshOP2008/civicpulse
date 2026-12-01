"""Community feed: posts about problems people flagged or solved, likes, comments, and owner status updates."""
import math

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..core import clock
from ..core.db import get_db
from ..core.errors import err
from ..core.ratelimit import limiter
from ..core.security import User, current_user, require
from ..models import Comment, Grievance, Media, Post, PostLike, Profile
from ..pipeline import engagement, safety
from ..pipeline.workflow import notify_text
from ..refdata import DEPARTMENT_IDS
from ..serialize import media_dict, paged

router = APIRouter()

ENV_CATEGORIES = ("waste", "greenery", "pollution", "water_bodies", "flooding", "heat")
CATEGORIES = tuple(c for c in DEPARTMENT_IDS if c != "other") + ENV_CATEGORIES + ("other",)
KINDS = ("flagged", "solved", "update")
STATUSES = ("open", "in_progress", "solved")
MAX_PHOTOS = 4
NEAR_KM = 5.0


def _author(p: Profile) -> dict:
    return {"id": p.id, "name": p.name, "username": p.username, "role": p.role}


def post_dict(p: Post, liked: bool = False, viewer: User | None = None) -> dict:
    return {"id": p.id, "author": _author(p.author), "kind": p.kind, "status": p.status, "category": p.category,
            "text": p.text, "language": p.language,
            "location": {"lat": p.lat, "lng": p.lng, "place": p.place} if p.lat is not None else ({"place": p.place} if p.place else None),
            "grievance_id": p.grievance_id, "photos": [media_dict(m) for m in p.photos],
            "like_count": p.like_count, "comment_count": p.comment_count, "liked": liked,
            "is_mine": bool(viewer and viewer.id == p.author_id),
            "created_at": clock.iso(p.created_at), "updated_at": clock.iso(p.updated_at)}


def comment_dict(c: Comment, viewer: User | None = None) -> dict:
    return {"id": c.id, "post_id": c.post_id, "author": _author(c.author), "text": c.text,
            "is_mine": bool(viewer and viewer.id == c.author_id), "created_at": clock.iso(c.created_at)}


def _liked(db: Session, user: User, ids: list[str]) -> set[str]:
    if not user.authenticated or not ids:
        return set()
    return set(db.scalars(select(PostLike.post_id).where(PostLike.user_id == user.id, PostLike.post_id.in_(ids))))


def _visible(db: Session, pid: str) -> Post:
    p = db.get(Post, pid)
    if not p or p.hidden:
        raise err(404, "not_found", "Post not found.")
    return p


def _km(lat1, lng1, lat2, lng2) -> float:
    r = math.radians
    a = math.sin(r(lat2 - lat1) / 2) ** 2 + math.cos(r(lat1)) * math.cos(r(lat2)) * math.sin(r(lng2 - lng1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


@router.get("/feed/meta")
def feed_meta():
    return {"categories": list(CATEGORIES), "kinds": list(KINDS), "statuses": list(STATUSES), "max_photos": MAX_PHOTOS}


@router.get("/posts")
def list_posts(filter: str = "all", category: str | None = None, author: str | None = None, lat: float | None = None,
               lng: float | None = None, page: int = 1, page_size: int = 15, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    """filter: all | flagged | solved | mine | near (needs lat/lng; within 5 km)."""
    page_size = max(1, min(page_size, 50))
    q = select(Post).where(Post.hidden.is_(False))
    if filter == "flagged":
        q = q.where(Post.kind == "flagged", Post.status != "solved")
    elif filter == "solved":
        q = q.where(or_(Post.kind == "solved", Post.status == "solved"))
    elif filter == "mine":
        if not user.authenticated:
            raise err(401, "unauthorized", "Sign in required.")
        q = q.where(Post.author_id == user.id)
    if author:
        q = q.where(Post.author_id == author)
    if category in CATEGORIES:
        q = q.where(Post.category == category)
    opts = selectinload(Post.author), selectinload(Post.photos)
    if filter == "near":
        if lat is None or lng is None:
            raise err(422, "location_required", "Share a location to see posts near you.")
        dlat = NEAR_KM / 111.0
        dlng = NEAR_KM / (111.0 * max(0.1, math.cos(math.radians(lat))))
        q = q.where(Post.lat.between(lat - dlat, lat + dlat), Post.lng.between(lng - dlng, lng + dlng))
        rows = [p for p in db.execute(q.options(*opts).order_by(Post.created_at.desc()).limit(500)).scalars()
                if _km(lat, lng, p.lat, p.lng) <= NEAR_KM]
        total, rows = len(rows), rows[(page - 1) * page_size: page * page_size]
    else:
        total = db.scalar(select(func.count()).select_from(q.subquery()))
        rows = db.execute(q.options(*opts).order_by(Post.created_at.desc()).offset((page - 1) * page_size)
                          .limit(page_size)).scalars().all()
    liked = _liked(db, user, [p.id for p in rows])
    return paged([post_dict(p, p.id in liked, user) for p in rows], total, page, page_size)


class LocationIn(BaseModel):
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    place: str | None = Field(None, max_length=160)


class PostIn(BaseModel):
    kind: str
    text: str = Field(..., min_length=3, max_length=2000)
    category: str = "other"
    location: LocationIn | None = None
    media_ids: list[str] = Field(default_factory=list, max_length=MAX_PHOTOS)
    grievance_id: str | None = None


@router.post("/posts", status_code=201)
@limiter.limit("30/hour")
def create_post(request: Request, body: PostIn, db: Session = Depends(get_db), user: User = Depends(require("citizen"))):
    if body.kind not in KINDS:
        raise err(422, "bad_kind", "kind must be flagged, solved or update.")
    text = safety.normalize(body.text).strip()
    if len(text) < 3:
        raise err(422, "too_short", "Write a little more about the problem.")
    if body.grievance_id:
        g = db.get(Grievance, body.grievance_id)
        if not g or g.citizen_id != user.id:
            raise err(403, "forbidden", "You can only share your own complaints.")
    loc = body.location
    lid = safety.identify_language(text)
    p = Post(author_id=user.id, kind=body.kind, status="solved" if body.kind == "solved" else "open",
             category=body.category if body.category in CATEGORIES else "other", text=text,
             language=lid["language"] if lid["language"] in ("en", "hi", "te", "ur") else "en",
             lat=loc.lat if loc else None, lng=loc.lng if loc else None, place=(loc.place or None) if loc else None,
             grievance_id=body.grievance_id)
    db.add(p)
    db.flush()
    for mid in dict.fromkeys(body.media_ids):
        m = db.get(Media, mid)
        if not m or m.uploaded_by != user.id or m.purpose != "post" or m.post_id or m.grievance_id:
            raise err(422, "bad_media", "One of the photos could not be attached. Please upload it again.")
        m.post_id = p.id
    engagement.award(db, user.id, "solved" if body.kind == "solved" else "post", f"post:{p.id}")
    db.commit()
    db.refresh(p)
    return post_dict(p, False, user)


@router.get("/posts/{pid}")
def get_post(pid: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    p = _visible(db, pid)
    comments = db.execute(select(Comment).options(selectinload(Comment.author)).where(Comment.post_id == pid)
                          .order_by(Comment.created_at)).scalars().all()
    return {**post_dict(p, pid in _liked(db, user, [pid]), user), "comments": [comment_dict(c, user) for c in comments]}


class StatusIn(BaseModel):
    status: str


@router.post("/posts/{pid}/status")
def set_status(pid: str, body: StatusIn, db: Session = Depends(get_db), user: User = Depends(require("citizen"))):
    p = _visible(db, pid)
    if p.author_id != user.id:
        raise err(403, "forbidden", "Only the author can change the status.")
    if body.status not in STATUSES:
        raise err(422, "bad_status", "status must be open, in_progress or solved.")
    if p.status == body.status:
        return post_dict(p, pid in _liked(db, user, [pid]), user)
    p.status = body.status
    if body.status == "solved":
        engagement.award(db, user.id, "solved", f"solved:{p.id}")
        # Everyone who engaged hears that it was fixed (one notification each).
        fans = set(db.scalars(select(PostLike.user_id).where(PostLike.post_id == pid))) | \
            set(db.scalars(select(Comment.author_id).where(Comment.post_id == pid)))
        for uid in fans - {user.id}:
            prof = db.get(Profile, uid)
            notify_text(db, uid, "post_status", {"en": "Marked as solved", "hi": "समाधान हो गया"},
                        {"en": f"{user.name}: \"{p.text[:80]}\" is now solved.", "hi": f"{user.name}: \"{p.text[:80]}\" का समाधान हो गया।"},
                        prof.preferred_language if prof else "en", link=f"/app/posts/{pid}", post_id=pid, actor_id=user.id,
                        dedupe_key=f"solved:{pid}")
    db.commit()
    return post_dict(p, pid in _liked(db, user, [pid]), user)


@router.delete("/posts/{pid}")
def delete_post(pid: str, db: Session = Depends(get_db), user: User = Depends(require("citizen"))):
    p = _visible(db, pid)
    if p.author_id != user.id and not user.at_least("admin"):
        raise err(403, "forbidden", "You can only remove your own posts.")
    p.hidden = True
    db.commit()
    return {"ok": True}


@router.post("/posts/{pid}/like")
def toggle_like(pid: str, db: Session = Depends(get_db), user: User = Depends(require("citizen"))):
    p = _visible(db, pid)
    existing = db.get(PostLike, (pid, user.id))
    if existing:
        db.execute(delete(PostLike).where(PostLike.post_id == pid, PostLike.user_id == user.id))
        liked = False
    else:
        db.add(PostLike(post_id=pid, user_id=user.id))
        liked = True
        if p.author_id != user.id:
            author = db.get(Profile, p.author_id)
            notify_text(db, p.author_id, "like", {"en": f"{user.name} liked your post", "hi": f"{user.name} को आपकी पोस्ट पसंद आई"},
                        {"en": p.text[:120], "hi": p.text[:120]}, author.preferred_language if author else "en",
                        link=f"/app/posts/{pid}", post_id=pid, actor_id=user.id, dedupe_key=f"like:{pid}:{user.id}")
    db.flush()
    p.like_count = db.scalar(select(func.count()).select_from(PostLike).where(PostLike.post_id == pid)) or 0
    db.commit()
    return {"liked": liked, "like_count": p.like_count}


class CommentIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)


@router.post("/posts/{pid}/comments", status_code=201)
@limiter.limit("60/hour")
def add_comment(request: Request, pid: str, body: CommentIn, db: Session = Depends(get_db),
                user: User = Depends(require("citizen"))):
    p = _visible(db, pid)
    text = safety.normalize(body.text).strip()
    if not text:
        raise err(422, "empty", "Write a comment first.")
    c = Comment(post_id=pid, author_id=user.id, text=text)
    db.add(c)
    db.flush()
    p.comment_count = db.scalar(select(func.count()).select_from(Comment).where(Comment.post_id == pid)) or 0
    if p.author_id != user.id:
        engagement.award(db, user.id, "comment", f"comment:{c.id}")
        author = db.get(Profile, p.author_id)
        notify_text(db, p.author_id, "comment", {"en": f"{user.name} commented on your post", "hi": f"{user.name} ने आपकी पोस्ट पर टिप्पणी की"},
                    {"en": text[:160], "hi": text[:160]}, author.preferred_language if author else "en",
                    link=f"/app/posts/{pid}", post_id=pid, actor_id=user.id)
    db.commit()
    db.refresh(c)
    return comment_dict(c, user)


@router.delete("/comments/{cid}")
def delete_comment(cid: str, db: Session = Depends(get_db), user: User = Depends(require("citizen"))):
    c = db.get(Comment, cid)
    if not c:
        raise err(404, "not_found", "Comment not found.")
    if c.author_id != user.id and not user.at_least("admin"):
        raise err(403, "forbidden", "You can only remove your own comments.")
    p = db.get(Post, c.post_id)
    db.delete(c)
    db.flush()
    p.comment_count = db.scalar(select(func.count()).select_from(Comment).where(Comment.post_id == p.id)) or 0
    db.commit()
    return {"ok": True}


@router.get("/me/progress")
def my_progress(db: Session = Depends(get_db), user: User = Depends(require("citizen"))):
    return engagement.progress(db, user.id)
