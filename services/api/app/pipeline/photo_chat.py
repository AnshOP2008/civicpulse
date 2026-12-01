"""Photo to complaint in the chat: the citizen starts with a photo, the app says what it seems to show and asks
"Is that right?". "Yes" sends the matching sentence as the complaint (so the normal intake carries on); "No" asks the
citizen to describe it. Fixed sentences in English, Hindi, Telugu and Urdu."""
import re

from ..ml import photo

DESCRIBE = {
    "pothole": {"en": "There is a pothole on the road.", "hi": "सड़क पर गड्ढा है।", "te": "రోడ్డుపై గుంత ఉంది.",
                "ur": "سڑک پر گڑھا ہے۔"},
    "garbage": {"en": "Garbage is piled up here.", "hi": "यहाँ कचरे का ढेर लगा है।", "te": "ఇక్కడ చెత్త పేరుకుపోయింది.",
                "ur": "یہاں کچرے کا ڈھیر لگا ہے۔"},
    "drain": {"en": "The drain is blocked and overflowing.", "hi": "नाली जाम है और बह रही है।",
              "te": "డ్రైనేజీ మూసుకుపోయి పొంగి పొర్లుతోంది.", "ur": "نالی بند ہے اور بہہ رہی ہے۔"},
    "water_leak": {"en": "A water pipe is leaking.", "hi": "पानी की पाइप लीक हो रही है।", "te": "నీటి పైపు లీక్ అవుతోంది.",
                   "ur": "پانی کا پائپ لیک ہو رہا ہے۔"},
    "streetlight": {"en": "The street light is broken.", "hi": "स्ट्रीट लाइट टूटी हुई है।", "te": "వీధి దీపం పాడైపోయింది.",
                    "ur": "اسٹریٹ لائٹ ٹوٹی ہوئی ہے۔"},
    "power": {"en": "Electric wires or a pole are damaged here.", "hi": "यहाँ बिजली के तार या खंभा खराब है।",
              "te": "ఇక్కడ విద్యుత్ తీగలు లేదా స్తంభం దెబ్బతిన్నాయి.", "ur": "یہاں بجلی کے تار یا کھمبا خراب ہے۔"},
    "traffic": {"en": "There is a bad traffic jam here.", "hi": "यहाँ भारी ट्रैफ़िक जाम है।", "te": "ఇక్కడ భారీ ట్రాఫిక్ జామ్ ఉంది.",
                "ur": "یہاں شدید ٹریفک جام ہے۔"},
}
ASK = {"en": "From the photo, it looks like this: “{d}” Is that right?", "hi": "फ़ोटो से लगता है: “{d}” क्या यह सही है?",
       "te": "ఫోటో చూస్తే ఇలా ఉంది: “{d}” ఇది సరైనదేనా?", "ur": "تصویر سے لگتا ہے: “{d}” کیا یہ درست ہے؟"}
DESCRIBE_IT = {"en": "Thanks for the photo. Please tell me what the problem is.",
               "hi": "फ़ोटो के लिए धन्यवाद। कृपया बताइए कि समस्या क्या है।",
               "te": "ఫోటోకి ధన్యవాదాలు. దయచేసి సమస్య ఏమిటో చెప్పండి.",
               "ur": "تصویر کا شکریہ۔ براہ کرم بتائیں کہ مسئلہ کیا ہے۔"}
YES = {"en": "Yes", "hi": "हाँ", "te": "అవును", "ur": "ہاں"}
NO = {"en": "No", "hi": "नहीं", "te": "కాదు", "ur": "نہیں"}
SAYS_NO = re.compile(r"^\s*(no|nope|not really|nahi|nahin|नहीं|నహీ|కాదు|లేదు|نہیں)\W*$", re.I)
LANGS = ("en", "hi", "te", "ur")


def _loc(table: dict, lang: str, **kw) -> dict:
    return {"original": table[lang].format(**kw), "en": table["en"].format(**{k: v for k, v in kw.items()}), "lang": lang}


def first_photo_turn(image: bytes | None, lang: str) -> tuple[dict, list[dict], str | None]:
    """(reply, quick_replies, guessed problem or None) for a chat that starts with a photo."""
    lang = lang if lang in LANGS else "en"
    g = photo.classify(image) if image else None
    if not g or not g.get("department"):
        return _loc(DESCRIBE_IT, lang), [], None
    d = DESCRIBE[g["problem"]]
    reply = {"original": ASK[lang].format(d=d[lang]), "en": ASK["en"].format(d=d["en"]), "lang": lang}
    return reply, [{"label": YES[lang], "value": d[lang]}, {"label": NO[lang], "value": NO[lang]}], g["problem"]


def declined(text: str | None) -> bool:
    return bool(text and SAYS_NO.match(text))


SAYS_YES = re.compile(r"^\s*(yes|yeah|yep|yup|ok|okay|correct|right|haan|han|ha|ji|ji haan|हाँ|हां|जी|జీ|అవును|ఔను|ہاں|جی)\W*$",
                      re.I)


def affirmed(text: str | None) -> bool:
    return bool(text and SAYS_YES.match(text))


def description(problem: str, lang: str) -> str:
    """The sentence the Yes button sends for this photo guess, in the citizen's language."""
    d = DESCRIBE.get(problem) or {}
    return d.get(lang if lang in LANGS else "en") or d.get("en", "")


def describe_it(lang: str) -> dict:
    return _loc(DESCRIBE_IT, lang if lang in LANGS else "en")
