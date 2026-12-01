"""'Is this true?': check a forwarded disaster message against what is actually known.

1. What does the message claim? Keyword rules in English, Hinglish, Hindi, Telugu and Urdu find the hazard
   (flood / dam or reservoir release / heavy rain / storm / heatwave / earthquake / other) and pressure signs
   ("forward to everyone", "leave now", lots of "!!!").
2. What is known: active official NDMA Sachet alerts for the user's area (the authority), our forecast for the area
   (heavy-rain trigger, heatwave check, flood model for the Godavari districts).
3. Verdict:
   - confirmed      an active official alert for the same hazard covers this area;
   - partly         no official alert, but our forecast does show this hazard;
   - not_confirmed  a hazard we monitor, with no official alert and nothing in our forecast;
   - cannot_check   a hazard we do not monitor (earthquakes, dam-gate operations, ...), or no hazard found.
'not_confirmed' never means 'false': the reply always points to the official sources and 112."""
import re

from . import flood, service
from .official import official_for

HAZARDS = {
    "dam": r"\bdams?\b|reservoir|\bsagar\b|barrage|gates? (?:are |were |have been )?(?:opened|open|lifted)|बाँध|बांध|जलाशय|"
           r"गेट खोल|ఆనకట్ట|డ్యామ్|జలాశయం|గేట్లు ఎత్త|ڈیم|دروازے کھول",
    "flood": r"flood|\bbaadh\b|\bbadh\b|बाढ़|बाढ|सैलाब|వరద|వరదలు|سیلاب|طغیانی|river (?:is )?rising|nadi",
    "rain": r"heavy rain|cloud ?burst|downpour|\bbaarish\b|\bbarish\b|बारिश|वर्षा|बादल फट|భారీ వర్షం|వర్షం|کلاؤڈ برسٹ|بارش",
    "storm": r"cyclone|storm|thunder|toofan|\btufan\b|तूफ़ान|तूफान|चक्रवात|తుఫాను|తుపాను|طوفان|آندھی",
    "heat": r"heat ?wave|\bheat\b|\bloo\b|लू|गर्मी|హీట్|వడగాల్పులు|ఎండ|لو\b|گرمی",
    "earthquake": r"earthquake|tremor|tsunami|bhookamp|भूकंप|భూకంపం|زلزلہ",
}
MONITORED = {"flood", "rain", "storm", "heat"}
PRESSURE = r"forward|share (?:this|to)|send to (?:all|everyone)|\bleave now\b|evacuate (?:now|immediately)|urgent|100%|" \
           r"सभी को भेजें|फॉरवर्ड|తక్షణం|అందరికీ పంపండి|فوراً|سب کو بھیجیں|!!!"
OFFICIAL_WORDS = {"flood": ("flood", "inundation", "river"), "dam": ("dam", "reservoir", "release", "flood"),
                  "rain": ("rain", "rainfall", "thunderstorm", "cloudburst"), "storm": ("storm", "cyclone", "thunder", "wind"),
                  "heat": ("heat", "heatwave", "hot"), "earthquake": ("earthquake", "tsunami")}

