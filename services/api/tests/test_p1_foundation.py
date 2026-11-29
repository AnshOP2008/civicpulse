"""PII masking, emergency keywords (true + false positives), language identification, meta + health endpoints."""
from app.core.config import get_settings
from app.pipeline import safety


def test_pii_masking():
    t = "Call me on +91 98480 22338 or 9848022338, aadhaar 1234 5678 9012, pan ABCDE1234F, mail a.b@x.com"
    m = safety.mask_pii(t)
    for raw in ("98480", "9848022338", "1234 5678 9012", "ABCDE1234F", "a.b@x.com"):
        assert raw not in m
    for tok in ("[PHONE]", "[AADHAAR]", "[PAN]", "[EMAIL]"):
        assert tok in m


def test_emergency_true_positives():
    for t in ["Live wire fell near the school gate", "बिजली का तार सड़क पर गिरा है", "गली में आग लगी है",
              "bijli ka taar gir gaya hai", "Gas leak in our building"]:
        r = safety.detect_emergency(t)
        assert r["is_emergency"], t


def test_emergency_false_positives():
    for t in ["current bill is too high this month", "there is danger of mosquitoes", "streetlight not working",
              "fire station road has potholes"]:
        assert not safety.detect_emergency(t)["is_emergency"], t


def test_language_identification():
    assert safety.identify_language("पानी नहीं आ रहा")["language"] == "hi"
    t = safety.identify_language("Miyapur mein sadak par bada gaddha hai")
    assert t["language"] == "hi" and t["script"] == "latin" and t["is_code_mixed"]
    assert safety.identify_language("The streetlight is broken")["language"] == "en"


def test_health_and_meta(client):
    h = client.get("/api/v1/health").json()
    assert h["status"] in ("ok", "degraded") and set(h["providers"]) >= {"db", "embeddings", "classifier"}
    deps = client.get("/api/v1/meta/departments").json()
    assert len(deps) == 11 and all(set(d["name"]) == {"en", "hi"} for d in deps)
    assert all(set(q["question"]) == {"en", "hi"} for d in deps for q in d["required_fields"])
    assert len(client.get("/api/v1/meta/wards").json()) == 30
    gj = client.get("/api/v1/meta/wards.geojson").json()
    assert gj["type"] == "FeatureCollection" and len(gj["features"]) == 30
    assert {c["number"] for c in client.get("/api/v1/meta/emergency-contacts").json()} == {"112", "108", "101", "1912"}
    e = client.get("/api/v1/meta/assets/NOPE").json()
    assert e["error"]["code"] == "not_found"
