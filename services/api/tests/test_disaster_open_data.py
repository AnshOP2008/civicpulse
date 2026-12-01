"""Flood replay / what-if, rain pre-alert, 'I need help', rumour check, personal heat risk, open data + Open311,
and the before/after photo rule."""
import pytest

from .conftest import token


# ---------------------------------------------------------------- flood replay and what-if (stored data, no network)
def test_flood_replay_july_2022(client):
    r = client.get("/api/v1/climate/flood-replay")
    assert r.status_code == 200
    d = r.json()
    assert d["peak"]["date"] == "2022-07-14"
    assert d["first_above_flood_level"] == "2022-07-11"
    w = d["first_warning"]
    assert w and w["date"] == "2022-07-09" and w["days_before_peak"] == 5
    assert len(d["days"]) == 25 and all(0 <= x["p72"] <= 1 for x in d["days"])


def test_what_if_more_river_flow_raises_risk(client):
    base = client.get("/api/v1/climate/what-if", params={"on": "2022-07-09"}).json()
    more = client.get("/api/v1/climate/what-if", params={"on": "2022-07-09", "flow": 5}).json()
    assert more["scenario"]["72h"]["probability"] > base["scenario"]["72h"]["probability"]
    assert client.get("/api/v1/climate/what-if", params={"flow": 99}).status_code == 422


# ---------------------------------------------------------------- rain pre-alert
def test_rain_prealert_ranking_for_officers(client, seeded):
    from app.climate import prealert
    from app.core.db import session_scope
    with session_scope() as db:
        out = prealert.ranking(db, {"available": True, "active": True, "rain_mm": 40.0, "date": "2026-12-01"})
    assert out["active"] and 0 < len(out["localities"]) <= prealert.TOP_N
    pr = [x["priority"] for x in out["localities"]]
    assert pr == sorted(pr, reverse=True)
    assert {"en", "hi", "te", "ur"} <= set(out["localities"][0]["action"])
    assert client.get("/api/v1/climate/rain-prealert").status_code == 401
    assert client.get("/api/v1/climate/rain-prealert", headers=token(client, "lakshmi")).status_code == 403


# ---------------------------------------------------------------- I need help
def test_help_request_reaches_staff_sorted_by_urgency(client, seeded):
    from app.core.ratelimit import limiter
    limiter.reset()
    cit = token(client, "lakshmi")
    r = client.post("/api/v1/help", json={"who": ["other"], "needs": ["power"], "place": "Ameerpet", "hazard": "rain"}, headers=cit)
    assert r.status_code == 200 and r.json()["status"] == "open" and "phone" not in r.json()
    r = client.post("/api/v1/help", json={"who": ["elderly"], "needs": ["medical", "rescue"], "people": 2, "lat": 17.43,
                                          "lng": 78.44, "phone": "+91 90000 00000", "hazard": "flood"}, headers=cit)
    assert r.status_code == 200
    hid = r.json()["id"]
    assert client.post("/api/v1/help", json={"who": ["child"], "needs": ["food_water"]}, headers=cit).status_code == 422
    assert client.get("/api/v1/staff/help", headers=cit).status_code == 403
    adm = token(client, "admin")
    lst = client.get("/api/v1/staff/help", headers=adm).json()
    assert lst["items"][0]["id"] == hid and lst["items"][0]["phone"] == "+91 90000 00000"
    assert lst["vulnerable_waiting"] >= 1
    assert client.patch(f"/api/v1/staff/help/{hid}", json={"status": "helping"}, headers=adm).json()["status"] == "helping"
    mine = client.get("/api/v1/help/mine", headers=token(client, "lakshmi")).json()["items"]
    assert any(x["id"] == hid and x["status"] == "helping" for x in mine)


def test_help_guest_allowed_with_place(client):
    from app.core.ratelimit import limiter
    limiter.reset()
    client.cookies.clear()
    r = client.post("/api/v1/help", json={"who": ["pregnant"], "needs": ["shelter"], "place": "Malakpet", "language": "ur"})
    assert r.status_code == 200 and r.json()["message"]["ur"]


