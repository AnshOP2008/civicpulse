"""Localized text helper: built-in English/Hindi phrasebook for fixed system messages."""

PHRASES = {
    "Complaint registered": {"hi": "शिकायत दर्ज हुई"},
    "Status updated": {"hi": "स्थिति अपडेट हुई"},
    "Please confirm the fix": {"hi": "कृपया समाधान की पुष्टि करें"},
    "More citizens reported this": {"hi": "और नागरिकों ने इसकी शिकायत की"},
    "We are sorry. This looks like an emergency. Please call the numbers below right now.": {
        "hi": "यह आपात स्थिति लगती है। कृपया अभी नीचे दिए नंबरों पर कॉल करें।"},
    "Thank you. Please check the details and confirm your complaint.": {
        "hi": "धन्यवाद। कृपया विवरण देखकर अपनी शिकायत की पुष्टि करें।"},
    "Your complaint has been submitted.": {"hi": "आपकी शिकायत जमा हो गई है।"},
    "Similar complaints were already reported nearby. Would you like to add your voice to one of them?": {
        "hi": "पास में ऐसी शिकायतें पहले से दर्ज हैं। क्या आप उनमें से किसी में अपनी आवाज़ जोड़ना चाहेंगे?"},
    "Could you add a photo of the problem? It helps the officer. You can also skip.": {
        "hi": "क्या आप समस्या की एक फ़ोटो जोड़ सकते हैं? इससे अधिकारी को मदद मिलती है। चाहें तो छोड़ सकते हैं।"},
    "Please tell me about the problem you are facing.": {"hi": "कृपया अपनी समस्या बताइए।"},
    "Cancelled. You can start a new complaint any time.": {"hi": "रद्द कर दिया गया। आप कभी भी नई शिकायत शुरू कर सकते हैं।"},
}


def localize(text_en: str, lang: str, use_llm: bool = False) -> dict:
    """`use_llm` is accepted for call-site compatibility; translation is phrasebook-only."""
    if lang == "en" or not lang:
        return {"original": text_en, "en": text_en, "lang": "en"}
    if text_en in PHRASES and lang in PHRASES[text_en]:
        return {"original": PHRASES[text_en][lang], "en": text_en, "lang": lang}
    return {"original": text_en, "en": text_en, "lang": "en"}   # honest fallback: English, labelled as such
