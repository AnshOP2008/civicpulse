"""Climate summary for one location: current conditions, air quality with health advice, rainfall history and
outlook, river flow, and forecast-based warnings.

Warnings here are rules applied to the provider's forecast (thresholds below), labelled as such. They are not
official warnings; official NDMA/IMD alerts are shown separately."""
from datetime import datetime

from . import heat, providers, waterlogging

HYDERABAD = {"lat": 17.385, "lng": 78.4867, "label": "Hyderabad"}

# US AQI bands (EPA), with short bilingual advice.
AQI_BANDS = [
    (50, "good", {"en": "Good", "hi": "अच्छा"}, {"en": "Air is clean. Enjoy outdoor activities.", "hi": "हवा साफ़ है। बाहर की गतिविधियों का आनंद लें।"}),
    (100, "moderate", {"en": "Moderate", "hi": "मध्यम"}, {"en": "Unusually sensitive people should limit long outdoor exertion.", "hi": "बहुत संवेदनशील लोग बाहर लंबी मेहनत कम करें।"}),
    (150, "sensitive", {"en": "Unhealthy for sensitive groups", "hi": "संवेदनशील लोगों के लिए अस्वास्थ्यकर"}, {"en": "Children, older adults and people with asthma or heart disease should reduce outdoor exertion.", "hi": "बच्चे, बुज़ुर्ग और दमा या हृदय रोग वाले लोग बाहर मेहनत कम करें।"}),
    (200, "unhealthy", {"en": "Unhealthy", "hi": "अस्वास्थ्यकर"}, {"en": "Everyone should reduce outdoor exertion; sensitive groups should stay indoors.", "hi": "सभी लोग बाहर मेहनत कम करें; संवेदनशील लोग घर के अंदर रहें।"}),
    (300, "very_unhealthy", {"en": "Very unhealthy", "hi": "बहुत अस्वास्थ्यकर"}, {"en": "Avoid outdoor activity. Wear a well-fitted N95 mask if you must go out.", "hi": "बाहर जाने से बचें। ज़रूरी हो तो अच्छी तरह फिट N95 मास्क पहनें।"}),
    (10_000, "hazardous", {"en": "Hazardous", "hi": "खतरनाक"}, {"en": "Health alert: stay indoors with windows closed.", "hi": "स्वास्थ्य चेतावनी: खिड़कियाँ बंद करके घर के अंदर रहें।"}),
]
# Forecast rule thresholds (IMD rainfall categories; Beaufort gale; plains heat).
HEAVY_RAIN_MM, VERY_HEAVY_MM, EXTREME_RAIN_MM = 64.5, 115.6, 204.5
GALE_KMH = 62
HOT_DAY_C = 40
THUNDER_CODES = {95, 96, 99}
WEATHER_TEXT = {0: ("Clear sky", "साफ़ आसमान"), 1: ("Mainly clear", "ज़्यादातर साफ़"), 2: ("Partly cloudy", "आंशिक बादल"),
                3: ("Overcast", "घने बादल"), 45: ("Fog", "कोहरा"), 48: ("Fog", "कोहरा"), 51: ("Light drizzle", "हल्की फुहार"),
                53: ("Drizzle", "फुहार"), 55: ("Heavy drizzle", "तेज़ फुहार"), 61: ("Light rain", "हल्की बारिश"),
                63: ("Rain", "बारिश"), 65: ("Heavy rain", "भारी बारिश"), 80: ("Rain showers", "बौछारें"),
                81: ("Rain showers", "बौछारें"), 82: ("Violent showers", "तेज़ बौछारें"), 95: ("Thunderstorm", "आंधी-तूफ़ान"),
                96: ("Thunderstorm with hail", "ओलों के साथ तूफ़ान"), 99: ("Thunderstorm with hail", "ओलों के साथ तूफ़ान")}


def aqi_band(aqi: float | None) -> dict | None:
    if aqi is None:
        return None
    cap, key, label, advice = next(b for b in AQI_BANDS if aqi <= b[0])
    return {"key": key, "label": label, "advice": advice}


def weather_text(code) -> dict:
    en, hi = WEATHER_TEXT.get(int(code) if code is not None else -1, ("—", "—"))
    return {"en": en, "hi": hi}


def _series(block: dict, key: str) -> list:
    return [{"time": t, "value": v} for t, v in zip(block.get("time", []), block.get(key, []), strict=False)]


