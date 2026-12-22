"""Copenhagen weather for the e-ink image.

Main source: Open-Meteo, the mean of three models (DMI, ICON, ECMWF) in one
call; feels like is the wind chill of that mean. The free Open-Meteo API is
limited per IP and Vercel shares IPs: set OPEN_METEO_API_KEY to use the paid
API instead. If Open-Meteo fails, MET Norway's Locationforecast is used.

The forecast is kept on the warm serverless instance for up to 30 minutes
(MET: until just after its Expires time). Each request reads the current
values from it, interpolating between the hourly points. Pure stdlib."""
import gzip, json, math, os, ssl, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Copenhagen")
except Exception:          # no tz database: fall back to UTC
    TZ = timezone.utc

LAT = 55.6761              # MET Norway asks for at most 4 decimals
LON = 12.5683
URL = ("https://api.met.no/weatherapi/locationforecast/2.0/complete"
       "?lat=%.4f&lon=%.4f" % (LAT, LON))
# MET Norway's terms ask for a User-Agent that names the app and a contact
# (a website or an email). Set MET_USER_AGENT in the Vercel project to add one.
UA = os.environ.get("MET_USER_AGENT", "HomeDash/1.0 (wall Kindle dashboard)")

CACHE_TTL = 30 * 60        # fetch the forecast at most every 30 minutes

# Open-Meteo: free API, or the paid one when a key is set
OM_KEY = os.environ.get("OPEN_METEO_API_KEY", "").strip()
OM_HOST = "customer-api.open-meteo.com" if OM_KEY else "api.open-meteo.com"
OM_MODELS = ["dmi_seamless", "icon_seamless", "ecmwf_ifs025"]   # DMI first: tie-break
OM_VARS = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m",
           "wind_gusts_10m", "weather_code"]
OM_UA = "HomeDash/1.0"     # no contact needed; the MET one may hold an email

WCODE = {0: "Clear", 1: "Mainly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog",
         48: "Fog", 51: "Light drizzle", 53: "Drizzle", 55: "Drizzle", 56: "Drizzle",
         57: "Drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Rain",
         67: "Rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow",
         80: "Showers", 81: "Showers", 82: "Heavy showers", 85: "Snow showers",
         86: "Snow showers", 95: "Thunder", 96: "Thunder", 99: "Thunder"}

# MET symbol (without _day/_night) -> (WMO-style code used by the glyphs, label)
SYMBOLS = {
    "clearsky": (0, "Clear"), "fair": (1, "Mainly clear"),
    "partlycloudy": (2, "Partly cloudy"), "cloudy": (3, "Cloudy"), "fog": (45, "Fog"),
    "lightrain": (51, "Light rain"), "lightrainshowers": (51, "Light showers"),
    "rain": (61, "Rain"), "rainshowers": (80, "Showers"),
    "heavyrain": (65, "Heavy rain"), "heavyrainshowers": (82, "Heavy showers"),
    "lightsleet": (71, "Sleet"), "sleet": (71, "Sleet"), "heavysleet": (71, "Sleet"),
    "lightsleetshowers": (71, "Sleet"), "sleetshowers": (71, "Sleet"),
    "heavysleetshowers": (71, "Sleet"),
    "lightsnow": (71, "Light snow"), "snow": (73, "Snow"), "heavysnow": (75, "Heavy snow"),
    "lightsnowshowers": (71, "Snow showers"), "snowshowers": (73, "Snow showers"),
    "heavysnowshowers": (75, "Snow showers"),
}


def _symbol(sym):
    base = (sym or "").split("_")[0]
    if "thunder" in base:
        return 95, "Thunder"
    return SYMBOLS.get(base, (3, ""))


def wind_chill(t, wind_ms):
    """Feels-like temperature (Environment Canada / NWS wind chill), used when
    MET leaves out apparent_air_temperature."""
    v = wind_ms * 3.6
    if t > 10 or v <= 4.8:
        return t
    p = v ** 0.16
    return 13.12 + 0.6215 * t - 11.37 * p + 0.3965 * t * p


def sun_times(day, lat=LAT, lon=LON):
    """Local sunrise and sunset for a date (NOAA approximation, about 1 min)."""
    n = day.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(lat)
    x = (math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(decl))
         - math.tan(la) * math.tan(decl))
    if abs(x) > 1:         # polar day or night
        return None, None
    ha = math.degrees(math.acos(x))
    midnight = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    rise = midnight + timedelta(minutes=720 - 4 * (lon + ha) - eqt)
    sset = midnight + timedelta(minutes=720 - 4 * (lon - ha) - eqt)
    return rise.astimezone(TZ), sset.astimezone(TZ)


def _getj(url, timeout=15):
    """JSON body and the response's Expires time (epoch seconds, or None)."""
    # MET's cache keeps a separate copy per Accept / Accept-Encoding header and
    # each copy expires on its own. Send what browsers and curl send, the most
    # requested copy: with no Accept header urllib hit a copy that kept an
    # hour-old run for half an hour. gzip is what MET asks clients to accept.
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        body = json.loads(raw)
        try:
            expires = parsedate_to_datetime(r.headers["Expires"]).timestamp()
        except Exception:
            expires = None
    return body, expires


