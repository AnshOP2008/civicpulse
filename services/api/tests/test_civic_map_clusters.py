"""Citizen map, complaint clusters ("N people reported this", officer view, resolve fan-out) and the ward scorecard."""
import secrets
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import select

from app.core import clock
from app.core.db import session_scope
from app.models import Grievance, Notification, Post, Profile, Supporter
from app.pipeline import clusters, scorecard
from app.refdata import haversine_m
from app.routers import civic

from .conftest import token
from .test_p4_admin import _png, _upload

# A spot far from every seeded complaint, so only the rows made here can cluster.
BASE = (17.6100, 78.6100)


def _off(dlat_m=0.0, dlng_m=0.0):
    return BASE[0] + dlat_m / 111_000, BASE[1] + dlng_m / 106_000


def _mk(db, *, cat="roads", at=(0, 0), days_ago=1.0, status="assigned", citizen=None, support=1, private=False,
        ward_id="W-KKP-01", officer=None, base=None):
    gid = f"GRV-T-{secrets.token_hex(4).upper()}"
    lat, lng = _off(*at) if base is None else (base[0] + at[0] / 111_000, base[1] + at[1] / 106_000)
    created = clock.now() - timedelta(days=days_ago)
    db.add(Grievance(id=gid, citizen_id=citizen, description_original="x", description_masked="x", description_en="pothole",
                     title={"original": "Pothole", "en": "Pothole"}, formal_text={"en": "pothole"}, summary_en="pothole",
                     category=cat, routing={"department": cat}, status=status, lat=lat, lng=lng, ward_id=ward_id,
                     zone="Kukatpally", sla_hours=96, sla_due_at=created + timedelta(hours=96), support_count=support,
                     is_private=private, assigned_officer_id=officer, created_at=created, updated_at=created))
    db.flush()
    return gid


def test_cluster_rules_radius_window_category(client, seeded):
    with session_scope() as db:
        a = _mk(db, days_ago=20, support=2)
        b = _mk(db, at=(120, 0), days_ago=18)
        c = _mk(db, at=(0, 150), days_ago=13, support=3)
        far = _mk(db, at=(450, 0), days_ago=18)                # > 200 m from the primary
        late = _mk(db, at=(10, 0), days_ago=5)                 # filed 15 days after the primary
        other = _mk(db, cat="water", at=(5, 5), days_ago=19)   # different category
        rej = _mk(db, at=(5, 0), days_ago=19, status="rejected")
        g = db.get(Grievance, b)
        members = [m.id for m in clusters.cluster_of(db, g)]
        assert members == [a, b, c]                          # primary (oldest) first
        assert clusters.people(clusters.cluster_of(db, g)) == 6
        for x in (far, late, other, rej):
            assert x not in members
        assert clusters.cluster_of(db, db.get(Grievance, rej))[0].id == rej


def test_primary_is_the_parent_not_an_older_merged_member(client, seeded):
    with session_scope() as db:
        old = _mk(db, at=(0, 24000), days_ago=6, status="merged")
        parent = _mk(db, at=(30, 24000), days_ago=4, support=5)
        c = clusters.cluster_of(db, db.get(Grievance, old))
        assert [m.id for m in c] == [parent, old] and clusters.people(c) == 5


def test_merged_members_count_once_through_their_parent():
    rows = [SimpleNamespace(status="assigned", support_count=4), SimpleNamespace(status="merged", support_count=3)]
    assert clusters.people(rows) == 4


def test_cluster_endpoint_counts_public_ids_only_for_gov(client, seeded):
    with session_scope() as db:
        p = _mk(db, at=(0, 3000), days_ago=4)
        _mk(db, at=(50, 3000), days_ago=2, support=2)
        priv = _mk(db, at=(0, 6000), private=True)
    r = client.get(f"/api/v1/grievances/{p}/cluster")
    assert r.status_code == 200
    body = r.json()
    assert body["people"] == 3 and body["complaints"] == 2 and body["is_primary"] is True
    assert "member_ids" not in body and body["radius_m"] == clusters.RADIUS_M
    assert client.get(f"/api/v1/grievances/{priv}/cluster").status_code == 404
    gov = client.get(f"/api/v1/grievances/{p}/cluster", headers=token(client, "ravi.roads")).json()
    assert len(gov["member_ids"]) == 2 and gov["primary_id"] == p


def test_officer_sees_one_cluster_with_its_count(client, seeded):
    with session_scope() as db:
        ravi = db.execute(select(Profile).where(Profile.username == "ravi.roads")).scalar_one()
        ward = ravi.ward_ids[0]
        p = _mk(db, at=(0, 9000), days_ago=3, ward_id=ward)
        m1 = _mk(db, at=(30, 9000), days_ago=2, ward_id=ward)
        m2 = _mk(db, at=(-40, 9020), days_ago=1, ward_id=ward, support=2)
    rows = client.get("/api/v1/officer/clusters", headers=token(client, "ravi.roads")).json()
    mine = [c for c in rows if c["primary_id"] == p]
    assert len(mine) == 1
    c = mine[0]
    assert c["complaints"] == 3 and c["people"] == 4 and c["category"] == "roads"
    assert sorted(c["unmerged_ids"]) == sorted([m1, m2])
    assert all(r["category"] == "roads" for r in rows)       # an officer only sees their department
    assert client.get("/api/v1/officer/clusters", headers=token(client, "lakshmi")).status_code == 403


