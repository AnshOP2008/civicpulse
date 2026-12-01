"""Accounts, community feed, inbox, points, live events, climate (provider failures, flood features, drought,
alert engine) and the speech endpoint."""
import io
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from PIL import Image

API = "/api/v1"


def new_user(client, lang="en"):
    """A fresh client with its own cookie jar, signed up as a new citizen."""
    from app.main import app
    from app.core.ratelimit import limiter
    limiter.reset()
    c = TestClient(app)
    name = f"t{uuid.uuid4().hex[:10]}"
    r = c.post(f"{API}/auth/signup", json={"username": name, "password": "secret12", "name": name.title(),
                                            "preferred_language": lang})
    assert r.status_code == 201, r.text
    return c, r.json()["profile"]


# ---------------------------------------------------------------- accounts
def test_signup_login_logout_and_cookie(client, seeded):
    c, prof = new_user(client)
    assert prof["role"] == "citizen" and c.get(f"{API}/me").json()["username"] == prof["username"]
    cookie = c.cookies.get("session")
    assert cookie, "session cookie missing"
    assert c.post(f"{API}/auth/logout").status_code == 200
    assert c.get(f"{API}/me").status_code == 401
    assert c.post(f"{API}/auth/login", json={"username": prof["username"], "password": "wrong"}).status_code == 401
    assert c.post(f"{API}/auth/login", json={"username": prof["username"].upper(), "password": "secret12"}).status_code == 200
    assert c.get(f"{API}/me").status_code == 200


def test_signup_rejects_taken_and_bad_usernames(client, seeded):
    c, prof = new_user(client)
    from app.core.ratelimit import limiter
    limiter.reset()
    assert c.post(f"{API}/auth/signup", json={"username": prof["username"], "password": "secret12", "name": "x"}).status_code == 409
    assert c.post(f"{API}/auth/signup", json={"username": "has space", "password": "secret12", "name": "x"}).status_code == 422
    assert c.post(f"{API}/auth/signup", json={"username": "okname", "password": "", "name": "x"}).status_code == 422
    # demo app: no minimum length, so the password may equal a short username
    assert c.post(f"{API}/auth/signup", json={"username": "bobby", "password": "bobby", "name": "Bobby"}).status_code == 201


def test_passwords_are_hashed():
    from app.core.security import hash_password, verify_password
    h = hash_password("secret12")
    assert "secret12" not in h and h.startswith("scrypt$")
    assert verify_password("secret12", h) and not verify_password("secret13", h) and not verify_password("x", None)


def test_signup_cannot_choose_a_role(client, seeded):
    from app.main import app
    from app.core.ratelimit import limiter
    limiter.reset()
    c = TestClient(app)
    r = c.post(f"{API}/auth/signup", json={"username": f"r{uuid.uuid4().hex[:8]}", "password": "secret12", "name": "R", "role": "admin"})
    assert r.status_code == 201 and r.json()["profile"]["role"] == "citizen"


def test_home_area_update(client, seeded):
    c, _ = new_user(client)
    me = c.patch(f"{API}/me", json={"home_lat": 17.49, "home_lng": 78.41, "home_label": "Kukatpally", "preferred_language": "hi"}).json()
    assert me["home"] == {"lat": 17.49, "lng": 78.41, "label": "Kukatpally"} and me["preferred_language"] == "hi"


