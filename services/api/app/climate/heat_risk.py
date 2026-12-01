"""Personal heat risk: how dangerous the next 48 hours of heat are for a given kind of person.

Indices are computed with ECMWF's open-source thermofeel library (Apache-2.0) from Open-Meteo hourly temperature,
humidity and wind:
- Heat index (NOAA, adjusted) with NOAA's categories: caution 27 °C, extreme caution 32, danger 41, extreme danger 54.
- UTCI with mean radiant temperature = air temperature, i.e. IN THE SHADE; official UTCI heat-stress categories:
  moderate 26 °C, strong 32, very strong 38, extreme 46. Direct sun makes all three higher.
The personal level uses the hottest hour's UTCI: for most people moderate/high/extreme start at the official "strong",
"very strong" and "extreme" stress lines (32/38/46 °C); outdoor workers, delivery riders, older people, children,
pregnant women and the ill are warned one category earlier (26/32/38 °C). That shift is an app choice.
(A WBGT estimate was tried and dropped: the simple formula without sun and wind overstates it in humid weather.)"""
from urllib.parse import urlencode

from . import providers

_AT_RISK = (26.0, 32.0, 38.0)
GROUPS = {          # UTCI (shade) °C at which risk becomes moderate / high / extreme for this group
    "general": (32.0, 38.0, 46.0),
    "outdoor_worker": _AT_RISK, "delivery": _AT_RISK, "elderly": _AT_RISK, "child": _AT_RISK,
    "pregnant": _AT_RISK, "ill": _AT_RISK,
}
HI_CATS = ((54, "extreme_danger"), (41, "danger"), (32, "extreme_caution"), (27, "caution"))
UTCI_CATS = ((46, "extreme"), (38, "very_strong"), (32, "strong"), (26, "moderate"))
LEVELS = ("low", "moderate", "high", "extreme")

