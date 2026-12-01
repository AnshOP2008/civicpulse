"""Hinglish ⇄ Hindi script, by rules (no model).

Hinglish here means Hindi written in English letters, the way people type on phones ("gali mein naali jaam hai").
- to_hinglish(devanagari): letter-by-letter romanisation with schwa deletion (the silent "a": कमला → kamla,
  सड़क → sadak), plus a dictionary of common words so they come out the way people spell them (है → hai, में → mein).
- to_devanagari(hinglish): the reverse, for words in the dictionary first (civic vocabulary and everyday words),
  then a simple letter-group rule for the rest. Spelling in Hinglish varies a lot, so this is the weakest step.
"""
from __future__ import annotations

import re

# Common words: Hinglish spelling(s) → Hindi script. The first spelling is the one used when romanising.
WORDS: dict[str, tuple[str, ...]] = {
    "है": ("hai",), "हैं": ("hain",), "था": ("tha",), "थी": ("thi",), "थे": ("the",), "हो": ("ho",), "हुआ": ("hua",),
    "हुई": ("hui",), "हुए": ("hue",), "नहीं": ("nahi", "nahin", "nai"), "में": ("mein", "me", "mai"), "के": ("ke",),
    "की": ("ki",), "का": ("ka",), "को": ("ko",), "से": ("se",), "पर": ("par",), "पे": ("pe",), "और": ("aur",),
    "भी": ("bhi",), "तो": ("to",), "ही": ("hi",), "बहुत": ("bahut", "bohot", "bht"), "रहा": ("raha",), "रही": ("rahi",),
    "रहे": ("rahe",), "गया": ("gaya",), "गई": ("gayi", "gai"), "गए": ("gaye",), "कर": ("kar",), "करो": ("karo",),
    "करें": ("karein", "karen"), "कृपया": ("kripya", "please", "plz", "pls"), "जल्दी": ("jaldi",), "अभी": ("abhi",),
    "कब": ("kab",), "तक": ("tak",), "कुछ": ("kuch", "kuchh"), "कोई": ("koi",), "यहाँ": ("yahan", "yaha"),
    "वहाँ": ("wahan", "waha", "vahan"), "पास": ("paas", "pass"), "दिन": ("din",), "दिनों": ("dinon", "dino"),
    "सुबह": ("subah",), "शाम": ("shaam", "sham"), "रात": ("raat", "rat"), "हफ़्ते": ("hafte",), "हफ़्ता": ("hafta",),
    "महीने": ("mahine",), "पानी": ("paani", "pani"), "गंदा": ("ganda",), "गंदी": ("gandi",), "गंदे": ("gande",),
    "सड़क": ("sadak", "sadka", "sarak"), "गली": ("gali", "galli"), "नाली": ("naali", "nali"), "नाला": ("naala", "nala"),
    "जाम": ("jaam", "jam"), "कचरा": ("kachra", "kachara"), "कचरे": ("kachre",), "ढेर": ("dher",), "बदबू": ("badboo", "badbu"),
    "लग": ("lag",), "लगता": ("lagta",), "लगती": ("lagti",), "आ": ("aa",), "आता": ("aata", "ata"), "आती": ("aati", "ati"),
    "जा": ("ja",), "बिजली": ("bijli", "bijlee"), "खंभा": ("khamba", "khambha"), "खंभे": ("khambe",),
    "गड्ढा": ("gaddha", "gadda", "gaddha"), "गड्ढे": ("gaddhe", "gadde"), "चौराहा": ("chauraha", "chouraha"),
    "चौराहे": ("chaurahe",), "घर": ("ghar",), "घरों": ("gharon", "gharo"), "लोग": ("log",), "लोगों": ("logon", "logo"),
    "बच्चे": ("bachche", "bacche", "bachhe"), "मच्छर": ("machhar", "macchar", "machchar"), "बीमार": ("bimar", "beemar"),
    "टूटा": ("toota", "tuta"), "टूटी": ("tooti", "tuti"), "टूटे": ("toote", "tute"), "वजह": ("wajah", "vajah"),
    "काम": ("kaam", "kam"), "करना": ("karna",), "चल": ("chal",), "चलने": ("chalne",), "मजबूर": ("majboor", "majbur"),
    "रुक": ("ruk",), "रुका": ("ruka",), "रुके": ("ruke",), "पीने": ("peene", "pine"), "मिल": ("mil",),
    "बंद": ("band",), "खुला": ("khula",), "खुली": ("khuli",), "ठीक": ("theek", "thik"), "हाँ": ("haan", "han"),
    "जी": ("ji",), "वाला": ("wala", "vala"), "वाली": ("wali", "vali"), "वाले": ("wale", "vale"), "ऊपर": ("upar",),
    "नीचे": ("neeche", "niche"), "बारिश": ("baarish", "barish"), "मौसम": ("mausam",), "धुआँ": ("dhuan", "dhuaan"),
    "आग": ("aag",), "तार": ("taar", "tar"), "करंट": ("current", "karant"), "ट्रैफ़िक": ("traffic",),
    "सिग्नल": ("signal",), "बस": ("bus", "bas"), "स्टॉप": ("stop",), "स्कूल": ("school",), "रोड": ("road",),
    "लाइट": ("light",), "स्ट्रीट": ("street",), "फ़ुटपाथ": ("footpath",), "पाइप": ("pipe",), "लाइन": ("line",),
    "मेन": ("main",), "गेट": ("gate",), "मार्केट": ("market",), "ट्रांसफ़ॉर्मर": ("transformer",),
    "शिकायत": ("shikayat", "shikayat"), "समस्या": ("samasya",), "मदद": ("madad",), "सफ़ाई": ("safai", "safaai"),
    "हमारी": ("hamari", "hamaari"), "हमारे": ("hamare", "hamaare"), "हमारा": ("hamara", "hamaara"), "मेरी": ("meri",),
    "मेरे": ("mere",), "मेरा": ("mera",), "यह": ("yeh", "ye", "yah"), "वह": ("woh", "wo", "vah"), "इस": ("is",),
    "उस": ("us",), "कई": ("kai",), "दो": ("do",), "तीन": ("teen", "tin"), "चार": ("chaar", "char"),
    "पूरी": ("poori", "puri"), "पूरा": ("poora", "pura"), "बड़ा": ("bada", "bara"), "बड़ी": ("badi", "bari"),
    "छोटा": ("chhota", "chota"), "नया": ("naya",), "पुराना": ("purana",), "जगह": ("jagah", "jagha"),
}
_TO_DEVA: dict[str, str] = {}
for deva, spellings in WORDS.items():
    for sp in spellings:
        _TO_DEVA.setdefault(sp, deva)