# ---------------------------------------------------------------- feed
def _photo(c):
    buf = io.BytesIO()
    Image.new("RGB", (640, 480), (40, 120, 60)).save(buf, "JPEG")
    r = c.post(f"{API}/uploads", files={"file": ("p.jpg", buf.getvalue(), "image/jpeg")}, data={"purpose": "post"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_post_like_comment_and_notifications(client, seeded):
    a, pa = new_user(client)
    b, pb = new_user(client, lang="hi")
    post = a.post(f"{API}/posts", json={"kind": "flagged", "text": "Garbage dumped near the lake", "category": "waste",
                                         "location": {"lat": 17.44, "lng": 78.39, "place": "Lake road"},
                                         "media_ids": [_photo(a)]})
    assert post.status_code == 201, post.text
    p = post.json()
    assert p["status"] == "open" and len(p["photos"]) == 1 and p["is_mine"] and p["author"]["username"] == pa["username"]
    assert b.post(f"{API}/posts/{p['id']}/like").json() == {"liked": True, "like_count": 1}
    assert b.post(f"{API}/posts/{p['id']}/like").json() == {"liked": False, "like_count": 0}
    assert b.post(f"{API}/posts/{p['id']}/like").json()["liked"] is True          # liking again: no second notification
    c = b.post(f"{API}/posts/{p['id']}/comments", json={"text": "मैंने भी देखा"})
    assert c.status_code == 201 and c.json()["text"] == "मैंने भी देखा"
    inbox = a.get(f"{API}/notifications", params={"group": "social"}).json()
    types = [n["type"] for n in inbox["items"]]
    assert types.count("like") == 1 and types.count("comment") == 1 and inbox["unread"] >= 2
    assert all(n["link"] == f"/app/posts/{p['id']}" for n in inbox["items"])
    detail = b.get(f"{API}/posts/{p['id']}").json()
    assert detail["liked"] and detail["like_count"] == 1 and detail["comment_count"] == 1 and not detail["is_mine"]
    # the author marks it solved: the fan who engaged is told, once
    assert a.post(f"{API}/posts/{p['id']}/status", json={"status": "solved"}).json()["status"] == "solved"
    a.post(f"{API}/posts/{p['id']}/status", json={"status": "open"})
    a.post(f"{API}/posts/{p['id']}/status", json={"status": "solved"})
    fan = [n["type"] for n in b.get(f"{API}/notifications").json()["items"]]
    assert fan.count("post_status") == 1
    # only the author can change the status or delete
    assert b.post(f"{API}/posts/{p['id']}/status", json={"status": "open"}).status_code == 403
    assert b.delete(f"{API}/posts/{p['id']}").status_code == 403
    assert a.delete(f"{API}/posts/{p['id']}").status_code == 200
    assert b.get(f"{API}/posts/{p['id']}").status_code == 404


def test_someone_elses_photo_cannot_be_attached(client, seeded):
    a, _ = new_user(client)
    b, _ = new_user(client)
    mid = _photo(a)
    r = b.post(f"{API}/posts", json={"kind": "flagged", "text": "Not my photo", "media_ids": [mid]})
    assert r.status_code == 422


def test_feed_filters_and_paging(client, seeded):
    a, pa = new_user(client)
    a.post(f"{API}/posts", json={"kind": "solved", "text": "Cleaned the park corner", "category": "greenery",
                                 "location": {"lat": 17.3616, "lng": 78.4747}})
    mine = a.get(f"{API}/posts", params={"filter": "mine"}).json()
    assert mine["total"] == 1 and mine["items"][0]["author"]["id"] == pa["id"]
    solved = a.get(f"{API}/posts", params={"filter": "solved"}).json()["items"]
    assert solved and all(x["kind"] == "solved" or x["status"] == "solved" for x in solved)
    near = a.get(f"{API}/posts", params={"filter": "near", "lat": 17.3616, "lng": 78.4747}).json()["items"]
    assert any(x["text"] == "Cleaned the park corner" for x in near)
    far = a.get(f"{API}/posts", params={"filter": "near", "lat": 28.61, "lng": 77.21}).json()["items"]   # Delhi
    assert all(x["text"] != "Cleaned the park corner" for x in far)
    assert a.get(f"{API}/posts", params={"filter": "near"}).status_code == 422
    page = a.get(f"{API}/posts", params={"page_size": 5}).json()
    assert len(page["items"]) <= 5 and page["total"] >= len(page["items"])
    assert client.get(f"{API}/posts", params={"filter": "mine"}).status_code == 401


def test_points_are_capped_per_day(client, seeded):
    a, _ = new_user(client)
    for i in range(5):
        assert a.post(f"{API}/posts", json={"kind": "update", "text": f"Update number {i}"}).status_code == 201
    prog = a.get(f"{API}/me/progress").json()
    assert prog["total_points"] == 3 * 5            # 5 points per post, at most 3 rewarded per day
    assert prog["stats"]["posts"] == 5 and any(b["earned"] for b in prog["badges"])


def test_live_events_signal_new_notifications(client, seeded):
    a, pa = new_user(client)
    b, _ = new_user(client)
    cur = a.get(f"{API}/live/events").json()["cursor"]
    p = a.post(f"{API}/posts", json={"kind": "flagged", "text": "Broken bench in the park"}).json()
    b.post(f"{API}/posts/{p['id']}/like")
    ev = a.get(f"{API}/live/events", params={"after": cur}).json()
    assert any(e["kind"] == "notification" and e["audience"] == f"user:{pa['id']}" for e in ev["events"])
    other = b.get(f"{API}/live/events", params={"after": cur}).json()
    assert not any(e["audience"] == f"user:{pa['id']}" for e in other["events"])     # never someone else's


# ---------------------------------------------------------------- climate
def test_climate_summary_reports_unavailable_instead_of_numbers(client, monkeypatch):
    from app.climate import providers

    def down(*a, **k):
        raise OSError("network down")
    monkeypatch.setattr(providers, "fetch_json", down)
    providers._cache.clear()
    s = client.get(f"{API}/climate/summary", params={"lat": 17.1, "lng": 78.1}).json()
    for k in ("weather", "air", "river"):
        assert s[k]["available"] is False and "current" not in s[k] and s[k]["error"]
    assert s["warnings"] == []
    providers._cache.clear()


def test_forecast_warning_rules():
    from app.climate.service import aqi_band, forecast_warnings
    days = [{"date": "2026-07-01", "rain_mm": 120.0, "gust_max": 70, "t_max": 41},
            {"date": "2026-07-02", "rain_mm": 3.0, "gust_max": 20, "t_max": 33}]
    hours = [{"time": "2026-07-01T15:00", "weather_code": 95}]
    kinds = sorted(w["kind"] for w in forecast_warnings(days, hours))
    assert kinds == ["heat", "heavy_rain", "storm", "wind"]
    heavy = next(w for w in forecast_warnings(days, hours) if w["kind"] == "heavy_rain")
    assert heavy["severity"] == "high" and "Very heavy" in heavy["title"]["en"] and heavy["title"]["hi"]
    assert forecast_warnings([{"date": "d", "rain_mm": 10, "gust_max": 10, "t_max": 30}], []) == []
    assert aqi_band(42)["key"] == "good" and aqi_band(151)["key"] == "unhealthy" and aqi_band(None) is None


def test_flood_features_match_training_definitions_and_refuse_gaps():
    from app.climate import flood
    today = date(2026, 7, 20)
    days = [date.fromordinal(today.toordinal() - i).isoformat() for i in range(16)]
    inputs = {"rain": {d: float(i + 1) for i, d in enumerate(days)},          # today 1 mm, yesterday 2 mm, ...
              "soil": {d: 0.30 - 0.01 * i for i, d in enumerate(days)},
              "discharge": {d: 100.0 - 10 * i for i, d in enumerate(days)}}
    values, f = flood.features_for(inputs, today)
    assert f["precip_roll_1d"] == 1 and f["precip_roll_3d"] == 1 + 2 + 3 and f["precip_roll_14d"] == sum(range(1, 15))
    assert f["river_discharge"] == 100 and f["river_discharge_lag_3d"] == 70 and f["river_discharge_diff_1d"] == 10
    assert f["soil_moisture_diff_3d"] == pytest.approx(0.03) and f["month"] == 7 and len(values) == 12
    out = flood.predict("nizamabad", values)
    assert set(out) == {"24h", "48h", "72h"} and all(0 <= h["probability"] <= 1 for h in out.values())
    assert all(len(h["factors"]) == 3 and h["risk"] in ("low", "medium", "high") for h in out.values())
    del inputs["discharge"][days[2]]
    with pytest.raises(ValueError):
        flood.features_for(inputs, today)


def test_flood_risk_bands_and_stored_metrics():
    from app.climate import flood
    assert [flood.risk_level(p) for p in (0.1, 0.3, 0.59, 0.6, 1.0)] == ["low", "medium", "medium", "high", "high"]
    m = flood.metrics()
    assert {r["Horizon"] for r in m} == {"24h", "48h", "72h"} and all(0 < r["Recall"] <= 1 for r in m)


def test_drought_spi_and_class():
    import numpy as np
    from app.climate.drought import classify, spi
    sample = np.array([10, 20, 30, 40, 50, 60, 70], dtype=float)
    assert spi(5, sample) < spi(40, sample) < spi(90, sample)
    assert spi(5, np.array([1.0, 2.0])) is None                              # too little baseline: no score
    assert classify(-1.6, 0.2) == "Severe" and classify(-1.2, None) == "Moderate" and classify(0.4, -0.5) == "Normal"


def test_alert_engine_notifies_once(client, seeded, monkeypatch):
    from app.climate import alert_engine as ae
    from app.core.db import session_scope
    d = {"id": "nizamabad", "name": {"en": "Nizamabad", "hi": "निज़ामाबाद"}, "lat": 18.67, "lng": 78.09, "available": True,
         "horizons": {"72h": {"probability": 0.8, "risk": "high",
                              "factors": [{"label": {"en": "River flow today", "hi": "नदी"}}, {"label": {"en": "Rain", "hi": "बारिश"}}]}}}
    monkeypatch.setattr(ae.flood, "forecast_all", lambda: {"districts": [d]})
    monkeypatch.setattr(ae.service, "summarize", lambda lat, lng: {"warnings": []})
    monkeypatch.setattr(ae, "official_for", lambda lat, lng: {"alerts": [
        {"id": "x1", "event": "Heavy rain", "headline": "Heavy rain warning", "relevant": True, "active": True},
        {"id": "x2", "event": "Cyclone", "headline": "Elsewhere", "relevant": False, "active": True}]})
    with session_scope() as db:
        first = ae.run(db)
    with session_scope() as db:
        second = ae.run(db)
    assert first["flood"] > 0 and first["official"] > 0 and second == {}


# ---------------------------------------------------------------- speech
def test_transcribe_is_501_when_disabled(client):
    r = client.post(f"{API}/speech/transcribe", files={"audio": ("a.webm", b"0" * 100, "audio/webm")})
    assert r.status_code == 501 and r.json()["error"]["code"] == "not_configured"


def test_aqi_model_artifacts_and_selection():
    """The shipped metrics come from the training run; selection is by validation error only."""
    from app.climate import aqi_model
    info = aqi_model.info()
    assert info["available"] and set(info["chosen"]) == {"24h", "48h", "72h"}
    for h in ("24h", "48h", "72h"):
        val = {m: info["results"][m]["val"][h]["mae"] for m in ("lightgbm", "gru")}
        assert info["chosen"][h] == min(val, key=val.get)
        best = info["results"][info["chosen"][h]]["test"][h]["mae"]
        assert best < info["results"]["baselines"]["persistence"]["test"][h]["mae"]


def test_aqi_model_refuses_locations_outside_telangana():
    from app.climate import aqi_infer
    assert aqi_infer.forecast(28.61, 77.21)["available"] is False          # Delhi


def test_gru_needs_a_complete_window():
    import pandas as pd
    from app.climate import aqi_infer
    st = aqi_infer._load()
    if st["gru"] is None:
        pytest.skip("no GRU selected")
    frame = pd.DataFrame({c: [1.0] * 10 for c in st["gru"]["cols"]})       # 10 hours < 168
    assert aqi_infer._gru_predict(st, frame, 0) is None


def test_finetuned_router_loads_calibrated_and_scores_on_held_out_set():
    """The shipped fine-tuned router (when its weights are present) reproduces its recorded test accuracy."""
    import json
    from app.ml import classifier
    if not (classifier.FT_DIR / "model.safetensors").exists():
        pytest.skip("fine-tuned weights not present")
    m = classifier.FineTuned(classifier.FT_DIR)
    assert m.temperature < 1.0                                    # calibration fitted on validation is applied
    rows = [json.loads(line) for line in (classifier.MODELS_DIR.parents[1] / "data/eval/handwritten_enhi.jsonl")
            .read_text(encoding="utf-8").splitlines() if line.strip()]
    probs = m.predict_proba([r["text"] for r in rows])
    acc = sum(m.classes_[p.argmax()] == r["category"] for p, r in zip(probs, rows, strict=False)) / len(rows)
    assert acc >= 0.85 and abs(probs.sum(1) - 1).max() < 1e-4


def test_deployment_reports_reduced_features(client):
    # The test server runs without the embedding model and without Whisper, like the free hosted demo.
    d = client.get(f"{API}/meta/deployment").json()
    assert d["light"] is True and set(d["limits"]) == {"routing", "speech", "translate", "photo", "tts"} and d["repo_url"].startswith("https://")


def test_demo_accounts_use_username_as_password(client, seeded):
    from app.core.ratelimit import limiter
    limiter.reset()
    for u in ("lakshmi", "bob", "sunitha.lights", "supervisor", "admin"):
        r = client.post(f"{API}/auth/login", json={"username": u, "password": u})
        assert r.status_code == 200, (u, r.text)
    client.cookies.clear()