ADVICE = {
    "low": {"en": ["Normal care: drink water through the day."],
            "hi": ["सामान्य सावधानी: दिन भर पानी पीते रहें।"],
            "te": ["సాధారణ జాగ్రత్త: రోజంతా నీళ్లు తాగుతూ ఉండండి."],
            "ur": ["عام احتیاط: دن بھر پانی پیتے رہیں۔"]},
    "moderate": {"en": ["Drink a glass of water every 20–30 minutes when outside.", "Take short breaks in the shade."],
                 "hi": ["बाहर हों तो हर 20–30 मिनट में एक गिलास पानी पिएँ।", "छाँव में थोड़ी-थोड़ी देर आराम करें।"],
                 "te": ["బయట ఉంటే ప్రతి 20–30 నిమిషాలకు ఒక గ్లాసు నీళ్లు తాగండి.", "నీడలో కొద్దిసేపు విశ్రాంతి తీసుకోండి."],
                 "ur": ["باہر ہوں تو ہر 20–30 منٹ میں ایک گلاس پانی پئیں۔", "سائے میں تھوڑی تھوڑی دیر آرام کریں۔"]},
    "high": {"en": ["Avoid hard work or long rides between 12 and 4 pm.", "Rest in shade 15 minutes every hour.",
                    "Wear a cap or cover your head; light cotton clothes."],
             "hi": ["दोपहर 12 से 4 बजे तक भारी काम या लंबी सवारी से बचें।", "हर घंटे 15 मिनट छाँव में आराम करें।",
                    "टोपी पहनें या सिर ढकें; हल्के सूती कपड़े पहनें।"],
             "te": ["మధ్యాహ్నం 12 నుంచి 4 వరకు కష్టమైన పని లేదా దూర ప్రయాణం మానండి.", "ప్రతి గంటకు 15 నిమిషాలు నీడలో విశ్రాంతి తీసుకోండి.",
                    "టోపీ పెట్టుకోండి లేదా తల కప్పుకోండి; తేలికపాటి నూలు బట్టలు వేసుకోండి."],
             "ur": ["دوپہر 12 سے 4 بجے تک سخت کام یا لمبی سواری سے بچیں۔", "ہر گھنٹے 15 منٹ سائے میں آرام کریں۔",
                    "ٹوپی پہنیں یا سر ڈھانپیں؛ ہلکے سوتی کپڑے پہنیں۔"]},
    "extreme": {"en": ["Stop outdoor work in the afternoon if you can; heat stroke can kill.",
                       "Dizziness, confusion or hot dry skin: get to shade, cool with water, call 108."],
                "hi": ["हो सके तो दोपहर में बाहर का काम बंद करें; लू जानलेवा हो सकती है।",
                       "चक्कर, उलझन या गर्म सूखी त्वचा: छाँव में जाएँ, पानी से ठंडा करें, 108 पर कॉल करें।"],
                "te": ["వీలైతే మధ్యాహ్నం బయటి పని ఆపండి; వడదెబ్బ ప్రాణాంతకం కావచ్చు.",
                       "తలతిరగడం, అయోమయం లేదా వేడిగా పొడిబారిన చర్మం: నీడకు వెళ్లండి, నీటితో చల్లబరచండి, 108కు కాల్ చేయండి."],
                "ur": ["ہو سکے تو دوپہر میں باہر کا کام بند کریں؛ لو جان لیوا ہو سکتی ہے۔",
                       "چکر، الجھن یا گرم خشک جلد: سائے میں جائیں، پانی سے ٹھنڈا کریں، 108 پر کال کریں۔"]},
}
GROUP_TIP = {
    "delivery": {"en": "Plan routes with shade stops; keep a water bottle on the bike.",
                 "hi": "छाँव वाले ठहराव के साथ रास्ता चुनें; बाइक पर पानी की बोतल रखें।",
                 "te": "నీడ ఉన్న ఆగే చోట్లతో మార్గం ప్లాన్ చేయండి; బైక్‌పై నీళ్ల సీసా ఉంచుకోండి.",
                 "ur": "سائے والے پڑاؤ کے ساتھ راستہ چنیں؛ بائیک پر پانی کی بوتل رکھیں۔"},
    "outdoor_worker": {"en": "Ask for water, shade and rest breaks at the work site; new workers get used to heat slowly.",
                       "hi": "काम की जगह पर पानी, छाँव और आराम माँगें; नए मज़दूर धीरे-धीरे गर्मी के आदी होते हैं।",
                       "te": "పని ప్రదేశంలో నీళ్లు, నీడ, విరామం అడగండి; కొత్త కార్మికులు నెమ్మదిగా వేడికి అలవాటు పడతారు.",
                       "ur": "کام کی جگہ پر پانی، سایہ اور آرام مانگیں؛ نئے مزدور آہستہ آہستہ گرمی کے عادی ہوتے ہیں۔"},
    "elderly": {"en": "Older bodies feel thirst less: drink on a schedule; someone should check on you twice a day.",
                "hi": "बुज़ुर्गों को प्यास कम लगती है: तय समय पर पानी पिएँ; कोई दिन में दो बार हाल पूछे।",
                "te": "వృద్ధులకు దాహం తక్కువగా తెలుస్తుంది: సమయానికి నీళ్లు తాగండి; రోజుకు రెండుసార్లు ఎవరైనా మిమ్మల్ని చూసుకోవాలి.",
                "ur": "بزرگوں کو پیاس کم لگتی ہے: وقت پر پانی پئیں؛ کوئی دن میں دو بار حال پوچھے۔"},
    "child": {"en": "Keep children indoors in the afternoon; never leave them in a parked vehicle.",
              "hi": "दोपहर में बच्चों को घर के अंदर रखें; खड़ी गाड़ी में कभी न छोड़ें।",
              "te": "మధ్యాహ్నం పిల్లలను ఇంట్లోనే ఉంచండి; ఆపిన వాహనంలో ఎప్పుడూ వదలకండి.",
              "ur": "دوپہر میں بچوں کو گھر کے اندر رکھیں؛ کھڑی گاڑی میں کبھی نہ چھوڑیں۔"},
    "pregnant": {"en": "Heat raises the risk for mother and baby: stay cool, rest often, see a doctor if you feel faint.",
                 "hi": "गर्मी माँ और बच्चे दोनों के लिए जोखिम बढ़ाती है: ठंडे रहें, आराम करें, चक्कर आए तो डॉक्टर को दिखाएँ।",
                 "te": "వేడి తల్లికీ బిడ్డకీ ప్రమాదం పెంచుతుంది: చల్లగా ఉండండి, తరచు విశ్రాంతి తీసుకోండి, స్పృహ తప్పినట్టు అనిపిస్తే డాక్టర్‌ను కలవండి.",
                 "ur": "گرمی ماں اور بچے دونوں کے لیے خطرہ بڑھاتی ہے: ٹھنڈے رہیں، آرام کریں، چکر آئے تو ڈاکٹر کو دکھائیں۔"},
    "ill": {"en": "Heart, kidney or diabetes patients: ask your doctor about water and medicines in heat.",
            "hi": "दिल, गुर्दे या शुगर के मरीज़: गर्मी में पानी और दवाओं के बारे में डॉक्टर से पूछें।",
            "te": "గుండె, కిడ్నీ లేదా షుగర్ రోగులు: వేడిలో నీళ్లు, మందుల గురించి డాక్టర్‌ను అడగండి.",
            "ur": "دل، گردے یا شوگر کے مریض: گرمی میں پانی اور دواؤں کے بارے میں ڈاکٹر سے پوچھیں۔"},
}