_TO_ROMAN = {deva: spellings[0] for deva, spellings in WORDS.items()}

# ---------- Hindi script → Hinglish
CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f",
}
NUKTA = {"क": "क़", "ख": "ख़", "ग": "ग़", "ज": "ज़", "ड": "ड़", "ढ": "ढ़", "फ": "फ़"}
VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o",
          "औ": "au", "ऑ": "o"}
MATRAS = {"ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o"}
HALANT, NUKTA_SIGN, ANUSVARA, CANDRA, VISARGA = "्", "़", "ं", "ँ", "ः"
DEVA = re.compile(r"[ऀ-ॣ०-ॿ]+")   # not the danda (।), kept as a full stop
LABIALS = set("pbm")


def _syllables(word: str) -> list[list[str]]:
    """[[consonant(s), vowel, nasal]]; vowel 'A' marks the inherent (deletable) a."""
    out: list[list[str]] = []
    i, n = 0, len(word)
    while i < n:
        ch = word[i]
        if i + 1 < n and word[i + 1] == NUKTA_SIGN and ch in NUKTA:
            ch = NUKTA[ch]
            i += 1
        if ch in CONS:
            cons = CONS[ch]
            # conjuncts: consonant + halant + consonant ...
            while i + 1 < n and word[i + 1] == HALANT and i + 2 < n and word[i + 2] in CONS:
                nxt = word[i + 2]
                j = i + 2
                if j + 1 < n and word[j + 1] == NUKTA_SIGN and nxt in NUKTA:
                    nxt = NUKTA[nxt]
                    j += 1
                cons += CONS[nxt]
                i = j
            if i + 1 < n and word[i + 1] == HALANT:
                out.append([cons, "", ""])
                i += 2
                continue
            vowel = "A"
            if i + 1 < n and word[i + 1] in MATRAS:
                vowel = MATRAS[word[i + 1]]
                i += 1
            out.append([cons, vowel, ""])
        elif ch in VOWELS:
            out.append(["", VOWELS[ch], ""])
        elif ch in (ANUSVARA, CANDRA) and out:
            out[-1][2] = "n"
        elif ch == VISARGA and out:
            out[-1][2] = "h"
        i += 1
    return out


