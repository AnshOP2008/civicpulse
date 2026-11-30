"""Live providers: brief retries, last-real-reading fallback marked stale, and an honest failure when there is none."""
import httpx
import pytest


def _status(code):
    req = httpx.Request("GET", "https://example.test/x")
    return httpx.HTTPStatusError("x", request=req, response=httpx.Response(code, request=req))


@pytest.fixture
def prov(monkeypatch):
    from app.climate import providers as P
    monkeypatch.setattr(P, "RETRY_WAITS", (0, 0))
    P._last_good.clear()
    return P


def test_retries_then_succeeds(prov, monkeypatch):
    calls = iter([_status(429), httpx.ReadTimeout("slow"), {"ok": 1}])

    def fake(url, timeout):
        v = next(calls)
        if isinstance(v, Exception):
            raise v
        return v
    monkeypatch.setattr(prov, "_get_once", fake)
    assert prov.fetch_json("https://api.example.test/a") == {"ok": 1}


def test_stale_fallback_is_marked(prov, monkeypatch):
    monkeypatch.setattr(prov, "_get_once", lambda url, timeout: {"temp": 30})
    prov.fetch_json("https://api.example.test/b")

    def down(url, timeout):
        raise _status(429)
    monkeypatch.setattr(prov, "_get_once", down)
    got = prov.fetch_json("https://api.example.test/b")
    assert got["temp"] == 30 and got["_stale_from"]
    one = prov._one("weather", "https://api.example.test/b")
    assert one["available"] and one["stale"] is True and one["retrieved_at"] == got["_stale_from"]


def test_no_earlier_reading_is_unavailable(prov, monkeypatch):
    def down(url, timeout):
        raise _status(503)
    monkeypatch.setattr(prov, "_get_once", down)
    with pytest.raises(httpx.HTTPStatusError):
        prov.fetch_json("https://api.example.test/c")
    assert prov._one("weather", "https://api.example.test/c")["available"] is False


def test_client_errors_are_not_retried(prov, monkeypatch):
    n = {"c": 0}

    def bad(url, timeout):
        n["c"] += 1
        raise _status(400)
    monkeypatch.setattr(prov, "_get_once", bad)
    with pytest.raises(httpx.HTTPStatusError):
        prov.fetch_json("https://api.example.test/d")
    assert n["c"] == 1


def test_mirror_host_used_when_primary_rate_limited(prov, monkeypatch):
    seen = []

    def fake(url, timeout):
        seen.append(url.split("/")[2])
        if url.startswith("https://api.open-meteo.com/"):
            raise _status(429)
        return {"current": {"temperature_2m": 25.3}}
    monkeypatch.setattr(prov, "_get_once", fake)
    got = prov.fetch_json("https://api.open-meteo.com/v1/forecast?latitude=1&longitude=2")
    assert got["current"]["temperature_2m"] == 25.3 and "_stale_from" not in got
    assert seen[-1] == "previous-runs-api.open-meteo.com" and seen.count("api.open-meteo.com") == 1