SAY = {
    "confirmed": {"en": "An official alert matches this: {alert}. Follow the instructions from the authorities.",
                  "hi": "इससे मेल खाता एक आधिकारिक अलर्ट है: {alert}। अधिकारियों के निर्देश मानें।",
                  "te": "దీనికి సరిపోయే అధికారిక హెచ్చరిక ఉంది: {alert}. అధికారుల సూచనలు పాటించండి.",
                  "ur": "اس سے ملتا ایک سرکاری الرٹ موجود ہے: {alert}۔ حکام کی ہدایات پر عمل کریں۔"},
    "partly": {"en": "There is no official alert for this, but the forecast does show {what}. Stay alert; official alerts come from NDMA/IMD.",
               "hi": "इसके लिए कोई आधिकारिक अलर्ट नहीं है, पर पूर्वानुमान में {what} दिख रहा है। सतर्क रहें; आधिकारिक अलर्ट NDMA/IMD देते हैं।",
               "te": "దీనికి అధికారిక హెచ్చరిక లేదు, కానీ సూచనలో {what} కనిపిస్తోంది. అప్రమత్తంగా ఉండండి; అధికారిక హెచ్చరికలు NDMA/IMD ఇస్తాయి.",
               "ur": "اس کے لیے کوئی سرکاری الرٹ نہیں، مگر پیشگوئی میں {what} نظر آ رہا ہے۔ چوکنا رہیں؛ سرکاری الرٹ NDMA/IMD دیتے ہیں۔"},
    "not_confirmed": {"en": "Not confirmed: there is no official alert for this, and our forecast does not show it. Don't forward it. If you see danger yourself, call 112.",
                      "hi": "पुष्टि नहीं: इसके लिए कोई आधिकारिक अलर्ट नहीं है और हमारे पूर्वानुमान में भी नहीं दिखता। इसे आगे न भेजें। ख़ुद ख़तरा दिखे तो 112 पर कॉल करें।",
                      "te": "నిర్ధారణ కాలేదు: దీనికి అధికారిక హెచ్చరిక లేదు, మా సూచనలోనూ కనిపించడం లేదు. దీన్ని ఫార్వర్డ్ చేయకండి. మీకే ప్రమాదం కనిపిస్తే 112కు కాల్ చేయండి.",
                      "ur": "تصدیق نہیں: اس کے لیے کوئی سرکاری الرٹ نہیں اور ہماری پیشگوئی میں بھی نظر نہیں آتا۔ اسے آگے نہ بھیجیں۔ خود خطرہ دیکھیں تو 112 پر کال کریں۔"},
    "cannot_check": {"en": "We can't check this kind of claim. There is no official alert for it right now. Check with the authorities (NDMA Sachet app, 112) before you act or forward it.",
                     "hi": "हम इस तरह के दावे की जाँच नहीं कर सकते। अभी इसके लिए कोई आधिकारिक अलर्ट नहीं है। कुछ करने या आगे भेजने से पहले अधिकारियों से पुष्टि करें (NDMA सचेत ऐप, 112)।",
                     "te": "ఈ రకమైన విషయాన్ని మేము తనిఖీ చేయలేము. ప్రస్తుతం దీనికి అధికారిక హెచ్చరిక లేదు. ఏదైనా చేసే ముందు లేదా ఫార్వర్డ్ చేసే ముందు అధికారులతో నిర్ధారించుకోండి (NDMA సచేత్ యాప్, 112).",
                     "ur": "ہم اس قسم کے دعوے کی جانچ نہیں کر سکتے۔ ابھی اس کے لیے کوئی سرکاری الرٹ نہیں۔ کچھ کرنے یا آگے بھیجنے سے پہلے حکام سے تصدیق کریں (NDMA سچیت ایپ، 112)۔"},
}
WHAT = {"rain": {"en": "heavy rain", "hi": "भारी बारिश", "te": "భారీ వర్షం", "ur": "شدید بارش"},
        "storm": {"en": "a thunderstorm", "hi": "आँधी-तूफ़ान", "te": "ఉరుములతో కూడిన తుఫాను", "ur": "آندھی طوفان"},
        "heat": {"en": "a heatwave", "hi": "लू", "te": "వడగాల్పులు", "ur": "لو"},
        "flood": {"en": "heavy rain or high river-flood risk", "hi": "भारी बारिश या नदी में बाढ़ का ऊँचा ख़तरा",
                  "te": "భారీ వర్షం లేదా నదీ వరద అధిక ప్రమాదం", "ur": "شدید بارش یا دریائی سیلاب کا زیادہ خطرہ"}}
PRESSURE_NOTE = {"en": "It also has signs of a chain message (\"forward to everyone\", \"urgent\").",
                 "hi": "इसमें चेन मैसेज के निशान भी हैं (\"सबको भेजें\", \"अर्जेंट\")।",
                 "te": "ఇందులో చైన్ మెసేజ్ లక్షణాలు కూడా ఉన్నాయి (\"అందరికీ పంపండి\", \"అత్యవసరం\").",
                 "ur": "اس میں چین میسج کی نشانیاں بھی ہیں (\"سب کو بھیجیں\"، \"فوری\")۔"}


