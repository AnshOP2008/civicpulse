"""Accounts: open sign-up for citizens, password login for everyone, cookie sessions."""
import re

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..core.errors import err
from ..core.ratelimit import limiter
from ..core.security import (clear_session_cookie, hash_password, require, set_session_cookie, verify_password)
from ..models import Profile

router = APIRouter()
USERNAME = re.compile(r"^[a-z0-9_.]{3,30}$")


def profile_dict(p: Profile) -> dict:
    return {"id": p.id, "username": p.username, "role": p.role, "name": p.name, "email": p.email,
            "preferred_language": p.preferred_language, "department_id": p.department_id,
            "designation": p.designation, "office_name": p.office_name,
            "home": {"lat": p.home_lat, "lng": p.home_lng, "label": p.home_label} if p.home_lat is not None else None,
            "created_at": p.created_at.isoformat() if p.created_at else None}


class SignupIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=30)
    password: str = Field(..., min_length=1, max_length=128)   # demo app: no minimum length (by request)
    name: str = Field(..., min_length=1, max_length=80)
    preferred_language: str = "en"


class LoginIn(BaseModel):
    username: str = Field(..., max_length=60)
    password: str = Field(..., max_length=128)


def _secure(request: Request) -> bool:
    return request.url.scheme == "https"


@router.post("/auth/signup", status_code=201)
@limiter.limit("20/hour")
def signup(request: Request, body: SignupIn, response: Response, db: Session = Depends(get_db)):
    username = body.username.strip().lower()
    if not USERNAME.match(username):
        raise err(422, "bad_username", "Use 3–30 lowercase letters, numbers, dots or underscores.")
    if db.scalar(select(func.count()).select_from(Profile).where(Profile.username == username)):
        raise err(409, "username_taken", "That username is already taken.")
    p = Profile(role="citizen", username=username, password_hash=hash_password(body.password), name=body.name.strip(),
                preferred_language=body.preferred_language if body.preferred_language in ("en", "hi", "te", "ur") else "en")
    db.add(p)
    db.commit()
    set_session_cookie(response, p.id, p.role, _secure(request))
    return {"profile": profile_dict(p)}


@router.post("/auth/login")
@limiter.limit("30/minute")
def login(request: Request, body: LoginIn, response: Response, db: Session = Depends(get_db)):
    username = body.username.strip().lower()
    p = db.execute(select(Profile).where(Profile.username == username)).scalar_one_or_none()
    if not p or not verify_password(body.password, p.password_hash):
        raise err(401, "bad_credentials", "Wrong username or password.")
    if not p.is_active:
        raise err(403, "inactive", "Account disabled.")
    set_session_cookie(response, p.id, p.role, _secure(request))
    return {"profile": profile_dict(p)}


@router.post("/auth/logout")
def logout(response: Response):
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(db: Session = Depends(get_db), user=Depends(require("citizen"))):
    return profile_dict(db.get(Profile, user.id))


class MeIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=80)
    preferred_language: str | None = None
    home_lat: float | None = Field(None, ge=-90, le=90)
    home_lng: float | None = Field(None, ge=-180, le=180)
    home_label: str | None = Field(None, max_length=120)


@router.patch("/me")
def update_me(body: MeIn, db: Session = Depends(get_db), user=Depends(require("citizen"))):
    p = db.get(Profile, user.id)
    if body.name:
        p.name = body.name.strip()
    if body.preferred_language in ("en", "hi", "te", "ur"):
        p.preferred_language = body.preferred_language
    if body.home_lat is not None and body.home_lng is not None:
        p.home_lat, p.home_lng, p.home_label = body.home_lat, body.home_lng, body.home_label
    db.commit()
    return profile_dict(p)
