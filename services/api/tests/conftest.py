"""Test harness: isolated SQLite DB, no scheduler, lexical embeddings (no model download), seeded demo accounts."""
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="jv-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{TMP}/test.db"
os.environ.update(ENABLE_SCHEDULER="false", USE_EMBEDDINGS="false", UPLOAD_DIR=f"{TMP}/uploads", DEMO_MODE="true",
                  WHISPER_MODEL="", TRANSLATE_MODEL="", PHOTO_MODEL="", INDICTRANS="false", TTS="false", USE_FINETUNED_ROUTER="false")   # router-specific tests below cover the fine-tuned model
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "ml"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def seeded(client):
    import seed_db
    seed_db.main(quick=True, n_grievances=160)
    return True


RENAMED = {"sunitha.electrical": "sunitha.lights"}


def token(client, who):
    """Sign in a seeded demo account and return a Bearer header for it. Accepts a username or the old
    `name@domain` form. The shared client's cookie jar is cleared so each request acts only as its header says."""
    import seed_db
    from app.core.ratelimit import limiter
    limiter.reset()                  # tests sign in far more often than the per-minute login limit allows
    user = who.split("@")[0]
    user = RENAMED.get(user, user)
    r = client.post("/api/v1/auth/login", json={"username": user, "password": seed_db.password_for(user)})
    assert r.status_code == 200, r.text
    tok = r.cookies.get("session") or client.cookies.get("session")
    client.cookies.clear()
    return {"Authorization": f"Bearer {tok}"}