def summarize(lat: float, lng: float, label: str | None = None) -> dict:
    env = providers.environment(lat, lng)
    today = datetime.now().date().isoformat()
    out = {"location": {"lat": lat, "lng": lng, "label": label}, "generated_at": providers.now_iso(), "warnings": []}

    w = env["weather"]
    if w["available"]:
        d = w["data"]
        cur, daily, hourly = d.get("current", {}), d.get("daily", {}), d.get("hourly", {})
        days = daily.get("time", [])
        past = [{"date": t, "rain_mm": r} for t, r in zip(days, daily.get("precipitation_sum", []), strict=False) if t < today]
        ahead = [{"date": t, "rain_mm": r, "rain_chance": p, "t_max": hi, "t_min": lo, "gust_max": g,
                  "weather_code": c, "weather": weather_text(c), "uv_max": uv}
                 for t, r, p, hi, lo, g, c, uv in zip(days, daily.get("precipitation_sum", []),
                                                      daily.get("precipitation_probability_max", []),
                                                      daily.get("temperature_2m_max", []), daily.get("temperature_2m_min", []),
                                                      daily.get("wind_gusts_10m_max", []), daily.get("weather_code", []),
                                                      daily.get("uv_index_max", []), strict=False) if t >= today]
        valid_past = [p["rain_mm"] for p in past if p["rain_mm"] is not None]
        out["weather"] = {
            "available": True, "source": w["source"], "retrieved_at": w["retrieved_at"], "stale": bool(w.get("stale")),
            "current": {"temperature_c": cur.get("temperature_2m"), "feels_like_c": cur.get("apparent_temperature"),
                        "humidity_pct": cur.get("relative_humidity_2m"), "precipitation_mm": cur.get("precipitation"),
                        "wind_kmh": cur.get("wind_speed_10m"), "gust_kmh": cur.get("wind_gusts_10m"),
                        "wind_dir_deg": cur.get("wind_direction_10m"), "is_day": cur.get("is_day"),
                        "weather_code": cur.get("weather_code"), "weather": weather_text(cur.get("weather_code")),
                        "time": cur.get("time")},
            "daily": ahead,
            "hourly": [{"time": t, "temperature_c": tc, "rain_chance": pp, "rain_mm": pr, "weather_code": wc, "gust_kmh": g}
                       for t, tc, pp, pr, wc, g in zip(hourly.get("time", []), hourly.get("temperature_2m", []),
                                                       hourly.get("precipitation_probability", []), hourly.get("precipitation", []),
                                                       hourly.get("weather_code", []), hourly.get("wind_gusts_10m", []), strict=False)],
            "rain_history": past,
            "rain_last_30d_mm": round(sum(valid_past), 1) if len(valid_past) == len(past) and past else None,
            "rain_next_7d_mm": round(sum(a["rain_mm"] for a in ahead if a["rain_mm"] is not None), 1) if ahead else None,
        }
        out["warnings"] += forecast_warnings(ahead, out["weather"]["hourly"])
        out["heat"] = heat.assess(ahead, lat, lng)
        hw = heat.warnings(out["heat"])
        if hw:                       # an IMD heatwave warning replaces the plain "very hot day" one for that date
            dates = {x["date"] for x in hw}
            out["warnings"] = [x for x in out["warnings"] if not (x["kind"] == "heat" and x.get("date") in dates)] + hw
        out["rain_outlook"] = waterlogging.outlook_from_summary(out)
    else:
        out["weather"] = {"available": False, "error": w["error"], "source": w["source"]}
        out["heat"] = {"available": False}
        out["rain_outlook"] = {"available": False, "heavy_rain_expected": False}

    a = env["air"]
    if a["available"]:
        d = a["data"]
        cur, hourly = d.get("current", {}), d.get("hourly", {})
        now_hour = (cur.get("time") or "")[:13]
        fc = [{"time": t, "us_aqi": q, "pm2_5": p25, "pm10": p10}
              for t, q, p25, p10 in zip(hourly.get("time", []), hourly.get("us_aqi", []), hourly.get("pm2_5", []),
                                        hourly.get("pm10", []), strict=False) if t[:13] >= now_hour]
        next24 = [x["us_aqi"] for x in fc[:24] if x["us_aqi"] is not None]
        out["air"] = {"available": True, "source": a["source"], "retrieved_at": a["retrieved_at"], "stale": bool(a.get("stale")),
                      "basis": "CAMS model estimate (US AQI scale), not a ground-station reading.",
                      "current": {"us_aqi": cur.get("us_aqi"), "pm2_5": cur.get("pm2_5"), "pm10": cur.get("pm10"),
                                  "no2": cur.get("nitrogen_dioxide"), "o3": cur.get("ozone"), "co": cur.get("carbon_monoxide"),
                                  "so2": cur.get("sulphur_dioxide"), "band": aqi_band(cur.get("us_aqi")), "time": cur.get("time")},
                      "forecast": fc[:72],
                      "next_24h_max": max(next24) if next24 else None, "next_24h_band": aqi_band(max(next24)) if next24 else None}
        if next24 and max(next24) > 150:
            band = aqi_band(max(next24))
            out["warnings"].append({"kind": "air", "severity": "high" if max(next24) > 200 else "medium",
                                    "title": {"en": f"Air quality forecast: {band['label']['en']}", "hi": f"वायु गुणवत्ता पूर्वानुमान: {band['label']['hi']}"},
                                    "detail": band["advice"], "value": max(next24), "basis": "provider forecast"})
    else:
        out["air"] = {"available": False, "error": a["error"], "source": a["source"]}

    r = env["river"]
    if r["available"]:
        daily = r["data"].get("daily", {})
        out["river"] = {"available": True, "source": r["source"], "retrieved_at": r["retrieved_at"], "stale": bool(r.get("stale")),
                        "basis": "GloFAS modelled discharge on a ~5 km grid; the nearest grid river may differ from yours.",
                        "series": [{"date": t, "discharge": q, "mean": m, "max": mx}
                                   for t, q, m, mx in zip(daily.get("time", []), daily.get("river_discharge", []),
                                                          daily.get("river_discharge_mean", []), daily.get("river_discharge_max", []), strict=False)]}
    else:
        out["river"] = {"available": False, "error": r["error"], "source": r["source"]}
    return out


