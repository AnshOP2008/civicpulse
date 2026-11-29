"""Conversational intake (Spec B §5.2) and persisted grievance fields: both the LLM turn and the deterministic rules.
Providers are faked: the intake prompt gets `state['intake']`, every other task fails over to the offline rules."""
import json

import pytest

from app.core.config import REPO_DIR
from app.core.ratelimit import limiter

from .conftest import token

CHAT = "/api/v1/chat/turn"


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    limiter.reset()


def turn(client, headers=None, **body):
    r = client.post(CHAT, json={"ui_lang": "en", "input_mode": "text", **body}, headers=headers or {})
    assert r.status_code == 200, r.text
    return r.json()




# ---------- rules, with providers down
def test_rules_ask_one_question_at_a_time_and_never_what_is_given(client, seeded):
    r = turn(client, text="Big pothole on the main road in Ameerpet for 3 days")      # location + duration given
    asked = []
    while r["stage"] == "collecting":
        asked.append(r["reply"]["en"])
        assert r["reply"]["en"].count("?") == 1                       # one question per turn
        r = turn(client, session_id=r["session_id"], text="yes")
    assert r["stage"] == "confirming"
    assert not any("Where exactly" in q or "Since when" in q for q in asked)          # never re-asked
    assert asked[0].startswith("Could you add a photo") and len(asked) <= 4           # photo asked once, max 4
    assert r["draft"]["fields"]["blocking_traffic"] == "yes" and r["draft"]["fields"]["duration"]


def test_at_most_four_follow_ups_then_confirming(client, seeded):
    r = turn(client, text="Water problem in our street")          # water: issue_type, duration, households (no location)
    n = 0
    while r["stage"] == "collecting" and n < 10:
        n += 1
        r = turn(client, session_id=r["session_id"], text="not sure")
    assert n <= 4 + 1 and r["stage"] == "confirming"            # 4 intake questions, plus the location if still unknown


def test_gps_counts_as_location_and_the_photo_is_asked_only_once(client, seeded):
    r = turn(client, text="Garbage dumped on the corner", location={"lat": 17.4968, "lng": 78.3614, "source": "gps"})
    assert "location_detail" not in r["missing_fields"] and r["reply"]["en"].startswith("Could you add a photo")
    assert r["quick_replies"] == [{"label": "Skip", "value": "skip"}]
    r = turn(client, session_id=r["session_id"], text="skip")
    assert not r["reply"]["en"].startswith("Could you add a photo")


def test_a_photo_sent_mid_intake_is_not_asked_for(client, seeded):
    from .test_p4_admin import _png
    photo = client.post("/api/v1/uploads", files={"file": ("p.png", _png((90, 90, 30), 5), "image/png")},
                        data={"purpose": "evidence"}).json()["id"]
    r = turn(client, text="Garbage not cleared near Ameerpet market", media_ids=[photo])
    assert not r["reply"]["en"].startswith("Could you add a photo")


def test_questions_are_in_the_citizens_language(client, seeded):
    r = turn(client, text="अमीरपेट में सड़क पर बड़ा गड्ढा है", ui_lang="hi")
    assert r["stage"] == "collecting" and r["reply"]["lang"] == "hi" and r["reply"]["original"] != r["reply"]["en"]


def test_greeting_is_smalltalk_and_not_a_complaint(client, seeded):
    r = turn(client, text="hello")
    assert (r["stage"], r["intent"]) == ("collecting", "smalltalk")
    r = turn(client, session_id=r["session_id"], text="Streetlight broken near Ameerpet metro")
    assert r["intent"] == "new_complaint"


def test_service_question_is_answered_from_the_guide(client, seeded):
    r = turn(client, text="How long does a streetlight repair take?")
    assert (r["stage"], r["intent"]) == ("answered", "ask_info") and r["reply"]["en"]


def test_confirm_during_intake_files_with_what_is_known(client, seeded):
    lak = token(client, "lakshmi@demo.test")
    r = turn(client, lak, text="Kukatpally lo road meeda gunta undi", ui_lang="te")
    assert r["stage"] == "collecting"
    r = turn(client, lak, session_id=r["session_id"], action="file_new_anyway")
    assert r["stage"] == "submitted"


# ---------- LLM turn, with the rules enforced on it








def test_someone_elses_ticket_number_is_not_shown(client, seeded):
    lak = token(client, "lakshmi@demo.test")
    imran = token(client, "imran@demo.test")
    mine = client.get("/api/v1/me/grievances", headers=lak).json()["items"][0]["id"]
    r = turn(client, imran, text=f"status of {mine}")
    assert r["intent"] == "track_status" and r["tracked"] == []




# ---------- fields persisted on the grievance (§8 brief input)


def test_quick_form_fields_are_kept(client, seeded):
    lak = token(client, "lakshmi@demo.test")
    d = client.post("/api/v1/grievances/analyze", headers=lak, json={"text": "Streetlight not working near Ameerpet metro"}).json()
    d["fields"] = {**d["fields"], "pole_number": "SL-77"}
    r = client.post("/api/v1/grievances", headers=lak, json={"draft": d})
    assert r.status_code == 200 and r.json()["grievance"]["fields"]["pole_number"] == "SL-77"


def test_public_search_does_not_expose_fields(client, seeded):
    for g in client.get("/api/v1/search?q=road").json()["grievances"]:
        assert "fields" not in g