def test_resolving_the_primary_notifies_every_member_and_supporter(client, seeded):
    with session_scope() as db:
        ravi = db.execute(select(Profile).where(Profile.username == "ravi.roads")).scalar_one()
        lak = db.execute(select(Profile).where(Profile.username == "lakshmi")).scalar_one()
        imr = db.execute(select(Profile).where(Profile.username == "imran")).scalar_one()
        ward = ravi.ward_ids[0]
        p = _mk(db, at=(0, 12000), days_ago=3, ward_id=ward, status="in_progress", officer=ravi.id)
        m = _mk(db, at=(60, 12000), days_ago=2, ward_id=ward, citizen=lak.id)
        db.add(Supporter(grievance_id=m, user_key=imr.id))                     # "+1 / me too" on a member
        db.add(Supporter(grievance_id=p, user_key="ip:127.0.0.1"))             # guests have no inbox
        lak_id, imr_id = lak.id, imr.id
    ravi_h = token(client, "ravi.roads")
    proof = _upload(client, ravi_h, _png((20, 160, 90), 909), "resolution_proof")
    r = client.post(f"/api/v1/officer/grievances/{p}/resolve", headers=ravi_h, json={"media_ids": [proof], "note": "fixed"})
    assert r.status_code == 200, r.text
    with session_scope() as db:
        got = db.execute(select(Notification).where(Notification.dedupe_key == f"cluster_resolved:{p}:0")).scalars().all()
        assert {n.user_id for n in got} == {lak_id, imr_id}
        imr_n = next(n for n in got if n.user_id == imr_id)
        assert imr_n.title["lang"] == "hi" and "ठीक" in imr_n.title["original"]   # Imran's language is Hindi
        assert "2 people" in imr_n.body["en"]
        # Running the fan-out again for the same resolution sends nothing new.
        assert clusters.notify_resolved(db, db.get(Grievance, p)) == 0


def test_duplicate_matches_carry_the_cluster_people_count(client, seeded):
    from app.ml import embeddings
    from app.pipeline import duplicates
    with session_scope() as db:
        p = _mk(db, at=(0, 15000), days_ago=3, support=2)
        _mk(db, at=(40, 15000), days_ago=2, support=3)
        for gid in (p,):
            g = db.get(Grievance, gid)
            g.embedding, g.embedding_kind = embeddings.embed("pothole"), embeddings.mode()
        lat, lng = _off(0, 15000)
        out = duplicates.find(db, embeddings.embed("pothole"), lat, lng, "roads")
        mine = next(x for x in out if x["grievance_id"] == p)
        assert mine["people"] == 5


def test_civic_map_privacy_filters_and_ward_counts(client, seeded):
    with session_scope() as db:
        pub = _mk(db, at=(0, 18000), days_ago=2, ward_id="W-KKP-01")
        priv = _mk(db, at=(0, 18100), days_ago=2, private=True)
        done = _mk(db, at=(0, 18200), days_ago=2, status="closed", ward_id="W-KKP-01")
        lak = db.execute(select(Profile).where(Profile.username == "lakshmi")).scalar_one()
        post = Post(author_id=lak.id, kind="flagged", status="open", category="roads", text="Broken footpath here",
                    lat=17.44123456, lng=78.34987654)
        db.add(post)
        db.flush()
        post_id = post.id
        true_lat, true_lng = db.get(Grievance, pub).lat, db.get(Grievance, pub).lng
    civic._cache.clear()
    body = client.get("/api/v1/public/civic-map", params={"days": 30}).json()
    by_id = {i["id"]: i for i in body["items"]}
    assert pub in by_id and priv not in by_id and post_id in by_id
    item = by_id[pub]
    assert set(item) >= {"kind", "lat", "lng", "category", "status", "title", "people"}
    assert not {"citizen_id", "description_original", "description_en", "name", "author"} & set(item)
    d = haversine_m(true_lat, true_lng, item["lat"], item["lng"])
    assert 0 < d <= 110                                    # shifted, but never more than ~75 m per axis
    second = client.get("/api/v1/public/civic-map", params={"days": 31}).json()
    assert next(i for i in second["items"] if i["id"] == pub)["lat"] == item["lat"]   # stable, not re-randomised
    p = by_id[post_id]
    assert p["kind"] == "post" and p["lat"] == 17.4412 and "author" not in p
    assert any(w["ward_id"] == "W-KKP-01" and w["count"] >= 2 for w in body["wards"])
    civic._cache.clear()
    res = client.get("/api/v1/public/civic-map", params={"status": "resolved", "category": "roads", "days": 30}).json()
    ids = {i["id"] for i in res["items"]}
    assert done in ids and pub not in ids and post_id not in ids
    assert all(i["category"] == "roads" and i["status_group"] == "resolved" for i in res["items"])
    assert client.get("/api/v1/public/civic-map", params={"status": "bogus"}).status_code == 422


