"""Single-process deployment: the FastAPI app plus the built web app on one origin.

Run from the repository root:
    uvicorn serve:app --app-dir deploy --host 0.0.0.0 --port 7860 --proxy-headers --forwarded-allow-ips "*"

WEB_DIST points at the Vite build (default apps/web/dist). /api/*, /docs and the API's own routes are untouched;
any other path serves a built file if one exists, otherwise index.html (client-side routing).
"""
import os
import sys
from pathlib import Path

from fastapi.responses import FileResponse, JSONResponse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from app.main import app  # noqa: E402

DIST = Path(os.environ.get("WEB_DIST", ROOT / "apps" / "web" / "dist")).resolve()
INDEX = DIST / "index.html"

# The API answers GET / with a JSON banner; on the deployed site / is the web app.
app.router.routes = [r for r in app.router.routes if not (getattr(r, "path", None) == "/" and "GET" in (getattr(r, "methods", None) or ()))]

_NO_CACHE = {"Cache-Control": "no-cache"}
_IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}


@app.get("/{full_path:path}", include_in_schema=False)
def web(full_path: str):
    if full_path.startswith(("api/", "docs")):
        return JSONResponse({"error": {"code": "not_found", "message": "Not found."}}, status_code=404)
    if full_path:
        f = (DIST / full_path).resolve()
        if f.is_relative_to(DIST) and f.is_file():
            headers = _IMMUTABLE if full_path.startswith("assets/") else _NO_CACHE
            return FileResponse(f, headers=headers)
    return FileResponse(INDEX, headers=_NO_CACHE)
