"""Conversational intake (Spec B §5.2): per citizen message, decide the intent, merge the department's required fields
and ask the next question, deterministically.

Rules: one question at a time in the citizen's language; never ask for what is already given (location counts as given
when GPS/pin was sent or the text names a known place); a photo is asked for once if none was attached (roads,
sanitation, drainage, streetlights); at most 2 follow-up questions, then ready_to_confirm with what is known.
Yes/no detail fields (blocking traffic, entering homes...) are not asked in the chat: real danger is caught by the
emergency check on what the citizen said, and the confirmation form still lets them fill those in."""
import re

from ..ai.localize import localize
from ..refdata import department, departments
from . import status_chat

MAX_QUESTIONS = 2
PHOTO_DEPARTMENTS = {"roads", "sanitation", "drainage", "streetlights"}
LOCATION_KEYS = ("location_detail", "address")
YES_NO = {"blocking_traffic", "bin_overflow", "sparking_or_danger", "entering_homes"}
PHOTO_QUESTION = "Could you add a photo of the problem? It helps the officer. You can also skip."
GREETING_REPLY = "Please tell me about the problem you are facing."

DONE = re.compile(r"\b(that'?s all|that is all|nothing else|submit|bas|itna hi)\b"
                  r"|(?<![ऀ-ॿ])(बस|इतना ही|और कुछ नहीं|सबमिट)(?![ऀ-ॿ])", re.I)   # Devanagari-aware edges
TRACK = re.compile(r"\b(status|track|where is my complaint)\b", re.I)    # more phrasings, all languages: status_chat
# "Skip" / "don't know" answers a question without giving a value: the field stays empty (not the word "skip")
SKIP = re.compile(r"^\s*(skip|no idea|not sure|don'?t know|do not know|n/?a|pata nahi|maloom nahi|छोड़ें|छोड़ो|पता नहीं|"
                  r"मालूम नहीं|దాటవేయి|తెలియదు|چھوڑیں|پتا نہیں|معلوم نہیں)\s*[.!]?\s*$", re.I)
ASK = re.compile(r"^\s*(how|what|when|which|who|can i|do i|is there|where can|kaise|kya|kab|ela|enti|eppudu)\b.*\?\s*$", re.I)
GREETING = re.compile(r"^\s*(hi+|hello|hey|namaste|namaskaram|salaam|thanks?|thank you|ok|okay)\W*$", re.I)
DURATION = re.compile(
    r"\b(?:for|since)\s+(?:\d+|a|an|one|two|three|four|five|six|seven|few|several)\s+(?:hours?|days?|weeks?|months?)\b"
    r"|\bsince\s+(?:yesterday|last\s+week|last\s+month|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b"
    r"|\b(?:\d+|ek|do|teen|char|paanch|kai)\s*(?:hours?|days?|weeks?|months?|rojulu|rojula|dinon|din|roju|hafte|mahine)\b"
    r"|(?:\d+|एक|दो|तीन|चार|पांच|पाँच|कई|ఒక|రెండు|మూడు|నాలుగు|ఐదు|ایک|دو|تین|چار|پانچ|کئی)\s*"
    r"(?:రోజులు|రోజుల|రోజు|వారం|వారాలు|నెలలు|दिनों|दिन|हफ्ते|हफ़्ते|महीने|دن|ہفتے|مہینے)"
    r"|\bkal\s+se\b|कल\s+से|వారం\s+రోజులుగా|నిన్నటి\s+నుంచి|کل\s+سے", re.I)


def required(dep: str) -> list[dict]:
    return department(dep)["required_fields"]


def missing(dep: str, fields: dict, has_location: bool) -> list[str]:
    return [f["key"] for f in required(dep) if f["key"] not in fields and not (f["key"] in LOCATION_KEYS and has_location)]


def _queue(dep: str, fields: dict, has_location: bool, has_photo: bool, asked: list[str]) -> list[str]:
    """What is still worth asking, in order: the location first, then the photo (asked once), then the other fields."""
    todo = [k for k in missing(dep, fields, has_location) if k not in asked and k not in YES_NO]
    if dep in PHOTO_DEPARTMENTS and not has_photo and "photo" not in asked:
        todo.insert(1 if todo and todo[0] in LOCATION_KEYS else 0, "photo")
    return todo


def question(key: str, dep: str, lang: str) -> dict:
    if key == "photo":
        return localize(PHOTO_QUESTION, lang)
    q = next((f["question"] for d in [department(dep)] + departments() for f in d["required_fields"] if f["key"] == key),
             {"en": GREETING_REPLY})
    return {"original": q.get(lang) or q["en"], "en": q["en"], "lang": lang if q.get(lang) else "en"}