def _row(status, hours=None, sla_h=96, reopen=0, gid="g"):
    created = clock.now() - timedelta(days=5)
    done = created + timedelta(hours=hours) if hours is not None else None
    return SimpleNamespace(id=gid, status=status, created_at=created, resolved_at=done, closed_at=None,
                           sla_due_at=created + timedelta(hours=sla_h), reopen_count=reopen)


def test_scorecard_metrics_are_exact():
    rows = [_row("assigned", gid="a"), _row("in_progress", gid="b"), _row("closed", 10, gid="c"),
            _row("closed", 30, gid="d", reopen=1), _row("resolved_pending_verification", 200, gid="e")]
    m = scorecard.metrics(rows, appealed={"d"})
    assert (m["total"], m["open"], m["resolved"]) == (5, 2, 3)
    assert m["median_hours"] == 30.0
    assert m["within_sla_pct"] == 66.7                    # 2 of 3 resolved within the 96 h SLA
    assert m["reopen_rate_pct"] == 20.0 and m["appeal_rate_pct"] == 20.0
    assert m["low_sample"] is False
    empty = scorecard.metrics([], set())
    assert empty["median_hours"] is None and empty["within_sla_pct"] is None and empty["low_sample"] is True


def test_scorecard_endpoint_is_public_and_windowed(client, seeded):
    civic._cache.clear()
    r30 = client.get("/api/v1/public/scorecard", params={"days": 30}).json()
    r90 = client.get("/api/v1/public/scorecard", params={"days": 90}).json()
    assert r30["basis"] == "app_data_only" and r30["by"] == "ward"
    assert len(r30["rows"]) >= 30 and r90["overall"]["total"] >= r30["overall"]["total"]
    assert sum(x["total"] for x in r30["rows"]) == r30["overall"]["total"]
    deps = client.get("/api/v1/public/scorecard", params={"days": 90, "by": "department", "ward": "W-KKP-01"}).json()
    assert {x["id"] for x in deps["rows"]} >= {"roads", "water"}
    assert client.get("/api/v1/public/scorecard", params={"days": 60}).status_code == 422
    with session_scope() as db:
        _mk(db, at=(0, 21000), days_ago=1, private=True, ward_id="W-KKP-02")
    civic._cache.clear()
    after = client.get("/api/v1/public/scorecard", params={"days": 30}).json()
    k2 = lambda d: next(x for x in d["rows"] if x["id"] == "W-KKP-02")["total"]   # noqa: E731
    assert k2(after) == k2(r30)                             # private complaints never enter the public scorecard


# ---------- city & ward score (councillors, mayor etc. are made-up demo names)


def test_score_is_the_documented_mix_and_graded():
    m = {"total": 10, "resolved": 8, "within_sla_pct": 75.0, "median_hours": 48.0, "reopen_rate_pct": 10.0,
         "low_sample": False}
    assert scorecard.score_parts(m) == {"fixed": 80.0, "on_time": 75.0, "speed": 100.0, "stays_fixed": 90.0}
    assert scorecard.score(m) == round(0.4 * 80 + 0.35 * 75 + 0.15 * 100 + 0.1 * 90)          # 82
    assert scorecard.grade(82) == "good" and scorecard.grade(75) == "average" and scorecard.grade(69) == "attention"
    slow = {**m, "median_hours": 336.0}
    assert scorecard.score_parts(slow)["speed"] == 0.0                                          # 14 days: no speed marks
    assert scorecard.score({**m, "low_sample": True}) is None                                   # < 5 complaints: no score
    assert scorecard.trend(80, 70) == "up" and scorecard.trend(70, 80) == "down" and scorecard.trend(72, 70) == "same"
    assert scorecard.trend(80, None) is None


def test_scorecard_names_the_city_officials_and_ward_councillors(client, seeded):
    civic._cache.clear()
    r = client.get("/api/v1/public/scorecard", params={"days": 365}).json()
    assert r["days"] == 365
    assert [o["role"] for o in r["city"]["officials"]] == ["mayor", "deputy_mayor", "commissioner"]
    assert r["city"]["total"] == r["overall"]["total"] and r["city"]["score"] == r["overall"]["score"]
    wards = [x for x in r["rows"] if x["id"].startswith("W-")]
    assert len(wards) == 30 and all(x["councillor"] for x in wards)
    for x in wards:
        if x["score"] is not None:
            assert 0 <= x["score"] <= 100 and x["grade"] in ("good", "average", "attention")
        else:
            assert x["low_sample"]


def test_ward_page_has_months_and_top_problems(client, seeded):
    civic._cache.clear()
    d = client.get("/api/v1/public/scorecard/wards/W-KKP-01", params={"days": 365}).json()
    assert d["councillor"] and d["id"] == "W-KKP-01"
    assert sum(m["filed"] for m in d["months"]) == d["total"]
    assert sum(p["count"] for p in d["top_problems"]) <= d["total"]
    assert client.get("/api/v1/public/scorecard/wards/W-NOPE-99").status_code == 404
    assert client.get("/api/v1/public/scorecard/wards/W-KKP-01", params={"days": 7}).status_code == 422
