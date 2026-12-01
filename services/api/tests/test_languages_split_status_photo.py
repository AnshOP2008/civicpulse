"""Telugu and Urdu, several problems in one message, asking about a complaint in the chat, photo to complaint."""
import io

import pytest
from PIL import Image

from app.core.ratelimit import limiter
from app.ml import translate
from app.pipeline import multi, photo_chat, status_chat

from .conftest import token

CHAT = "/api/v1/chat/turn"


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    limiter.reset()


def turn(client, headers=None, **body):
    r = client.post(CHAT, json={"ui_lang": "en", "input_mode": "text", **body}, headers=headers or {})
    assert r.status_code == 200, r.text
    return r.json()


# ---------- Telugu / Urdu
def test_telugu_and_urdu_are_detected_and_offered():
    assert translate.detect("నీళ్ళు రావడం లేదు") == "te" and translate.detect("پانی نہیں آ رہا") == "ur"
    assert translate.detect("पानी नहीं आ रहा") == "hi" and translate.detect("paani nahi aa raha hai") == "hinglish"
    assert {"te", "ur"} <= set(translate.LANGS)
    assert translate.unsupported_script("தண்ணீர் வரவில்லை") and not translate.unsupported_script("నీళ్ళు రావడం లేదు")


def test_a_telugu_complaint_is_answered_in_telugu(client, seeded):
    r = turn(client, text="కూకట్‌పల్లిలో రోడ్డుపై పెద్ద గుంత ఉంది", ui_lang="te")
    assert r["detected_language"] == "te" and r["reply"]["lang"] == "te"
    assert any("ఀ" <= ch <= "౿" for ch in r["reply"]["original"])       # Telugu script
    assert r["reply"]["en"]                                                         # English kept for officers


def test_replies_follow_the_screen_language(client, seeded):
    # Hindi speech on an English screen: the language is still detected, but the reply is in English
    r = turn(client, text="चार मिनार के पास नाली जाम है और गंदा पानी पूरे सडक पर बहरा है", ui_lang="en")
    assert r["detected_language"] == "hi" and r["reply"]["lang"] == "en"
    assert not any("ऀ" <= ch <= "ॿ" for ch in r["reply"]["original"])
    assert all(not any("ऀ" <= ch <= "ॿ" for ch in q["label"]) for q in r.get("quick_replies", []))


def test_an_urdu_complaint_is_answered_in_urdu(client, seeded):
    r = turn(client, text="چارمینار کے پاس نالی بند ہے اور گندا پانی سڑک پر بہہ رہا ہے", ui_lang="ur")
    assert r["detected_language"] == "ur" and r["reply"]["lang"] == "ur"


# ---------- several problems in one message
def test_clauses_split_at_joining_words_in_every_language():
    assert multi.clauses("No water since Monday and the street light near the temple is broken") == [
        "No water since Monday", "the street light near the temple is broken"]
    assert len(multi.clauses("पानी नहीं आ रहा और स्ट्रीट लाइट खराब है")) == 2
    assert len(multi.clauses("నీళ్ళు రావడం లేదు మరియు వీధి దీపం పనిచేయడం లేదు")) == 2
    assert len(multi.clauses("پانی نہیں آ رہا اور اسٹریٹ لائٹ خراب ہے")) == 2


def _fake_router(monkeypatch):
    table = {"water": "water", "light": "streetlights", "garbage": "sanitation"}

    def predict(text):
        hits = [d for w, d in table.items() if w in text.lower()]
        if len(hits) == 1:
            return {"department": hits[0], "confidence": 0.99, "proba": {hits[0]: 0.99}}
        proba = {d: 0.5 for d in hits} or {"roads": 1.0}
        return {"department": max(proba, key=proba.get), "confidence": 0.5, "proba": proba}
    monkeypatch.setattr(multi.classifier, "predict", predict)
    monkeypatch.setattr(multi.classifier, "predict_many", lambda texts: [predict(t) for t in texts])


def test_two_problems_become_two_drafts_one_problem_stays_one(monkeypatch):
    _fake_router(monkeypatch)
    two = multi.detect("No water supply since Monday and the street light near the temple is broken")
    assert [p["category"] for p in two] == ["water", "streetlights"]
    assert multi.detect("No water supply since Monday in our whole lane") == []
    # a short unsure piece joins the problem next to it instead of becoming its own
    three = multi.detect("No water supply since Monday, also, the street light near the temple is broken")
    assert len(three) == 2


