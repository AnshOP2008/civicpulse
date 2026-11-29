"""Photos (evidence, feed posts, proof of work) on local disk under UPLOAD_DIR.
Media.url points at the API with an expiring signature; GET /uploads/{id} serves the file."""
import hashlib
import hmac
import logging
import time
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

from .config import get_settings
from .security import app_secret

log = logging.getLogger("app.storage")
URL_TTL_S = 24 * 3600
request_base: ContextVar[str] = ContextVar("request_base", default="")


def mode() -> str:
    return "local"


def save(name: str, data: bytes) -> str:
    """Store bytes under `name` (yyyy/mm/uuid.webp); returns the value for Media.storage_path."""
    path = Path(get_settings().upload_dir) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return str(path)


def read(storage_path: str) -> bytes | None:
    try:
        return Path(storage_path).read_bytes()
    except OSError as e:
        log.warning("could not read a stored photo (%s)", type(e).__name__)
        return None


def _public_base() -> str:
    s = get_settings()
    return s.public_api_url.rstrip("/") if s.public_api_url else request_base.get()


def _signature(media_id: str, exp: int) -> str:
    return hmac.new(app_secret().encode(), f"{media_id}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def media_url(media_id: str) -> str:
    # Expiry rounded to the hour: the URL stays stable between refetches, so browsers can cache the image.
    exp = (int(time.time()) // 3600 + 1) * 3600 + URL_TTL_S
    return f"{_public_base()}/api/v1/uploads/{media_id}?exp={exp}&sig={_signature(media_id, exp)}"


def check_signature(media_id: str, exp: int, sig: str) -> str | None:
    """None when valid, otherwise why not: 'invalid' or 'expired'."""
    if not hmac.compare_digest(_signature(media_id, exp), sig):
        return "invalid"
    return "expired" if exp < time.time() else None


def object_name(media_id: str, now: datetime) -> str:
    return f"{now:%Y}/{now:%m}/{media_id}.webp"
