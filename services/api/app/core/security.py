"""Auth: username + password accounts, a signed session token in an httpOnly cookie, and role guards.

Anyone can create a citizen account. Officer and admin accounts come from the seed script. Requests without a valid
session are treated as an unauthenticated guest (allowed only on public endpoints)."""
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

import jwt
from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

from .config import API_DIR
from .db import get_db
from .errors import err

ROLE_RANK = {"guest": 0, "citizen": 1, "officer": 2, "supervisor": 3, "admin": 4}
COOKIE = "session"
SESSION_DAYS = 30
SECRET_FILE = API_DIR / ".secret"
_secret: str | None = None


def app_secret() -> str:
    """Per-install signing secret, created once and kept in services/api/.secret (git-ignored)."""
    global _secret
    if _secret is None:
        p = Path(SECRET_FILE)
        if not p.exists():
            p.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        _secret = p.read_text(encoding="utf-8").strip()
    return _secret


# ---------------------------------------------------------------- passwords (stdlib scrypt)
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    try:
        algo, salt, digest = (stored or "").split("$")
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
    return hmac.compare_digest(got.hex(), digest)


# ---------------------------------------------------------------- sessions
@dataclass
class User:
    id: str | None
    role: str
    name: str = ""
    department_id: str | None = None
    ward_ids: list | None = None
    zone: str | None = None
    authenticated: bool = False

    @property
    def is_gov(self):
        return self.role in ("officer", "supervisor", "admin")

    def at_least(self, role: str) -> bool:
        return ROLE_RANK.get(self.role, 0) >= ROLE_RANK[role]


def issue_token(user_id: str, role: str, days: int = SESSION_DAYS) -> str:
    now = int(time.time())
    return jwt.encode({"sub": user_id, "role": role, "iat": now, "exp": now + days * 86400}, app_secret(), algorithm="HS256")


def set_session_cookie(response: Response, user_id: str, role: str, secure: bool = False) -> None:
    response.set_cookie(COOKIE, issue_token(user_id, role), max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=secure, path="/")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/")


def _token(request: Request) -> str | None:
    if tok := request.cookies.get(COOKIE):
        return tok
    auth = request.headers.get("authorization", "")      # tests and scripts may send the token directly
    return auth.split(" ", 1)[1].strip() if auth.lower().startswith("bearer ") else None


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    from ..models import Profile  # avoid cycle
    token = _token(request)
    if not token:
        return User(id=None, role="guest")
    try:
        claims = jwt.decode(token, app_secret(), algorithms=["HS256"], options={"require": ["sub", "exp"]})
    except jwt.ExpiredSignatureError:
        raise err(401, "token_expired", "Session expired. Please sign in again.")
    except jwt.InvalidTokenError:
        return User(id=None, role="guest")
    prof = db.get(Profile, str(claims["sub"]))
    if prof is None:
        return User(id=None, role="guest")
    if not prof.is_active:
        raise err(403, "inactive", "Account disabled.")
    return User(id=prof.id, role=prof.role, name=prof.name, department_id=prof.department_id,
                ward_ids=prof.ward_ids or [], zone=prof.zone, authenticated=True)


def require(role: str):
    def dep(user: User = Depends(current_user)) -> User:
        if not user.authenticated:
            raise err(401, "unauthorized", "Sign in required.")
        if not user.at_least(role):
            raise err(403, "forbidden", f"Requires role {role} or higher.")
        return user
    return dep