# ---------------------------------------------------------------- rumour check (pure logic, no network)
@pytest.mark.parametrize("text,hazards", [
    ("Dam gates opened, Musi will flood tonight, leave now!!! forward to all", {"dam", "flood"}),
    ("kal bahut baarish hogi, sab ghar pe raho", {"rain"}),
    ("మూసీ నదికి వరదలు, వెంటనే ఇళ్లు ఖాళీ చేయండి", {"flood"}),
    ("طوفان آ رہا ہے، سب کو بھیجیں", {"storm"}),
    ("भूकंप आने वाला है, घर से बाहर रहें", {"earthquake"}),
    ("The school gate is open from 8", set()),
])
def test_rumour_claims(text, hazards):
    from app.climate import rumour
    assert set(rumour.claims(text)["hazards"]) == hazards


def test_rumour_verdicts():
    from app.climate import rumour
    quiet = {"warnings": [], "rain_outlook": {"heavy_rain_expected": False}, "heat": {"level": None}}
    rainy = {"warnings": [{"kind": "heavy_rain"}], "rain_outlook": {"heavy_rain_expected": True}, "heat": {}}
    c = rumour.claims("Heavy rain and flood in Hyderabad tomorrow, forward to all")
    assert rumour.verdict(c, [], quiet, None)["verdict"] == "not_confirmed"
    assert rumour.verdict(c, [], rainy, None)["verdict"] == "partly"
    off = [{"event": "Heavy Rainfall", "headline": "Heavy rain warning for Telangana"}]
    assert rumour.verdict(c, off, quiet, None)["verdict"] == "confirmed"
    assert rumour.verdict(rumour.claims("Earthquake at 3 am"), [], quiet, None)["verdict"] == "cannot_check"
    assert rumour.verdict(rumour.claims("Osman Sagar gates lifted"), [], quiet, None)["verdict"] == "cannot_check"


# ---------------------------------------------------------------- heat indices (thermofeel)
def test_heat_indices_rise_with_heat_and_humidity():
    from app.climate import heat_risk
    ix = heat_risk.indices([30, 40, 40], [40, 40, 70], [1, 1, 1])
    assert ix["heat_index"][0] < ix["heat_index"][1] < ix["heat_index"][2]
    assert ix["utci"][0] < ix["utci"][1]
    assert heat_risk.GROUPS["delivery"][0] < heat_risk.GROUPS["general"][0]


# ---------------------------------------------------------------- open data and Open311
def test_open_data_hides_private_and_personal_data(client, seeded):
    csv_text = client.get("/api/v1/open-data/complaints.csv").text
    head = csv_text.splitlines()[0]
    assert "id" in head and "name" not in head and "description" not in head
    geo = client.get("/api/v1/open-data/complaints.geojson").json()
    assert geo["type"] == "FeatureCollection" and geo["features"]
    lon, lat = geo["features"][0]["geometry"]["coordinates"]
    assert round(lat, 3) == lat and round(lon, 3) == lon
    from app.core.db import session_scope
    from app.models import Grievance
    from sqlalchemy import select
    with session_scope() as db:
        private = db.execute(select(Grievance.id).where(Grievance.is_private.is_(True))).scalars().all()
    ids = {f["properties"]["id"] for f in geo["features"]}
    assert not (ids & set(private))


def test_open311_georeport_v2(client, seeded):
    svc = client.get("/api/v1/open311/v2/services.json").json()
    assert {"roads", "drainage"} <= {s["service_code"] for s in svc}
    reqs = client.get("/api/v1/open311/v2/requests.json", params={"service_code": "roads", "status": "open"}).json()
    assert reqs and all(x["service_code"] == "roads" and x["status"] == "open" for x in reqs)
    keys = {"service_request_id", "status", "service_code", "requested_datetime", "lat", "long"}
    assert keys <= set(reqs[0])
    one = client.get(f"/api/v1/open311/v2/requests/{reqs[0]['service_request_id']}.json").json()
    assert one[0]["service_request_id"] == reqs[0]["service_request_id"]
    assert client.get("/api/v1/open311/v2/requests/NOPE.json").status_code == 404
    assert client.get("/api/v1/open311/v2/requests.json", params={"start_date": "yesterday"}).status_code == 400