def _roman_word(word: str) -> str:
    if word in _TO_ROMAN:
        return _TO_ROMAN[word]
    syl = _syllables(word)
    k = len(syl)
    # schwa deletion: the last inherent a is silent; a medial one is silent between two sounded syllables (VC|CV)
    if k > 1 and syl[-1][1] == "A" and not syl[-1][2]:
        syl[-1][1] = ""
    for i in range(1, k - 1):
        if syl[i][1] == "A" and not syl[i][2] and syl[i - 1][1] not in ("", None) and syl[i + 1][1] != "" and syl[i + 1][0]:
            syl[i][1] = ""
    parts = []
    for i, (c, v, nas) in enumerate(syl):
        v = "a" if v == "A" else v
        if nas == "n" and i + 1 < k and syl[i + 1][0][:1] in LABIALS:
            nas = "m"
        parts.append(c + v + nas)
    return "".join(parts)


def to_hinglish(text: str) -> str:
    out = DEVA.sub(lambda m: _roman_word(m.group(0)), text)
    out = out.replace("।", ".")
    return out[:1].upper() + out[1:] if out else out


# ---------- Hinglish → Hindi script (dictionary first, then letter groups)
_R_CONS = sorted(
    [("chh", "छ"), ("kh", "ख"), ("gh", "घ"), ("ch", "च"), ("jh", "झ"), ("th", "थ"), ("dh", "ध"), ("ph", "फ"),
     ("bh", "भ"), ("sh", "श"), ("k", "क"), ("g", "ग"), ("j", "ज"), ("t", "त"), ("d", "द"), ("n", "न"), ("p", "प"),
     ("f", "फ़"), ("b", "ब"), ("m", "म"), ("y", "य"), ("r", "र"), ("l", "ल"), ("v", "व"), ("w", "व"), ("s", "स"),
     ("h", "ह"), ("z", "ज़"), ("q", "क़"), ("x", "क्स"), ("c", "क")], key=lambda x: -len(x[0]))
_R_VOW = sorted([("aa", ("आ", "ा")), ("ai", ("ऐ", "ै")), ("au", ("औ", "ौ")), ("ee", ("ई", "ी")), ("oo", ("ऊ", "ू")),
                 ("a", ("अ", "")), ("i", ("इ", "ि")), ("u", ("उ", "ु")), ("e", ("ए", "े")), ("o", ("ओ", "ो"))],
                key=lambda x: -len(x[0]))
LATIN_WORD = re.compile(r"[A-Za-z]+")


def _deva_word(w: str) -> str:
    low = w.lower()
    if low in _TO_DEVA:
        return _TO_DEVA[low]
    out, i, prev_cons = "", 0, False
    while i < len(low):
        for r, d in _R_VOW:
            if low.startswith(r, i):
                last = i + len(r) == len(low)
                if prev_cons:
                    # a final "a" sounds long in Hinglish (raha → रहा), elsewhere it is the inherent vowel
                    out += "ा" if (r == "a" and last and len(low) > 2) else (d[1] if r != "i" or not last else "ी")
                else:
                    out += d[0]
                i += len(r)
                prev_cons = False
                break
        else:
            for r, d in _R_CONS:
                if low.startswith(r, i):
                    if prev_cons:
                        out += HALANT
                    out += d
                    i += len(r)
                    prev_cons = True
                    break
            else:
                out += low[i]
                i += 1
                prev_cons = False
    return out


def to_devanagari(text: str) -> str:
    return LATIN_WORD.sub(lambda m: _deva_word(m.group(0)), text)


HINGLISH_HINTS = {sp for sps in WORDS.values() for sp in sps if sp not in {
    "bus", "stop", "school", "road", "light", "street", "footpath", "pipe", "line", "main", "gate", "market",
    "transformer", "traffic", "signal", "current", "please", "plz", "pls", "is", "us", "do", "to", "the", "pass",
    "band", "log", "tar", "char", "tin", "me", "hi", "han", "bas", "rat", "kam", "jam", "ja", "aa", "ho", "se",
    "pe", "ki", "ke", "ka", "ko", "par", "wo", "ye", "din", "lag", "mil", "chal", "ruk"}}


def looks_hinglish(text: str) -> bool:
    """Latin-script text with at least two clearly Hindi words (e.g. hai, nahi, paani, raha)."""
    if DEVA.search(text):
        return False
    words = [w.lower() for w in LATIN_WORD.findall(text)]
    return sum(w in HINGLISH_HINTS for w in words) >= 2