def fetch_open_meteo():
    """Hourly points, each the mean of the OM_MODELS, from the current hour."""
    q = {"latitude": "%.4f" % LAT, "longitude": "%.4f" % LON,
         "hourly": ",".join(OM_VARS), "models": ",".join(OM_MODELS),
         "wind_speed_unit": "ms", "timezone": "Europe/Copenhagen",
         "daily": "sunrise,sunset", "past_hours": 1, "forecast_hours": 26}
    if OM_KEY:
        q["apikey"] = OM_KEY
    url = "https://%s/v1/forecast?%s" % (OM_HOST, urllib.parse.urlencode(q))
    req = urllib.request.Request(url, headers={"User-Agent": OM_UA, "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=15, context=ssl.create_default_context()) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
    except urllib.error.HTTPError as e:     # e.g. 429 when the daily limit is hit
        try:
            reason = json.loads(e.read()).get("reason", "")
        except Exception:
            reason = ""
        raise RuntimeError("Open-Meteo HTTP %s %s" % (e.code, reason))
    body = json.loads(raw)
    h = body["hourly"]

    def vals(var, i):
        return [h[var + "_" + m][i] for m in OM_MODELS
                if h.get(var + "_" + m) and h[var + "_" + m][i] is not None]

    def mean(var, i):
        v = vals(var, i)
        return sum(v) / len(v) if v else None

    pts = []
    for i, ts in enumerate(h["time"]):
        temp = mean("temperature_2m", i)
        if temp is None:
            continue
        wind = mean("wind_speed_10m", i) or 0.0
        codes = vals("weather_code", i)
        # most common code across the models; on a tie the first model's
        code = max(codes, key=lambda c: (Counter(codes)[c], -codes.index(c))) if codes else 3
        pts.append({"t": datetime.fromisoformat(ts).replace(tzinfo=TZ), "temp": temp,
                    "feels": wind_chill(temp, wind), "rh": mean("relative_humidity_2m", i),
                    "wind": wind, "gust": mean("wind_gusts_10m", i),
                    "code": code, "label": WCODE.get(code, "")})
    if not pts:
        raise RuntimeError("Open-Meteo returned no data")
    # sunrise / sunset for the coming days, from the first model that has them
    sun = {}
    dl = body.get("daily", {})
    for m in OM_MODELS:
        rises, sets = dl.get("sunrise_" + m), dl.get("sunset_" + m)
        if rises and sets:
            for day, r_, s_ in zip(dl["time"], rises, sets):
                if r_ and s_:
                    sun[day] = (datetime.fromisoformat(r_).replace(tzinfo=TZ),
                                datetime.fromisoformat(s_).replace(tzinfo=TZ))
            break
    return {"points": pts, "updated": datetime.now(TZ), "expires": None,
            "source": "om", "sun": sun}


def fetch_met():
    """Hourly points from MET Norway: list of dicts with local time 't'."""
    d, expires = _getj(URL)
    pts = []
    for e in d["properties"]["timeseries"]:
        nxt = e["data"].get("next_1_hours")
        if not nxt:        # past ~2.5 days MET gives 6-hourly steps only
            break
        det = e["data"]["instant"]["details"]
        t = datetime.fromisoformat(e["time"].replace("Z", "+00:00")).astimezone(TZ)
        temp = det["air_temperature"]
        wind = det.get("wind_speed", 0.0)
        feels = det.get("apparent_air_temperature")
        if feels is None:
            feels = wind_chill(temp, wind)
        code, label = _symbol(nxt["summary"]["symbol_code"])
        pts.append({"t": t, "temp": temp, "feels": feels, "rh": det.get("relative_humidity"),
                    "wind": wind, "gust": det.get("wind_speed_of_gust"),
                    "code": code, "label": label})
    updated = d["properties"]["meta"].get("updated_at")
    if updated:
        updated = datetime.fromisoformat(updated.replace("Z", "+00:00")).astimezone(TZ)
    return {"points": pts, "updated": updated, "expires": expires, "source": "met"}


def fetch_forecast():
    """Open-Meteo, or MET Norway if Open-Meteo fails."""
    try:
        return fetch_open_meteo()
    except Exception as e:
        print("weather: Open-Meteo failed (%s), using MET Norway" % e)
        return dict(fetch_met(), fallback=True)


MIN_AGE = 60               # never refetch data younger than this
EXPIRES_MARGIN = 15        # seconds after MET's Expires before refetching
STALE_AFTER = 60 * 60      # MET publishes about hourly: older data is stale
STALE_RETRY = 2 * 60       # how often to retry while the data is stale
FALLBACK_RETRY = 10 * 60   # how soon to try Open-Meteo again after it failed

_cache = {"at": 0.0, "data": None}


def _fresh_until(at, data):
    """MET's Expires header says when its next forecast is due: refetch just
    after it, but never later than CACHE_TTL nor sooner than MIN_AGE."""
    until = at + CACHE_TTL
    if data.get("source") != "met":
        return max(until, at + MIN_AGE)
    if data.get("expires"):
        until = min(until, data["expires"] + EXPIRES_MARGIN)
    # A MET server can still hand out the previous run, with a fresh Expires,
    # just after a new one is published: if the run is over STALE_AFTER old,
    # try again soon instead of keeping it for up to CACHE_TTL.
    upd = data.get("updated")
    if upd is not None and at - upd.timestamp() > STALE_AFTER:
        until = min(until, at + STALE_RETRY)
    if data.get("fallback"):   # Open-Meteo just failed: give it 10 minutes
        until = max(until, at + FALLBACK_RETRY)
    return max(until, at + MIN_AGE)


def cached_forecast(force=False):
    """force=True (from ?refresh=1) refetches unless the data is under a minute
    old, so the public URL cannot be used to flood MET Norway."""
    now = time.time()
    data = _cache["data"]
    if data is not None:
        until = _cache["at"] + MIN_AGE if force else _fresh_until(_cache["at"], data)
        if now < until:
            return data
    try:
        data = fetch_forecast()
    except Exception:
        if _cache["data"] is not None:   # keep showing the last good forecast
            return _cache["data"]
        raise
    old = _cache["data"]
    if (old is not None and old.get("source") == data.get("source") == "met"
            and old.get("updated") and data.get("updated")
            and data["updated"] < old["updated"]):
        # a lagging MET server answered with an older run: keep the newer one
        # and check again in a minute
        data = dict(old, expires=now)
    _cache["at"] = now; _cache["data"] = data
    upd = data["updated"].strftime("%H:%M") if data.get("updated") else "?"
    print("weather fetch: %s %s, next check in %ds"     # shows in the Vercel logs
          % ("MET run" if data.get("source") == "met" else "Open-Meteo at", upd,
             _fresh_until(now, data) - now))
    return data


def home_weather(now=None, force=False):
    """Data for the panel, computed for 'now' from the cached forecast."""
    fc = cached_forecast(force)
    now = now or datetime.now(TZ)
    pts = [p for p in fc["points"] if p["t"] > now - timedelta(hours=1)]
    if not pts:
        raise ValueError("forecast has no points from the current hour on")
    p0 = pts[0]
    p1 = pts[1] if len(pts) > 1 else p0
    f = min(max((now - p0["t"]).total_seconds() / 3600, 0.0), 1.0)

    def lerp(k):
        a, b = p0[k], p1[k]
        if a is None or b is None:
            return a if b is None else b
        return a + (b - a) * f

    win = pts[:24]
    hours = [p["t"].hour for p in win]
    cond = [p["code"] for p in win]

    # sun times from Open-Meteo; computed locally only when it gave none
    # (MET Norway fallback, or a day past the ones in the response)
    rise, sset = fc.get("sun", {}).get(now.date().isoformat()) or sun_times(now.date())
    summary = ""
    wet = [i for i in range(1, len(win)) if cond[i] >= 51]
    if wet:
        h0, c0 = hours[wet[0]], cond[wet[0]]
        kind = ("snow" if 71 <= c0 <= 86 else
                "light rain" if 51 <= c0 <= 57 else "rain")
        when = ("tonight" if h0 < 6 or h0 >= 22 else "this morning" if h0 < 12
                else "this afternoon" if h0 < 17 else "this evening")
        if wet[0] > 1 and win[wet[0]]["t"].date() != now.date() and h0 >= 6:
            when = "tomorrow"
        summary = f"{kind} {when}"
    elif cond[0] >= 51:
        summary = "clearing later"

    wind = lerp("wind"); gust = lerp("gust")
    windline = "Wind %d m/s" % round(wind)
    if gust is not None and round(gust) > round(wind):
        windline += " \u00b7 gusts %d" % round(gust)

    hm = lambda t: t.strftime("%H:%M") if t else "--:--"
    stamp = hm(fc["updated"]) if fc["updated"] else ""
    if fc.get("source") == "met":
        stamp += " (MET)"      # Open-Meteo failed: the panel shows the fallback
    return {"updated": stamp,
            "temp": round(lerp("temp")), "feels": round(lerp("feels")),
            "cond": p0["label"], "summary": summary, "wind": windline,
            "humidity": round(lerp("rh")) if lerp("rh") is not None else "--",
            "sunrise": hm(rise), "sunset": hm(sset),
            "curve": {"now": f, "hours": hours,
                      "sunriseH": rise.hour if rise else 8, "sunsetH": sset.hour if sset else 16,
                      "actual": [round(p["temp"], 1) for p in win],
                      "feels": [round(p["feels"], 1) for p in win],
                      "cond": cond}}
