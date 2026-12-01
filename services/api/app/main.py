"""API — FastAPI app, CORS, routers, startup warm-up, scheduler."""
import logging
import re
import sys
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from . import __version__
from .core import errors, storage
from .core.config import APP_NAME, REPO_DIR, get_settings
from .core.db import create_all, engine, session_scope
from .core.ratelimit import limiter

logging.basicConfig(level=logging.INFO, format='{"t":"%(asctime)s","lvl":"%(levelname)s","log":"%(name)s","msg":"%(message)s"}')
logging.getLogger("httpx").setLevel(logging.WARNING)     # its INFO lines carry full request URLs


class _RedactQuerySecrets(logging.Filter):
    """Access log lines carry the full path: hide guest ticket PINs (?pin=) and photo-link signatures (&sig=)."""
    SECRET = re.compile(r"\b((?:pin|sig)=)[^&\s\"]+")

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(self.SECRET.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        return True


logging.getLogger("uvicorn.access").addFilter(_RedactQuerySecrets())
log = logging.getLogger("app")


def _warm():
    from .ml import classifier, embeddings
    classifier.load()
    embeddings.load()
    embeddings.embed("warm up")
    _auto_seed()
    log.info("warm-up done: classifier=%s embeddings=%s", classifier.available(), embeddings.mode())


def _auto_seed():
    """An empty SQLite file is seeded so the demo works from the first request."""
    if not (get_settings().auto_seed and engine.dialect.name == "sqlite"):
        return
    from sqlalchemy import func, select

    from .models import Profile
    with session_scope() as db:
        if db.scalar(select(func.count()).select_from(Profile)):
            return
    sys.path.insert(0, str(REPO_DIR / "ml"))
    import seed_db
    seed_db.main(quick=True)
    log.info("auto-seeded the demo city")


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_all()
    from .core import settings_store
    settings_store.load_clock()
    threading.Thread(target=_warm, daemon=True).start()
    sched = None
    if get_settings().enable_scheduler:
        from .jobs.scheduler import start
        sched = start()
    yield
    if sched:
        sched.shutdown(wait=False)


app = FastAPI(title=f"{APP_NAME} API", version=__version__, lifespan=lifespan,
              description="Community feed, voice grievances with automatic routing, and climate intelligence.",
              docs_url="/docs", openapi_url="/api/v1/openapi.json")
app.state.limiter = limiter
errors.install(app)


@app.exception_handler(RateLimitExceeded)
async def _rl(_: Request, e: RateLimitExceeded):
    return JSONResponse({"error": {"code": "rate_limited", "message": "Too many requests. Please wait a minute and try again.",
                                   "details": str(e.detail)}}, status_code=429)


@app.middleware("http")
async def _remember_request_base(request: Request, call_next):
    storage.request_base.set(str(request.base_url).rstrip("/"))
    return await call_next(request)


app.add_middleware(CORSMiddleware, allow_origins=get_settings().origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

from .routers import admin, auth, citizen, climate, feed, live, meta, officer  # noqa: E402

for r in (meta.router, auth.router, citizen.router, feed.router, climate.router, officer.router, admin.router, live.router):
    app.include_router(r, prefix="/api/v1")

from .routers import civic, help as help_router, opendata  # noqa: E402  (citizen map, clusters, scorecard; open data + Open311)

app.include_router(civic.router, prefix="/api/v1")
app.include_router(opendata.router, prefix="/api/v1")
app.include_router(help_router.router, prefix="/api/v1")


@app.get("/")
def root():
    return {"name": f"{APP_NAME} API", "version": __version__, "docs": "/docs", "health": "/api/v1/health"}