def _cat(v: float, cats) -> str:
    return next((name for t, name in cats if v >= t), "none")


def indices(temp_c: list[float], rh: list[float], wind_ms: list[float]) -> dict:
    """Heat index and UTCI (shade) in °C for aligned hourly lists."""
    import numpy as np
    import thermofeel as tf
    t = np.array(temp_c, dtype=float) + 273.15
    h = np.clip(np.array(rh, dtype=float), 1, 100)
    va = np.clip(np.array(wind_ms, dtype=float), 0.5, 17)
    td = tf.calculate_dew_point_from_relative_humidity(h, t)
    hi = tf.calculate_heat_index_adjusted(t, td) - 273.15
    utci = tf.calculate_utci(t, va, t, td_k=td) - 273.15
    return {"heat_index": hi.round(1).tolist(), "utci": utci.round(1).tolist()}


def _hourly(lat: float, lng: float) -> dict:
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": lat, "longitude": lng, "timezone": providers.TZ, "wind_speed_unit": "ms",
        "hourly": "temperature_2m,relative_humidity_2m,wind_speed_10m", "forecast_hours": 48})
    return providers.cached(("heatrisk", round(lat, 2), round(lng, 2)), 1800, lambda: providers.fetch_json(url))


def personal(lat: float, lng: float, group: str, lang: str = "en") -> dict:
    group = group if group in GROUPS else "general"
    try:
        h = _hourly(lat, lng)["hourly"]
        rows = [(tm, t, r, w) for tm, t, r, w in zip(h["time"], h["temperature_2m"], h["relative_humidity_2m"],
                                                      h["wind_speed_10m"], strict=False) if None not in (t, r, w)]
        if not rows:
            raise ValueError("empty")
    except Exception:
        return {"available": False, "error": "Live weather for the heat check is unavailable right now."}
    ix = indices([r[1] for r in rows], [r[2] for r in rows], [r[3] for r in rows])
    i = max(range(len(rows)), key=lambda k: ix["utci"][k])
    wb = ix["utci"][i]
    m, hgh, x = GROUPS[group]
    level = "extreme" if wb >= x else "high" if wb >= hgh else "moderate" if wb >= m else "low"
    pick = lambda d: d.get(lang) or d["en"]  # noqa: E731
    hours = [{"time": r[0], "temp_c": r[1], "rh": r[2], "heat_index": ix["heat_index"][k],
              "utci": ix["utci"][k]} for k, r in enumerate(rows)]
    return {"available": True, "group": group, "level": level, "peak": {
        "time": rows[i][0], "temp_c": rows[i][1], "rh": rows[i][2], "heat_index": ix["heat_index"][i],
        "heat_index_category": _cat(ix["heat_index"][i], HI_CATS), "utci": wb,
        "utci_category": _cat(ix["utci"][i], UTCI_CATS)},
        "thresholds_utci": dict(zip(("moderate", "high", "extreme"), GROUPS[group], strict=False)),
        "advice": pick(ADVICE[level]) + ([pick(GROUP_TIP[group])] if group in GROUP_TIP and level != "low" else []),
        "hours": hours, "source": "Open-Meteo hourly forecast; indices by ECMWF thermofeel",
        "basis": "Heat index (NOAA) and UTCI (shade) for the next 48 hours; the level uses the hottest hour's UTCI "
                 "against the official heat-stress lines, one category earlier for at-risk groups. Direct sun is hotter than these numbers."}
