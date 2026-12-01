"""Translate (English / Hindi / Hinglish) and the demo data: issues near the recording location, civic-only seeds.
The NLLB model is not loaded in tests (like the free live demo); its English <-> Hindi quality was checked by hand."""
import math

from app.core.db import session_scope
from app.ml import translate, translit
from app.models import Grievance

API = "/api/v1"


def test_hindi_to_hinglish_uses_common_spellings_and_silent_a():
    assert translit.to_hinglish("गली में नाली जाम है") == "Gali mein naali jaam hai"
    assert translit.to_hinglish("कमला नगर में बिजली नहीं है") == "Kamla nagar mein bijli nahi hai"      # schwa deletion
    assert translit.to_hinglish("नलों में बदबूदार पानी आ रहा है।").endswith("badbudar paani aa raha hai.")
    assert translit.to_hinglish("मच्छर बहुत बढ़ गए हैं") == "Machhar bahut badh gaye hain"


def test_hinglish_to_hindi_and_detection():
    assert translit.to_devanagari("Gali mein naali jaam hai, ganda paani sadak par aa raha hai") == \
        "गली में नाली जाम है, गंदा पानी सड़क पर आ रहा है"
    assert translate.detect("Bus stop ke paas kachre ka dher lag gaya hai") == "hinglish"
    assert translate.detect("The street light near the bus stop is off") == "en"
    assert translate.detect("मुख्य सड़क पर बड़ा गड्ढा है") == "hi"


def test_translate_endpoint_without_the_model(client):
    r = client.post(f"{API}/translate", json={"text": "गली में नाली जाम है", "to": "hinglish"})
    assert r.status_code == 200
    assert {k: r.json()[k] for k in ("text", "from", "to", "engine")} == {
        "text": "Gali mein naali jaam hai", "from": "hi", "to": "hinglish", "engine": "rules"}
    r = client.post(f"{API}/translate", json={"text": "Gali mein naali jaam hai", "to": "hi"})
    assert r.json()["text"] == "गली में नाली जाम है"
    same = client.post(f"{API}/translate", json={"text": "Pothole on the main road", "to": "en"}).json()
    assert same["engine"] == "none" and same["text"] == "Pothole on the main road"
    r = client.post(f"{API}/translate", json={"text": "Pothole on the main road", "to": "hi"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "translate_unavailable"
    assert client.post(f"{API}/translate", json={"text": "x", "to": "fr"}).status_code == 422


def _metres(a, b):
    dlat = (a[0] - b[0]) * 111_320
    dlng = (a[1] - b[1]) * 111_320 * math.cos(math.radians(a[0]))
    return math.hypot(dlat, dlng)


def test_demo_issues_near_the_recording_location(client, seeded):
    from seed_db import NEARBY_DEMO_CENTER as C
    counts = {}
    for radius in (250, 1000, 2000):
        r = client.get(f"{API}/public/nearby", params={"lat": C[0], "lng": C[1], "radius_m": radius})
        assert r.status_code == 200
        body = r.json()
        items = body["items"] if isinstance(body, dict) else body
        counts[radius] = len(items)
    assert counts == {250: 1, 1000: 5, 2000: 9}
    with session_scope() as db:
        near = [g for g in db.query(Grievance).all() if g.lat and _metres((g.lat, g.lng), C) < 5000]
        assert len(near) == 11 and all(g.ward_id == "DEMO-NEARBY" for g in near)  # not in the Hyderabad scorecard


def test_seed_pool_is_civic_only():
    import inspect
    import seed_db
    assert 'r["category"] != "other"' in inspect.getsource(seed_db.main)          # no pensions / ration cards


def test_scorecard_leaves_out_issues_outside_hyderabad(client, seeded):
    r = client.get(f"{API}/public/scorecard", params={"days": 365}).json()
    assert all(x["id"].startswith("W-") for x in r["rows"])
    assert sum(x["total"] for x in r["rows"]) == r["city"]["total"]
