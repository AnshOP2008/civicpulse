"""Participation points: capped per UTC day, never double-counted. Points measure participation, not verified impact."""
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import clock
from ..models import Comment, Grievance, Post, PostLike, RewardEvent

# kind: (points, daily cap or None)
RULES = {"post": (5, 3), "solved": (10, 3), "comment": (2, 5), "complaint": (5, 3), "confirmed_fix": (10, None)}
LEVELS = [(0, "Newcomer"), (25, "Neighbour"), (75, "Contributor"), (150, "Caretaker"), (300, "Community steward"),
          (600, "Local champion")]
LEVEL_HI = {"Newcomer": "नवागंतुक", "Neighbour": "पड़ोसी", "Contributor": "योगदानकर्ता", "Caretaker": "देखभालकर्ता",
            "Community steward": "समुदाय संरक्षक", "Local champion": "स्थानीय चैंपियन"}
BADGES = [("post", 1, "First post", "पहली पोस्ट"), ("solved", 1, "Problem solver", "समस्या सुलझाने वाले"),
          ("comment", 5, "Helpful neighbour", "मददगार पड़ोसी"), ("complaint", 1, "Raised a voice", "आवाज़ उठाई"),
          ("confirmed_fix", 1, "Saw it fixed", "समाधान देखा"), ("solved", 10, "Ten fixes", "दस समाधान")]


def _day(ts: datetime) -> tuple[datetime, datetime]:
    start = ts.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def award(db: Session, user_id: str, kind: str, key: str) -> int:
    """Record one rewarded action (idempotent per `key`). Returns the points granted (0 if capped or repeated)."""
    if db.get(RewardEvent, (user_id, key)):
        return 0
    value, cap = RULES[kind]
    now = clock.now()
    start, end = _day(now)
    count = db.scalar(select(func.count()).select_from(RewardEvent).where(
        RewardEvent.user_id == user_id, RewardEvent.kind == kind, RewardEvent.points > 0,
        RewardEvent.created_at >= start, RewardEvent.created_at < end)) or 0
    points = value if cap is None or count < cap else 0
    db.add(RewardEvent(user_id=user_id, action_key=key, kind=kind, points=points, created_at=now))
    return points


def progress(db: Session, user_id: str) -> dict:
    rows = db.execute(select(RewardEvent).where(RewardEvent.user_id == user_id)).scalars().all()
    total = sum(r.points for r in rows)
    counts = {k: sum(1 for r in rows if r.kind == k and r.points > 0) for k in RULES}
    idx = max(i for i, (t, _) in enumerate(LEVELS) if total >= t)
    threshold, name = LEVELS[idx]
    nxt = LEVELS[idx + 1][0] if idx + 1 < len(LEVELS) else None
    stats = {
        "posts": db.scalar(select(func.count()).select_from(Post).where(Post.author_id == user_id, Post.hidden.is_(False))) or 0,
        "solved_posts": db.scalar(select(func.count()).select_from(Post).where(
            Post.author_id == user_id, Post.hidden.is_(False), Post.status == "solved")) or 0,
        "likes_received": db.scalar(select(func.coalesce(func.sum(Post.like_count), 0)).where(Post.author_id == user_id)) or 0,
        "likes_given": db.scalar(select(func.count()).select_from(PostLike).where(PostLike.user_id == user_id)) or 0,
        "comments": db.scalar(select(func.count()).select_from(Comment).where(Comment.author_id == user_id)) or 0,
        "complaints": db.scalar(select(func.count()).select_from(Grievance).where(Grievance.citizen_id == user_id)) or 0,
        "complaints_resolved": db.scalar(select(func.count()).select_from(Grievance).where(
            Grievance.citizen_id == user_id, Grievance.status == "closed")) or 0,
    }
    return {
        "total_points": total,
        "level": {"number": idx + 1, "name": {"en": name, "hi": LEVEL_HI[name]}, "threshold": threshold,
                  "next_threshold": nxt, "progress_percent": round(100 * (total - threshold) / (nxt - threshold)) if nxt else 100},
        "badges": [{"id": f"{k}-{n}", "title": {"en": en, "hi": hi}, "earned": counts[k] >= n, "current": min(counts[k], n),
                    "target": n} for k, n, en, hi in BADGES],
        "stats": stats,
        "rules": {k: {"points": v, "daily_cap": c} for k, (v, c) in RULES.items()},
        "basis": "Participation points only; they do not measure verified environmental or civic impact.",
    }