QUICK = {"share": {"en": "Share my location", "hi": "मेरी लोकेशन भेजें", "te": "నా లొకేషన్ పంపండి", "ur": "میرا مقام بھیجیں"},
         "skip": {"en": "Skip", "hi": "छोड़ें", "te": "దాటవేయి", "ur": "چھوڑیں"},
         "yes": {"en": "Yes", "hi": "हाँ", "te": "అవును", "ur": "ہاں"},
         "no": {"en": "No", "hi": "नहीं", "te": "కాదు", "ur": "نہیں"},
         "confirm": {"en": "Confirm", "hi": "पुष्टि करें", "te": "నిర్ధారించండి", "ur": "تصدیق کریں"},
         "edit": {"en": "Edit", "hi": "बदलें", "te": "మార్చండి", "ur": "ترمیم کریں"},
         "add_voice": {"en": "Add my voice", "hi": "मेरी आवाज़ जोड़ें", "te": "నా మద్దతు జోడించండి", "ur": "میری آواز شامل کریں"},
         "file_new": {"en": "File new anyway", "hi": "फिर भी नई शिकायत", "te": "అయినా కొత్తది నమోదు చేయండి", "ur": "پھر بھی نئی شکایت"},
         "continue": {"en": "Continue filing complaint", "hi": "शिकायत दर्ज करना जारी रखें",
                      "te": "ఫిర్యాదు నమోదు కొనసాగించండి", "ur": "شکایت درج کرنا جاری رکھیں"}}


def label(key: str, lang: str = "en") -> str:
    return QUICK[key].get(lang) or QUICK[key]["en"]


def quick_replies(key: str | None, lang: str = "en") -> list[dict]:
    """Buttons under a question, labelled in the citizen's language (the value sent back stays English)."""
    def say(k):
        return label(k, lang)
    if key in LOCATION_KEYS:
        return [{"label": say("share"), "value": "share_location"}]
    if key == "photo":
        return [{"label": say("skip"), "value": "skip"}]
    if key in YES_NO:
        return [{"label": say("yes"), "value": "yes"}, {"label": say("no"), "value": "no"}]
    return []


def _rules_intent(text: str, has_complaint: bool) -> str:
    if TRACK.search(text) or status_chat.asks_status(text):
        return "track_status"
    if not has_complaint and ASK.search(text):
        return "ask_info"
    if not has_complaint and GREETING.search(text):
        return "smalltalk"
    return "new_complaint"


def run(st: dict, text: str | None, *, dep: str, has_location: bool, has_photo: bool, lang: str) -> dict:
    """One intake turn. Updates st["fields"], st["asked"], st["pending"] and returns
    {intent, reply (Localized), missing_fields, quick_replies, ready_to_confirm[, track_query]}.
    `text` is None when the citizen only sent a location or a photo, or continued after an emergency."""
    fields, asked = dict(st.get("fields", {})), list(st.get("asked", []))
    has_complaint = bool(st.get("texts"))
    intent = _rules_intent(text, has_complaint) if text else "new_complaint"
    if intent == "smalltalk" and has_complaint:        # mid-complaint chatter is still the complaint conversation
        intent = "new_complaint"
    if intent != "new_complaint":
        return {"intent": intent, "reply": localize(GREETING_REPLY, lang), "track_query": text, "missing_fields": [],
                "quick_replies": [], "ready_to_confirm": False}

    # the answer to the question asked last turn ("that's all" / "bas" only ends the questions; it is not an answer.
    # "Near the market, that's all" keeps the part before it; "skip" leaves the field empty)
    answer = DONE.sub("", text or "").strip(" .,!-–—") if text else ""
    if answer and len(answer) >= 2 and st.get("pending") and st["pending"] != "photo" and not SKIP.match(answer):
        fields.setdefault(st["pending"], answer)
    valid = {f["key"] for f in required(dep)}
    if text and "duration" in valid and "duration" not in fields and (m := DURATION.search(text)):
        fields["duration"] = m.group(0)
    # "What exactly is the problem?" is answered by the complaint itself when it already describes it
    if text and "issue_type" in valid and "issue_type" not in fields and not has_complaint and len(text.split()) >= 5:
        fields["issue_type"] = text.strip()[:200]

    todo = _queue(dep, fields, has_location, has_photo, asked)
    done = bool(text and DONE.search(text))         # "that's all", any language
    ready = st.get("ready") or done or not todo or len(asked) >= MAX_QUESTIONS
    st.update(fields=fields)
    if ready:
        st.update(ready=True, pending=None)
        return {"intent": "new_complaint", "reply": {}, "missing_fields": missing(dep, fields, has_location),
                "quick_replies": [], "ready_to_confirm": True}

    ask = todo[0]                                   # one question at a time
    st.update(asked=asked + [ask], pending=ask)
    return {"intent": "new_complaint", "reply": question(ask, dep, lang), "missing_fields": missing(dep, fields, has_location),
            "quick_replies": quick_replies(ask, lang), "ready_to_confirm": False}