# ---------------------------------------------------------------- before/after photo rule
def test_vision_check_rule(monkeypatch):
    from types import SimpleNamespace
    from app.ml import photo
    from app.pipeline import workflow
    monkeypatch.setattr(photo, "enabled", lambda: True)
    monkeypatch.setattr(workflow.storage, "read", lambda p: p.encode())
    scores = {"before": 0.95, "after_fixed": 0.05, "after_same": 0.9, "after_maybe": 0.5}
    monkeypatch.setattr(photo, "still_visible", lambda b, prob: scores[b.decode()])
    g = SimpleNamespace(category="roads")
    m = lambda p: SimpleNamespace(storage_path=p)  # noqa: E731
    assert workflow._vision_check(g, [m("after_fixed")], [m("before")])["verdict"] == "verified"
    assert workflow._vision_check(g, [m("after_same")], [m("before")])["verdict"] == "suspicious"
    assert workflow._vision_check(g, [m("after_maybe")], [m("before")])["verdict"] == "unclear"
    assert workflow._vision_check(SimpleNamespace(category="health"), [m("after_same")], []) is None


# ---------------------------------------------------------------- repair cost range (published GHMC figures only)
def test_repair_estimate_only_for_potholes():
    from app.pipeline.repair_cost import estimate
    e = estimate("roads", "potholes", "There are 3 potholes near the bus stop", {})
    assert (e["units"], e["low"], e["high"]) == (3, 4800, 22188) and e["source_url"].startswith("https://")
    assert estimate("roads", None, "sadak pe do gaddhe hain", {})["units"] == 2
    assert estimate("roads", None, "the road is cracked", {}) is None
    assert estimate("water", None, "pipe leak, 3 potholes", {}) is None


# ---------------------------------------------------------------- translation engine choice
def test_translate_prefers_indictrans2_and_falls_back(monkeypatch):
    from app.ml import indictrans, translate
    translate._it2_sentences.cache_clear()
    monkeypatch.setattr(indictrans, "available", lambda src="en", tgt="hi": True)
    monkeypatch.setattr(indictrans, "translate_batch", lambda texts, s, t, beams=4: [f"<{t}>{x}" for x in texts])
    out = translate.translate("The drain is blocked. Please help.", "te", "en")
    assert out["engine"] == "indictrans2" and out["text"] == "<te>The drain is blocked. <te>Please help."
    assert translate.translate("pani nahi aa raha", "te", "hinglish")["engine"] == "indictrans2+rules"

    def broken(*a, **k):
        raise RuntimeError("worker down")
    translate._it2_sentences.cache_clear()
    monkeypatch.setattr(indictrans, "translate_batch", broken)
    monkeypatch.setattr(translate, "nllb_enabled", lambda: True)
    monkeypatch.setattr(translate, "_mt_sentence", lambda text, s, t: f"[nllb]{text}")
    out = translate.translate("The drain is blocked.", "te", "en")
    assert out["engine"] == "nllb" and out["text"] == "[nllb]The drain is blocked."


def test_indictrans_off_in_tests_and_live_build():
    from app.ml import indictrans
    assert indictrans.available("en", "te") is False      # INDICTRANS=false here, as in the live Docker image


# ---------------------------------------------------------------- server read-aloud
def test_tts_off_says_so(client):
    r = client.post("/api/v1/speech/tts", json={"text": "नमस्ते", "lang": "hi"})
    assert r.status_code == 501
    assert "tts" in client.get("/api/v1/meta/deployment").json()["limits"]


def test_tts_returns_wav_and_reads_hinglish_with_the_hindi_voice(monkeypatch):
    import numpy as np
    import torch
    from types import SimpleNamespace
    from app.ml import tts
    seen = []

    class Voice:
        config = SimpleNamespace(sampling_rate=16000)

        def __call__(self, input_ids, **k):
            return SimpleNamespace(waveform=torch.zeros(1, 1600))
    monkeypatch.setattr(tts, "_load", lambda lang: (seen.append(lang) or
                                                    (lambda s, return_tensors: {"input_ids": torch.ones(1, 5, dtype=torch.long)}), Voice()))
    wav = tts.speak("paani nahi aa raha. bahut din ho gaye.", "hinglish")
    assert seen == ["hi"] and wav[:4] == b"RIFF" and len(wav) > 44
    assert np.frombuffer(wav[44:], dtype="<i2").size >= 2 * 1600