def claims(text: str) -> dict:
    t = (text or "").lower()
    found = [h for h, rx in HAZARDS.items() if re.search(rx, t, re.I)]
    return {"hazards": found, "pressure": bool(re.search(PRESSURE, t, re.I))}


def _forecast_shows(hazard: str, summary: dict, floods: dict | None) -> bool:
    if hazard == "rain":
        return bool((summary.get("rain_outlook") or {}).get("heavy_rain_expected")) or \
            any(w["kind"] == "heavy_rain" for w in summary.get("warnings", []))
    if hazard == "storm":
        return any(w["kind"] in ("storm", "wind") for w in summary.get("warnings", []))
    if hazard == "heat":
        return bool((summary.get("heat") or {}).get("level")) or any(w["kind"] in ("heat", "heatwave") for w in summary.get("warnings", []))
    if hazard == "flood":     # in the city floods follow heavy rain; river floods: our Godavari-district model
        rain = bool((summary.get("rain_outlook") or {}).get("heavy_rain_expected"))
        return rain or bool(floods and any(d.get("available") and d["horizons"]["72h"]["risk"] == "high"
                                           for d in floods["districts"]))
    return False


def verdict(c: dict, official: list[dict], summary: dict, floods: dict | None) -> dict:
    """Pure decision (testable): c from claims(); official = active, relevant official alerts."""
    for h in c["hazards"]:
        words = OFFICIAL_WORDS.get(h, ())
        hit = next((a for a in official if any(w in f"{a.get('event', '')} {a.get('headline', '')}".lower() for w in words)), None)
        if hit:
            return {"verdict": "confirmed", "hazard": h, "official": hit}
    for h in c["hazards"]:
        if h in MONITORED and _forecast_shows(h, summary, floods):
            return {"verdict": "partly", "hazard": h}
    monitored = [h for h in c["hazards"] if h in MONITORED]
    if monitored and not (set(c["hazards"]) - MONITORED):
        return {"verdict": "not_confirmed", "hazard": monitored[0]}
    return {"verdict": "cannot_check", "hazard": (c["hazards"] or [None])[0]}


def check(text: str, lat: float, lng: float, lang: str = "en") -> dict:
    lang = lang if lang in ("en", "hi", "te", "ur") else "en"
    c = claims(text)
    try:
        off = [a for a in official_for(lat, lng).get("alerts", []) if a.get("relevant") and a.get("active")]
        official_ok = True
    except Exception:
        off, official_ok = [], False
    summary = service.summarize(lat, lng, None)
    try:
        floods = flood.forecast_all() if "flood" in c["hazards"] or "dam" in c["hazards"] else None
    except Exception:
        floods = None
    v = verdict(c, off, summary, floods)
    if not official_ok and v["verdict"] in ("not_confirmed", "cannot_check"):
        v = {"verdict": "cannot_check", "hazard": v.get("hazard")}
    msg = SAY[v["verdict"]][lang]
    if v["verdict"] == "confirmed":
        msg = msg.format(alert=v["official"].get("headline") or v["official"].get("event"))
    elif v["verdict"] == "partly":
        msg = msg.format(what=WHAT[v["hazard"]][lang])
    if c["pressure"] and v["verdict"] != "confirmed":
        msg += " " + PRESSURE_NOTE[lang]
    return {"verdict": v["verdict"], "hazard": v.get("hazard"), "claims": c, "reply": msg, "lang": lang,
            "official_alert": v.get("official"), "official_feed_checked": official_ok,
            "sources": ["NDMA Sachet (official alerts)", "Open-Meteo forecast", "CivicPulse flood model (Godavari districts)"],
            "note": "'Not confirmed' does not mean false. Follow official instructions; in danger call 112."}
