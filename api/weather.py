"""Copenhagen weather for the e-ink image: current + 24h curve + humidity,
sun times, yesterday comparison and a short summary. One Open-Meteo call,
no API key. Pure stdlib."""
import json, ssl, time, urllib.parse, urllib.request
from datetime import date, timedelta

LAT = 55.6761
LON = 12.5683
TZ = "Europe/Copenhagen"
UA = "HomeDash/1.0"

WCODE = {0: "Clear", 1: "Mainly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
         51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 61: "Rain", 63: "Rain", 65: "Heavy rain",
         71: "Snow", 73: "Snow", 75: "Snow", 80: "Showers", 81: "Showers", 82: "Showers", 95: "Storm"}


def _getj(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
        return json.loads(r.read())


def home_weather(lat=LAT, lon=LON, tz=TZ):
    w = _getj(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
              f"&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code"
              f"&hourly=temperature_2m,apparent_temperature,weather_code"
              f"&daily=sunrise,sunset"
              f"&past_days=1&forecast_days=2&timezone={urllib.parse.quote(tz)}")
    cur = w["current"]; hr = w["hourly"]; dl = w["daily"]
    now_iso = cur["time"]
    today = now_iso[:10]
    now_h = int(now_iso[11:13])
    idx = [i for i, t in enumerate(hr["time"]) if t[:10] == today]
    idx.sort(key=lambda i: int(hr["time"][i][11:13]))
    actual = [round(hr["temperature_2m"][i]) for i in idx]
    feels = [round(hr["apparent_temperature"][i]) for i in idx]
    cond = [hr["weather_code"][i] for i in idx]
    while len(actual) < 24:
        actual.insert(0, actual[0]); feels.insert(0, feels[0]); cond.insert(0, cond[0])
    actual = actual[:24]; feels = feels[:24]; cond = cond[:24]

    def hhmm(iso):
        return iso[11:16] if iso else ""
    sr_iso = next((dl["sunrise"][i] for i in range(len(dl["time"])) if dl["time"][i] == today), "")
    ss_iso = next((dl["sunset"][i] for i in range(len(dl["time"])) if dl["time"][i] == today), "")
    sunrise, sunset = hhmm(sr_iso), hhmm(ss_iso)
    srH = int(sr_iso[11:13]) if sr_iso else 8
    ssH = int(ss_iso[11:13]) if ss_iso else 16

    compare = ""
    try:
        yest = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
        yi = next(i for i, t in enumerate(hr["time"]) if t[:10] == yest and int(t[11:13]) == now_h)
        diff = cur["apparent_temperature"] - hr["apparent_temperature"][yi]
        if diff >= 1.0:
            compare = "Milder"
        elif diff <= -1.0:
            compare = "Colder"
    except Exception:
        pass

    summary = ""
    rain = [(h, cond[h]) for h in range(now_h + 1, 24) if cond[h] >= 51]
    if rain:
        h0, cc0 = rain[0]
        kind = "snow" if 71 <= cc0 <= 86 else ("drizzle" if 51 <= cc0 <= 57 else "rain")
        bucket = "this morning" if h0 < 12 else ("this afternoon" if h0 < 17 else "this evening")
        summary = f"{kind} {bucket}"
    elif cond[now_h] >= 51:
        summary = "clearing later"

    return {"updated": hhmm(now_iso), "temp": round(cur["temperature_2m"]), "feels": round(cur["apparent_temperature"]),
            "cond": WCODE.get(cur["weather_code"], ""), "summary": summary, "compare": compare,
            "humidity": round(cur["relative_humidity_2m"]), "sunrise": sunrise, "sunset": sunset,
            "curve": {"now": now_h, "sunriseH": srH, "sunsetH": ssH,
                      "actual": actual, "feels": feels, "cond": cond}}


# Cache between requests on a warm serverless instance. The panel asks every
# minute, but the weather only needs refreshing every half hour. A cold start
# fetches again. On a failed fetch the last good data is shown.
CACHE_TTL = 30 * 60
_cache = {"at": 0.0, "data": None}


def cached_home_weather():
    now = time.time()
    if _cache["data"] is not None and now - _cache["at"] < CACHE_TTL:
        return _cache["data"]
    try:
        data = home_weather()
    except Exception:
        if _cache["data"] is not None:
            return _cache["data"]
        raise
    _cache["at"] = now; _cache["data"] = data
    return data