def forecast_warnings(days: list[dict], hours: list[dict]) -> list[dict]:
    out = []
    storm_hours = [h["time"] for h in hours[:48] if h.get("weather_code") in THUNDER_CODES]
    if storm_hours:
        out.append({"kind": "storm", "severity": "medium", "from": storm_hours[0],
                    "title": {"en": "Thunderstorm in the forecast", "hi": "पूर्वानुमान में आंधी-तूफ़ान"},
                    "detail": {"en": "Stay indoors during lightning; avoid trees and open fields.",
                               "hi": "बिजली कड़कने पर घर के अंदर रहें; पेड़ों और खुले मैदानों से दूर रहें।"},
                    "basis": "provider forecast"})
    for d in days[:3]:
        rain = d.get("rain_mm") or 0
        if rain >= HEAVY_RAIN_MM:
            level = ("extremely heavy", "अत्यधिक भारी") if rain >= EXTREME_RAIN_MM else ("very heavy", "बहुत भारी") if rain >= VERY_HEAVY_MM else ("heavy", "भारी")
            out.append({"kind": "heavy_rain", "severity": "high" if rain >= VERY_HEAVY_MM else "medium", "date": d["date"], "value": rain,
                        "title": {"en": f"{level[0].capitalize()} rain forecast on {d['date']}", "hi": f"{d['date']} को {level[1]} बारिश का पूर्वानुमान"},
                        "detail": {"en": "Waterlogging is likely in low-lying areas. Avoid underpasses and open drains.",
                                   "hi": "निचले इलाकों में जलभराव हो सकता है। अंडरपास और खुले नालों से बचें।"},
                        "basis": "provider forecast"})
        if (d.get("gust_max") or 0) >= GALE_KMH:
            out.append({"kind": "wind", "severity": "medium", "date": d["date"], "value": d["gust_max"],
                        "title": {"en": f"Strong wind gusts on {d['date']}", "hi": f"{d['date']} को तेज़ हवा के झोंके"},
                        "detail": {"en": "Secure loose objects; stay away from hoardings and weak trees.",
                                   "hi": "ढीली चीज़ें बाँधकर रखें; होर्डिंग और कमज़ोर पेड़ों से दूर रहें।"},
                        "basis": "provider forecast"})
        if (d.get("t_max") or 0) >= HOT_DAY_C:
            out.append({"kind": "heat", "severity": "medium", "date": d["date"], "value": d["t_max"],
                        "title": {"en": f"Very hot day on {d['date']}", "hi": f"{d['date']} को बहुत गर्म दिन"},
                        "detail": {"en": "Drink water often and avoid the sun between noon and 4 pm.",
                                   "hi": "बार-बार पानी पिएँ और दोपहर 12 से 4 बजे तक धूप से बचें।"},
                        "basis": "provider forecast"})
    return out
