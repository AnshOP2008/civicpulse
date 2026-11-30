"""Regression: simultaneous submissions must get distinct complaint ids (found by scripts/loadtest.py)."""
from concurrent.futures import ThreadPoolExecutor


def test_next_id_unique_before_commit(client):
    from app.core.db import SessionLocal
    from app.pipeline.workflow import next_id
    dbs = [SessionLocal() for _ in range(8)]
    try:
        with ThreadPoolExecutor(8) as ex:
            ids = list(ex.map(next_id, dbs))      # nothing committed in between, like overlapping requests
    finally:
        for d in dbs:
            d.close()
    assert len(set(ids)) == len(ids)


def test_parallel_submissions_all_succeed(client, seeded):
    from .conftest import token
    h = token(client, "lakshmi")
    draft = client.post("/api/v1/grievances/analyze", headers=h,
                        json={"text": "Street light not working near the bus stop, Kukatpally", "ui_lang": "en"}).json()

    def submit(_):
        return client.post("/api/v1/grievances", headers=h,
                           json={"draft": draft, "media_ids": [], "is_anonymous": False, "is_private": False}).status_code

    with ThreadPoolExecutor(6) as ex:
        codes = list(ex.map(submit, range(6)))
    assert all(c < 400 for c in codes), codes