def test_a_joining_word_inside_one_problem_does_not_split_it(monkeypatch):
    _fake_router(monkeypatch)
    # "aur" inside the garbage problem used to cut it into meaningless scraps; the best grouping keeps it together
    out = multi.detect("Garbage near the gate, leaves aur plastic garbage everywhere aur the street light is broken")
    assert [p["category"] for p in out] == ["sanitation", "streetlights"]
    assert "plastic" in out[0]["text"]


def test_the_chat_offers_one_draft_per_problem(client, seeded, monkeypatch):
    _fake_router(monkeypatch)
    from app.pipeline import analyze
    monkeypatch.setattr(analyze.classifier, "predict", multi.classifier.predict)
    h = token(client, "lakshmi")
    r = turn(client, h, text="No water supply in Ameerpet since Monday and the street light near the temple is broken, that's all")
    assert r["stage"] == "confirming" and len(r["drafts"]) == 2
    assert {d["category"] for d in r["drafts"]} == {"water", "streetlights"}
    done = turn(client, h, session_id=r["session_id"], action="split_confirm",
                action_payload={"draft_ids": [d["draft_id"] for d in r["drafts"]]})
    assert done["stage"] == "submitted" and len(done["submitted"]) == 2


# ---------- asking about a complaint in the chat
@pytest.mark.parametrize("text,lang", [("What happened to my complaint?", "en"), ("मेरी शिकायत का क्या हुआ?", "hi"),
                                       ("meri shikayat ka kya hua", "hi"), ("నా ఫిర్యాదు ఏమైంది?", "te"),
                                       ("میری شکایت کا کیا ہوا؟", "ur")])
def test_status_questions_are_recognised(text, lang):
    assert status_chat.asks_status(text)


def test_a_new_complaint_is_not_a_status_question():
    for t in ("My complaint is about potholes on the main road", "Big pothole in Ameerpet", "पानी नहीं आ रहा"):
        assert not status_chat.asks_status(t)


@pytest.mark.parametrize("text,lang", [("What happened to my complaint?", "en"), ("मेरी शिकायत का क्या हुआ?", "hi"),
                                       ("నా ఫిర్యాదు ఏమైంది?", "te"), ("میری شکایت کا کیا ہوا؟", "ur")])
def test_the_chat_answers_with_status_in_the_same_language(client, seeded, text, lang):
    r = turn(client, token(client, "lakshmi"), text=text, ui_lang=lang)
    assert r["intent"] == "track_status" and r["tracked"]
    assert r["reply"]["lang"] == lang and r["tracked"][0]["id"] in r["reply"]["original"]
    assert r["tracked"][0]["id"] in r["reply"]["en"]


def test_someone_with_no_complaints_is_told_so(client, seeded):
    r = turn(client, text="What happened to my complaint?")          # not signed in: nothing of theirs to show
    assert r["intent"] == "track_status" and r["tracked"] == [] and "not filed" in r["reply"]["en"]


# ---------- photo to complaint
def _photo(client, h):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (90, 90, 90)).save(buf, "PNG")
    r = client.post("/api/v1/uploads", headers=h, files={"file": ("p.png", buf.getvalue(), "image/png")},
                    data={"purpose": "evidence"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_a_chat_that_starts_with_a_photo_gets_a_suggestion(client, seeded, monkeypatch):
    monkeypatch.setattr(photo_chat.photo, "classify",
                        lambda b: {"problem": "pothole", "department": "roads", "confidence": 0.9, "ranked": []})
    h = token(client, "lakshmi")
    r = turn(client, h, media_ids=[_photo(client, h)], ui_lang="hi")
    assert r["photo_guess"] == "pothole" and r["reply"]["lang"] == "hi" and "गड्ढा" in r["reply"]["original"]
    yes, no = r["quick_replies"]
    r2 = turn(client, h, session_id=r["session_id"], text=yes["value"], ui_lang="hi")    # "Yes" = the description
    assert r2["intent"] == "new_complaint" and "photo" not in (r2["reply"]["en"] or "").lower()   # photo not asked again


def test_saying_no_to_the_photo_guess_asks_for_a_description(client, seeded, monkeypatch):
    monkeypatch.setattr(photo_chat.photo, "classify",
                        lambda b: {"problem": "garbage", "department": "sanitation", "confidence": 0.9, "ranked": []})
    h = token(client, "lakshmi")
    r = turn(client, h, media_ids=[_photo(client, h)])
    r2 = turn(client, h, session_id=r["session_id"], text="No")
    assert r2["reply"]["en"].startswith("Thanks for the photo")


def test_without_the_photo_model_the_chat_just_asks(client, seeded):
    h = token(client, "lakshmi")
    r = turn(client, h, media_ids=[_photo(client, h)])                  # model is off in tests
    assert r["photo_guess"] is None and r["quick_replies"] == [] and r["reply"]["en"].startswith("Thanks for the photo")
