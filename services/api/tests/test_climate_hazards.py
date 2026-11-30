"""Waterlogging risk index, heavy-rain trigger and nudges, rain impact on complaints, heatwave rules.
Every provider call is mocked."""
from datetime import datetime, timedelta, timezone

import pytest

API = "/api/v1"
IST = timezone(timedelta(hours=5, minutes=30))


def _today(offset=0) -> str:
    return (datetime.now(IST).date() + timedelta(days=offset)).isoformat()


def _weather_payload(rain_by_day: dict[str, float], tmax_by_day: dict[str, float], hourly_rain: float = 0.0) -> dict:
    days = [_today(i) for i in range(-2, 5)]
    now = datetime.now(IST).replace(minute=0, second=0, microsecond=0)
    hours = [(now + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(-3, 48)]
    return {
        "current": {"temperature_2m": 30, "weather_code": 3, "time": hours[3]},
        "daily": {"time": days, "precipitation_sum": [rain_by_day.get(d, 0.0) for d in days],
                  "precipitation_probability_max": [50] * 7, "temperature_2m_max": [tmax_by_day.get(d, 33.0) for d in days],
                  "temperature_2m_min": [22] * 7, "wind_gusts_10m_max": [20] * 7, "weather_code": [3] * 7,
                  "uv_index_max": [6] * 7},
        "hourly": {"time": hours, "temperature_2m": [30] * len(hours), "precipitation_probability": [40] * len(hours),
                   "precipitation": [hourly_rain if i == 10 else 0.0 for i in range(len(hours))],
                   "weather_code": [3] * len(hours), "wind_gusts_10m": [20] * len(hours)},
    }


@pytest.fixture
def fake_weather(monkeypatch):
    """Install a weather payload for every forecast call; air/river calls fail (reported unavailable)."""
    from app.climate import providers

    state = {"payload": _weather_payload({}, {})}

    def fetch(url, **k):
        if url.startswith("https://api.open-meteo.com/v1/forecast"):
            return state["payload"]
        raise OSError("not mocked")
    monkeypatch.setattr(providers, "fetch_json", fetch)
    providers._cache.clear()
    yield state
    providers._cache.clear()


# ---------------------------------------------------------------- heat
def test_imd_heatwave_rules():
    from app.climate.heat import classify
    assert classify(40.0, 35.5) == "heatwave"           # departure 4.5 at the 40 °C floor
    assert classify(39.9, 30.0) is None                  # big departure but below 40 °C
    assert classify(41.0, 37.0) is None                  # departure 4.0
    assert classify(45.0, 44.0) == "heatwave"            # absolute rule
    assert classify(42.0, 35.5) == "severe"              # departure 6.5
    assert classify(47.0, 46.5) == "severe"              # absolute severe
    assert classify(46.0, None) == "heatwave" and classify(43.0, None) is None
    assert classify(None, 30) is None


def test_normals_file_is_complete_and_plausible():
    from app.climate import heat
    n = heat.normals()
    assert len(n["normal_tmax_c"]) == 365 and n["period"] == "2015-2021"
    assert heat.normal_for("2024-02-29") == heat.normal_for("2024-02-28")
    assert 33 < heat.normal_for("2026-05-10") < 42 and 24 < heat.normal_for("2026-12-25") < 32


def test_summary_heatwave_replaces_hot_day_warning(client, fake_weather):
    from app.climate import heat
    d1 = _today(1)
    normal = heat.normal_for(d1)
    hot = max(40.0, normal + 5.0)
    fake_weather["payload"] = _weather_payload({}, {d1: hot})
    s = client.get(f"{API}/climate/summary", params={"lat": 17.4, "lng": 78.48}).json()
    assert s["heat"]["level"] in ("heatwave", "severe")
    day = next(d for d in s["heat"]["days"] if d["date"] == d1)
    assert day["normal"] == normal and day["departure"] == pytest.approx(hot - normal, abs=0.05)
    kinds = [w["kind"] for w in s["warnings"] if w.get("date") == d1]
    assert "heatwave" in kinds and "heat" not in kinds
    w = next(w for w in s["warnings"] if w["kind"] == "heatwave")
    assert w["title"]["hi"] and w["detail"]["hi"]
    assert len(s["heat"]["safety"]["en"]) == len(s["heat"]["safety"]["hi"]) >= 4
    h = client.get(f"{API}/climate/heat", params={"lat": 17.4, "lng": 78.48}).json()
    assert h["level"] == s["heat"]["level"]


def test_far_away_locations_only_use_absolute_heat_rules(fake_weather):
    from app.climate import heat
    out = heat.assess([{"date": _today(), "t_max": 44.0}], 28.6, 77.2)       # Delhi: no Hyderabad normal
    assert out["normals_apply"] is False and out["days"][0]["normal"] is None and out["level"] is None


# ---------------------------------------------------------------- heavy rain trigger + banner
def test_rain_trigger_rules():
    from app.climate.waterlogging import rain_trigger
    now = datetime.now(IST)
    t, tm, later = _today(), _today(1), _today(3)
    hour = (now + timedelta(hours=5)).strftime("%Y-%m-%dT%H:00")
    assert rain_trigger([{"date": tm, "rain_mm": 70.0}], [], now)["reason"] == "heavy_day"
    assert rain_trigger([{"date": t, "rain_mm": 64.4}], [], now) is None            # just below IMD heavy
    assert rain_trigger([{"date": later, "rain_mm": 120.0}], [], now) is None       # beyond tomorrow
    ev = rain_trigger([{"date": t, "rain_mm": 30.0}], [{"time": hour, "rain_mm": 25.0}], now)
    assert ev["reason"] == "intense_hour" and ev["peak_hourly_mm"] == 25.0
    past = (now - timedelta(hours=3)).strftime("%Y-%m-%dT%H:00")
    assert rain_trigger([], [{"time": past, "rain_mm": 40.0}], now) is None          # already over


def test_rain_outlook_endpoint(client, fake_weather):
    fake_weather["payload"] = _weather_payload({_today(1): 82.0}, {})
    r = client.get(f"{API}/climate/rain-outlook", params={"lat": 17.41, "lng": 78.47}).json()
    assert r["heavy_rain_expected"] is True and r["event"]["date"] == _today(1) and r["event"]["rain_mm"] == 82.0
    from app.climate import providers
    providers._cache.clear()
    fake_weather["payload"] = _weather_payload({_today(1): 10.0}, {})
    r = client.get(f"{API}/climate/rain-outlook", params={"lat": 17.41, "lng": 78.47}).json()
    assert r["heavy_rain_expected"] is False and r["event"] is None


def test_rain_outlook_unavailable_when_provider_down(client, monkeypatch):
    from app.climate import providers
    monkeypatch.setattr(providers, "fetch_json", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    providers._cache.clear()
    r = client.get(f"{API}/climate/rain-outlook", params={"lat": 17.2, "lng": 78.2}).json()
    assert r["available"] is False and r["heavy_rain_expected"] is False
    providers._cache.clear()


# ---------------------------------------------------------------- waterlogging index
def test_waterlogging_index_endpoint(client, seeded):
    r = client.get(f"{API}/climate/waterlogging").json()
    assert r["kind"] == "risk_index" and len(r["localities"]) == 30
    levels = [x["level"] for x in r["localities"]]
    assert levels.count("high") == levels.count("medium") == levels.count("low") == 10
    scores = [x["score"] for x in r["localities"]]
    assert scores == sorted(scores, reverse=True) and all(0 <= s <= 1 for s in scores)
    assert abs(sum(r["score_weights"].values()) - 1) < 1e-6
    v = r["validation"]
    assert v["n_named"] + v["n_not_named"] == 30 and 0 <= v["auc_index"] <= 1 and v["source_url"].startswith("https://")
    assert r["listed_source_url"].startswith("https://")


def test_nearest_hotspot_and_distance():
    from app.climate import waterlogging as wl
    spots = {"localities": [{"id": "A", "name": "A", "level": "high", "lat": 17.40, "lng": 78.40},
                            {"id": "B", "name": "B", "level": "low", "lat": 17.401, "lng": 78.401}]}
    assert wl.nearest_hotspot(spots, 17.405, 78.40)["id"] == "A"
    assert wl.nearest_hotspot(spots, 17.50, 78.40) is None                       # ~11 km away
    assert wl.nearest_hotspot({"localities": [spots["localities"][1]]}, 17.401, 78.401) is None   # low level ignored


# ---------------------------------------------------------------- rain impact
def test_rain_impact_lists_complaints_since_rain(client, seeded, monkeypatch):
    from app.climate import rain_impact
    start = (datetime.now(IST) - timedelta(days=30)).strftime("%Y-%m-%dT%H:00")
    monkeypatch.setattr(rain_impact, "recent_rain", lambda lat, lng: {
        "available": True, "hours": [(start, 12.0), (start, 9.0)], "retrieved_at": "x", "source": "s"})
    r = client.get(f"{API}/climate/rain-impact", params={"lat": 17.385, "lng": 78.4867}).json()
    assert r["rained"] is True and r["rain_48h_mm"] == 21.0 and r["rain_started"] == start
    assert set(r["counts"]) == {"drainage", "water", "roads", "power"}
    assert r["total"] == sum(r["counts"].values()) and r["total"] > 0
    assert len(r["complaints"]) == min(50, r["total"])
    assert all(c["category"] in r["counts"] and c["distance_km"] <= 15 and c["created_at"] >= "" for c in r["complaints"])


def test_rain_impact_below_threshold_and_unavailable(client, monkeypatch):
    from app.climate import rain_impact
    monkeypatch.setattr(rain_impact, "recent_rain", lambda lat, lng: {
        "available": True, "hours": [("2026-01-01T10:00", 5.0)], "retrieved_at": "x", "source": "s"})
    r = client.get(f"{API}/climate/rain-impact").json()
    assert r["rained"] is False and r["total"] == 0 and r["complaints"] == []
    monkeypatch.setattr(rain_impact, "recent_rain", lambda lat, lng: {"available": False, "error": "down"})
    r = client.get(f"{API}/climate/rain-impact").json()
    assert r["available"] is False and "counts" not in r


# ---------------------------------------------------------------- alert engine
def test_heavy_rain_nudge_and_hotspot_warning_are_sent_once(client, seeded, monkeypatch):
    from sqlalchemy import select
    from app.climate import alert_engine as ae, waterlogging
    from app.core.db import session_scope
    from app.models import Notification, Profile

    with session_scope() as db:
        spots = waterlogging.hotspots(db)
        top = next(x for x in spots["localities"] if x["level"] == "high")
        p = db.execute(select(Profile).where(Profile.role == "citizen", Profile.is_active.is_(True))).scalars().first()
        p.home_lat, p.home_lng, saved = top["lat"] + 0.002, top["lng"], (p.home_lat, p.home_lng)
        pid = p.id
    day = _today(1)
    monkeypatch.setattr(ae.flood, "forecast_all", lambda: {"districts": []})
    monkeypatch.setattr(ae, "official_for", lambda lat, lng: {"alerts": []})
    monkeypatch.setattr(ae.service, "summarize", lambda lat, lng: {
        "warnings": [], "weather": {"available": True, "daily": [{"date": day, "rain_mm": 90.0}], "hourly": []}})
    try:
        with session_scope() as db:
            first = ae.run(db)
        with session_scope() as db:
            second = ae.run(db)
        assert first["rain_nudge"] > 0 and first["waterlogging"] >= 1 and second == {}
        with session_scope() as db:
            keys = {n.dedupe_key: n for n in db.execute(select(Notification).where(Notification.user_id == pid)).scalars()}
            assert f"rain-nudge:{day}" in keys and keys[f"rain-nudge:{day}"].link == "/app/report"
            wl = keys[f"wlog:{top['id']}:{day}"]
            assert top["name"] in wl.title["en"] and "not a prediction" in wl.body["en"]
    finally:
        with session_scope() as db:
            p = db.get(Profile, pid)
            p.home_lat, p.home_lng = saved
