"""Conversational intake (Spec B §5.2) and persisted grievance fields: both the LLM turn and the deterministic rules.
Providers are faked: the intake prompt gets `state['intake']`, every other task fails over to the offline rules."""

import pytest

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
    assert asked[0].startswith("Could you add a photo") and len(asked) <= 2           # photo asked once, max 2
    assert not any("traffic" in q.lower() for q in asked)       # yes/no details are left to the confirmation form
    assert r["draft"]["fields"]["duration"]


def test_at_most_two_follow_ups_then_confirming(client, seeded):
    r = turn(client, text="Water problem in our street")          # water: issue_type, duration, households (no location)
    n = 0
    while r["stage"] == "collecting" and n < 10:
        n += 1
        r = turn(client, session_id=r["session_id"], text="not sure")
    assert n <= 2 + 1 and r["stage"] == "confirming"            # 2 intake questions, plus the location if still unknown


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






# ---------- reopening a chat (the conversation is kept on the server)


def test_thats_all_ends_the_questions_but_is_not_an_answer(client, seeded):
    h = token(client, "bob")
    r = turn(client, h, text="Garbage has been dumped on the road near my house in Kondapur")
    while r["stage"] == "collecting":
        r = turn(client, h, session_id=r["session_id"], text="that's all")
    assert r["stage"] == "confirming"
    assert not any("that's all" in str(v).lower() for v in (r["draft"].get("fields") or {}).values())


def test_a_reopened_chat_carries_on_with_the_same_session(client, seeded):
    h = token(client, "bob")
    r = turn(client, h, text="The street light outside house 12 in Kondapur has not worked for a week")
    sid = r["session_id"]
    got = client.get(f"/api/v1/chat/sessions/{sid}", headers=h)
    assert got.status_code == 200 and got.json()["stage"] == r["stage"]
    # someone else can neither look it up nor continue it
    other = token(client, "imran")
    assert client.get(f"/api/v1/chat/sessions/{sid}", headers=other).status_code == 404
    r2 = turn(client, other, session_id=sid, text="hello")
    assert r2["session_id"] != sid
    assert client.get("/api/v1/chat/sessions/00000000-0000-0000-0000-000000000000", headers=h).status_code == 404


def test_short_answers_mid_conversation_are_not_spam(client, seeded):
    h = token(client, "bob")
    r = turn(client, h, text="मुख्य सड़क पर बड़ा गड्ढा है, LB Nagar")
    sid = r["session_id"]
    r = turn(client, h, session_id=sid, text="5")                     # a one-character answer is kept
    assert "Please tell me about the problem" not in r["reply"]["en"]
    while r["stage"] == "collecting":
        r = turn(client, h, session_id=sid, text="बस")                # "that's all" in Hindi ends the questions
        assert "Please tell me about the problem" not in r["reply"]["en"]
    assert r["stage"] == "confirming"


def test_skip_leaves_the_field_empty(client, seeded):
    from app.pipeline import intake
    for a in ("skip", "Skip", "not sure", "पता नहीं", "దాటవేయి", "چھوڑیں", "don't know."):
        assert intake.SKIP.match(a), a
    assert not intake.SKIP.match("skipped the bin collection twice")
    st = {"pending": "duration", "texts": ["x"], "fields": {}, "asked": ["duration"]}
    intake.run(st, "skip", dep="water", has_location=True, has_photo=False, lang="en")
    assert "duration" not in st["fields"]
