"""Asking about a complaint in the chat ("What happened to my water complaint?", "मेरी शिकायत का क्या हुआ?",
"నా ఫిర్యాదు ఏమైంది?", "میری شکایت کا کیا ہوا؟"): recognise the question, pick the complaint it is about and answer
in the citizen's language with its status, who is handling it and the deadline. Fixed sentences, no model."""
import re
from datetime import datetime

from ..core import clock

# Asking about an existing complaint (not filing one). Kept specific: "my complaint is about potholes" is a new one.
ASK_STATUS = re.compile(
    r"\b(status|track(ing)?|any update|update on my|what happened (to|with) my|where is my complaint|"
    r"when will (my|it|the) .{0,30}(fixed|solved|done|repaired)|is my .{0,30}(fixed|solved|done)|"
    r"(complaint|shikayat|shikaayat) ka kya hua|kya hua (meri|mere|humari)|meri shikayat|status kya|kab tak (theek|thik)|"
    r"naa complaint|complaint (emaindi|em aindi|enti status)|na complaint)\b"
    r"|शिकायत का क्या हुआ|क्या हुआ मेरी|मेरी शिकायत|शिकायत की स्थिति|शिकायत कहाँ|कब तक ठीक"
    r"|ఫిర్యాదు ఏమైంది|ఫిర్యాదు ఎక్కడ|నా ఫిర్యాదు|ఫిర్యాదు స్థితి|ఎప్పుడు పరిష్కరిస్తారు"
    r"|شکایت کا کیا ہوا|میری شکایت|شکایت کی صورتحال|کب تک ٹھیک",
    re.I)

DEPT = {
    "roads": {"en": "road", "hi": "सड़क", "te": "రోడ్డు", "ur": "سڑک"},
    "sanitation": {"en": "garbage", "hi": "कचरे", "te": "చెత్త", "ur": "کچرے"},
    "water": {"en": "water", "hi": "पानी", "te": "నీటి", "ur": "پانی"},
    "streetlights": {"en": "street light", "hi": "स्ट्रीट लाइट", "te": "వీధి దీపం", "ur": "اسٹریٹ لائٹ"},
    "power": {"en": "power", "hi": "बिजली", "te": "విద్యుత్", "ur": "بجلی"},
    "drainage": {"en": "drainage", "hi": "नाली", "te": "డ్రైనేజీ", "ur": "نالی"},
    "traffic": {"en": "traffic", "hi": "ट्रैफ़िक", "te": "ట్రాఫిక్", "ur": "ٹریفک"},
    "health": {"en": "health", "hi": "स्वास्थ्य", "te": "ఆరోగ్య", "ur": "صحت"},
    "education": {"en": "school", "hi": "स्कूल", "te": "పాఠశాల", "ur": "اسکول"},
    "town_planning": {"en": "town planning", "hi": "नगर नियोजन", "te": "పట్టణ ప్రణాళిక", "ur": "ٹاؤن پلاننگ"},
}
STATUS = {
    "en": {"registered": "registered", "needs_review": "being reviewed", "assigned": "assigned to an officer",
           "in_progress": "being worked on", "resolved_pending_verification": "marked fixed, waiting for your check",
           "closed": "closed", "reopened": "reopened", "rejected": "rejected", "merged": "joined with a similar complaint"},
    "hi": {"registered": "दर्ज", "needs_review": "समीक्षा में", "assigned": "अधिकारी को सौंपा गया", "in_progress": "काम जारी",
           "resolved_pending_verification": "आपकी पुष्टि बाकी", "closed": "बंद", "reopened": "फिर से खोली गई",
           "rejected": "अस्वीकृत", "merged": "मिलती-जुलती शिकायत से जोड़ी गई"},
    "te": {"registered": "నమోదైంది", "needs_review": "పరిశీలనలో ఉంది", "assigned": "అధికారికి అప్పగించారు",
           "in_progress": "పని జరుగుతోంది", "resolved_pending_verification": "మీ నిర్ధారణ కోసం వేచి ఉంది", "closed": "ముగిసింది",
           "reopened": "మళ్లీ తెరిచారు", "rejected": "తిరస్కరించారు", "merged": "ఇలాంటి ఫిర్యాదుతో కలిపారు"},
    "ur": {"registered": "درج", "needs_review": "جائزے میں", "assigned": "افسر کے سپرد", "in_progress": "کام جاری",
           "resolved_pending_verification": "آپ کی تصدیق باقی", "closed": "بند", "reopened": "دوبارہ کھولی گئی",
           "rejected": "مسترد", "merged": "ملتی جلتی شکایت میں شامل"},
}
SAY = {
    "head": {"en": "Your {dept}complaint {id}: {status}.", "hi": "आपकी {dept}शिकायत {id}: {status}।",
             "te": "మీ {dept}ఫిర్యాదు {id}: {status}.", "ur": "آپ کی {dept}شکایت {id}: {status}۔"},
    "dept_join": {"en": "{d} ", "hi": "{d} की ", "te": "{d} ", "ur": "{d} کی "},
    "officer": {"en": "{name} is handling it.", "hi": "{name} इस पर काम कर रहे हैं।", "te": "{name} దీనిని చూసుకుంటున్నారు.",
                "ur": "{name} اس پر کام کر رہے ہیں۔"},
    "due": {"en": "It should be fixed by {date}.", "hi": "इसे {date} तक ठीक हो जाना चाहिए।", "te": "ఇది {date} లోపు పరిష్కారం కావాలి.",
            "ur": "اسے {date} تک ٹھیک ہو جانا چاہیے۔"},
    "late": {"en": "It is past its deadline of {date}.", "hi": "इसकी समय-सीमा {date} निकल चुकी है।", "te": "దీని గడువు {date} దాటిపోయింది.",
             "ur": "اس کی آخری تاریخ {date} گزر چکی ہے۔"},
    "check": {"en": "The officer says it is fixed. Please check and confirm below.",
              "hi": "अधिकारी के अनुसार यह ठीक हो गया है। कृपया देखकर नीचे पुष्टि करें।",
              "te": "ఇది పరిష్కరించబడిందని అధికారి చెబుతున్నారు. దయచేసి చూసి కింద నిర్ధారించండి.",
              "ur": "افسر کے مطابق یہ ٹھیک ہو گیا ہے۔ براہ کرم دیکھ کر نیچے تصدیق کریں۔"},
    "fixed": {"en": "It was fixed on {date}.", "hi": "यह {date} को ठीक हुआ।", "te": "ఇది {date}న పరిష్కరించబడింది.",
              "ur": "یہ {date} کو ٹھیک ہوا۔"},
    "more": {"en": "Your other complaints are below too.", "hi": "आपकी बाकी शिकायतें भी नीचे हैं।",
             "te": "మీ మిగతా ఫిర్యాదులు కూడా కింద ఉన్నాయి.", "ur": "آپ کی باقی شکایات بھی نیچے ہیں۔"},
    "none": {"en": "You have not filed any complaints yet. Tell me about a problem to file one.",
             "hi": "आपने अभी तक कोई शिकायत दर्ज नहीं की है। शिकायत दर्ज करने के लिए समस्या बताइए।",
             "te": "మీరు ఇంకా ఏ ఫిర్యాదూ చేయలేదు. ఫిర్యాదు చేయడానికి సమస్య చెప్పండి.",
             "ur": "آپ نے ابھی تک کوئی شکایت درج نہیں کی۔ شکایت درج کرنے کے لیے مسئلہ بتائیں۔"},
    "not_found": {"en": "I could not find a complaint with that number.",
                  "hi": "इस नंबर की कोई शिकायत नहीं मिली।", "te": "ఆ నంబర్‌తో ఫిర్యాదు కనబడలేదు.",
                  "ur": "اس نمبر کی کوئی شکایت نہیں ملی۔"},
}
LANGS = ("en", "hi", "te", "ur")


