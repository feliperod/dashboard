import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # find sibling modules when loaded as api.kindle

from io import BytesIO
from datetime import datetime, timedelta
from urllib.parse import parse_qs

try:
    from zoneinfo import ZoneInfo
    _TZ = ZoneInfo("Europe/Copenhagen")
except Exception:
    _TZ = None

import render_home
import weather

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def _lead(query):
    """Seconds to add to the clock (?lead=N, 0-55): lets a Kindle that fetches
    just before the minute turns show the new minute on time."""
    try:
        return max(0, min(55, int(query.get("lead", ["0"])[0])))
    except ValueError:
        return 0


def build_png(query):
    now = datetime.now(_TZ) if _TZ else datetime.utcnow()
    now += timedelta(seconds=_lead(query))
    try:
        force = query.get("refresh", ["0"])[0] == "1"   # ?refresh=1 skips the cache
        wx = weather.home_weather(force=force)   # real time, not the lead
    except Exception as e:
        print("weather error:", e)
        wx = {}
    d = {"time": now.strftime("%H:%M"),
         "date": "%s, %d %s" % (DAYS[now.weekday()], now.day, MONTHS[now.month - 1]),
         "weather": wx}
    img = render_home.render_image(d)
    rot = query.get("rot", ["cw"])[0]
    if rot == "cw":
        img = img.rotate(-90, expand=True)
    elif rot == "ccw":
        img = img.rotate(90, expand=True)
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def app(environ, start_response):
    try:
        query = parse_qs(environ.get("QUERY_STRING", ""))
        png = build_png(query)
        start_response("200 OK", [
            ("Content-Type", "image/png"),
            ("Content-Length", str(len(png))),
            ("Cache-Control", "no-cache, no-store, must-revalidate"),
        ])
        return [png]
    except Exception as e:
        import traceback
        body = ("render error: %s\n%s" % (e, traceback.format_exc())).encode()
        start_response("500 Internal Server Error", [
            ("Content-Type", "text/plain"),
            ("Content-Length", str(len(body))),
        ])
        return [body]
