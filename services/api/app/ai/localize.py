"""Localized text helper: built-in phrasebook (Hindi, Telugu, Urdu) for fixed system messages."""

PHRASES = {
    'Complaint registered': {'hi': 'शिकायत दर्ज हुई', 'te': 'ఫిర్యాదు నమోదైంది', 'ur': 'شکایت درج ہو گئی'},
    'Status updated': {'hi': 'स्थिति अपडेट हुई', 'te': 'స్థితి నవీకరించబడింది', 'ur': 'صورتحال اپ ڈیٹ ہوئی'},
    'Please confirm the fix': {'hi': 'कृपया समाधान की पुष्टि करें', 'te': 'దయచేసి పరిష్కారాన్ని నిర్ధారించండి', 'ur': 'براہ کرم حل کی تصدیق کریں'},
    'More citizens reported this': {'hi': 'और नागरिकों ने इसकी शिकायत की', 'te': 'మరింత మంది పౌరులు దీనిని నివేదించారు', 'ur': 'مزید شہریوں نے اس کی شکایت کی'},
    'We are sorry. This looks like an emergency. Please call the numbers below right now.': {'hi': 'यह आपात स्थिति लगती है। कृपया अभी नीचे दिए नंबरों पर कॉल करें।', 'te': 'క్షమించండి. ఇది అత్యవసర పరిస్థితిలా ఉంది. దయచేసి వెంటనే కింది నంబర్లకు కాల్ చేయండి.', 'ur': 'یہ ہنگامی صورتحال لگتی ہے۔ براہ کرم ابھی نیچے دیے گئے نمبروں پر کال کریں۔'},
    'Thank you. Please check the details and confirm your complaint.': {'hi': 'धन्यवाद। कृपया विवरण देखकर अपनी शिकायत की पुष्टि करें।', 'te': 'ధన్యవాదాలు. దయచేసి వివరాలు చూసి మీ ఫిర్యాదును నిర్ధారించండి.', 'ur': 'شکریہ۔ براہ کرم تفصیلات دیکھ کر اپنی شکایت کی تصدیق کریں۔'},
    'Your complaint has been submitted.': {'hi': 'आपकी शिकायत जमा हो गई है।', 'te': 'మీ ఫిర్యాదు సమర్పించబడింది.', 'ur': 'آپ کی شکایت جمع ہو گئی ہے۔'},
    'Similar complaints were already reported nearby. Would you like to add your voice to one of them?': {'hi': 'पास में ऐसी शिकायतें पहले से दर्ज हैं। क्या आप उनमें से किसी में अपनी आवाज़ जोड़ना चाहेंगे?', 'te': 'దగ్గరలో ఇలాంటి ఫిర్యాదులు ఇప్పటికే ఉన్నాయి. వాటిలో ఒకదానికి మీ మద్దతు జోడించాలనుకుంటున్నారా?', 'ur': 'قریب میں ایسی شکایات پہلے سے درج ہیں۔ کیا آپ ان میں سے کسی میں اپنی آواز شامل کرنا چاہیں گے؟'},
    'Could you add a photo of the problem? It helps the officer. You can also skip.': {'hi': 'क्या आप समस्या की एक फ़ोटो जोड़ सकते हैं? इससे अधिकारी को मदद मिलती है। चाहें तो छोड़ सकते हैं।', 'te': 'సమస్య ఫోటో జోడించగలరా? అది అధికారికి సహాయపడుతుంది. వద్దనుకుంటే దాటవేయవచ్చు.', 'ur': 'کیا آپ مسئلے کی ایک تصویر شامل کر سکتے ہیں؟ اس سے افسر کو مدد ملتی ہے۔ چاہیں تو چھوڑ سکتے ہیں۔'},
    'Please tell me about the problem you are facing.': {'hi': 'कृपया अपनी समस्या बताइए।', 'te': 'మీరు ఎదుర్కొంటున్న సమస్య గురించి చెప్పండి.', 'ur': 'براہ کرم اپنا مسئلہ بتائیں۔'},
    'Cancelled. You can start a new complaint any time.': {'hi': 'रद्द कर दिया गया। आप कभी भी नई शिकायत शुरू कर सकते हैं।', 'te': 'రద్దు చేయబడింది. మీరు ఎప్పుడైనా కొత్త ఫిర్యాదు ప్రారంభించవచ్చు.', 'ur': 'منسوخ کر دیا گیا۔ آپ کسی بھی وقت نئی شکایت شروع کر سکتے ہیں۔'},
    'Sorry, I could not find this in the service guide.': {'hi': 'क्षमा करें, यह सेवा गाइड में नहीं मिला।', 'te': 'క్షమించండి, ఇది సేవా గైడ్‌లో దొరకలేదు.', 'ur': 'معاف کیجیے، یہ سروس گائیڈ میں نہیں ملا۔'},
    'Thank you. Your voice was added to the existing complaint.': {'hi': 'धन्यवाद। आपकी आवाज़ मौजूदा शिकायत में जोड़ दी गई।', 'te': 'ధన్యవాదాలు. మీ మద్దతు ఇప్పటికే ఉన్న ఫిర్యాదుకు జోడించబడింది.', 'ur': 'شکریہ۔ آپ کی آواز موجودہ شکایت میں شامل کر دی گئی۔'},
    'What would you like to change?': {'hi': 'आप क्या बदलना चाहेंगे?', 'te': 'మీరు ఏమి మార్చాలనుకుంటున్నారు?', 'ur': 'آپ کیا بدلنا چاہیں گے؟'},
}


def localize(text_en: str, lang: str) -> dict:
    """{original, en, lang} for a fixed system message: the phrasebook translation, else English labelled as such."""
    if lang == "en" or not lang:
        return {"original": text_en, "en": text_en, "lang": "en"}
    if text_en in PHRASES and lang in PHRASES[text_en]:
        return {"original": PHRASES[text_en][lang], "en": text_en, "lang": lang}
    return {"original": text_en, "en": text_en, "lang": "en"}   # honest fallback: English, labelled as such