def asks_status(text: str) -> bool:
    return bool(text and ASK_STATUS.search(text))


def _date(dt: datetime | None) -> str:
    return f"{dt.day} {dt.strftime('%b')}" if dt else ""


def answer(g, lang: str, officer_name: str | None, n_more: int) -> dict:
    """{original, en, lang}: one or two sentences about the complaint `g` (a Grievance)."""
    lang = lang if lang in LANGS else "en"
    d = DEPT.get(g.category)
    dept = SAY["dept_join"][lang].format(d=d[lang]) if d else ""
    dept_en = SAY["dept_join"]["en"].format(d=d["en"]) if d else ""
    st = g.status if g.status in STATUS["en"] else "registered"
    parts = [(SAY["head"][lang].format(dept=dept, id=g.id, status=STATUS[lang][st]),
              SAY["head"]["en"].format(dept=dept_en, id=g.id, status=STATUS["en"][st]))]
    if st == "resolved_pending_verification":
        parts.append((SAY["check"][lang], SAY["check"]["en"]))
    elif st == "closed" and g.resolved_at:
        parts.append(tuple(SAY["fixed"][x].format(date=_date(g.resolved_at)) for x in (lang, "en")))
    elif st not in ("closed", "rejected", "merged"):
        if officer_name and st in ("assigned", "in_progress", "reopened"):
            parts.append(tuple(SAY["officer"][x].format(name=officer_name) for x in (lang, "en")))
        if g.sla_due_at:
            key = "late" if clock.now() > g.sla_due_at else "due"
            parts.append(tuple(SAY[key][x].format(date=_date(g.sla_due_at)) for x in (lang, "en")))
    if n_more:
        parts.append((SAY["more"][lang], SAY["more"]["en"]))
    return {"original": " ".join(p[0] for p in parts), "en": " ".join(p[1] for p in parts), "lang": lang}


def fixed(key: str, lang: str) -> dict:
    lang = lang if lang in LANGS else "en"
    return {"original": SAY[key][lang], "en": SAY[key]["en"], "lang": lang}
