"""Vercel serverless function: render the HomeDash image (clock + Copenhagen
weather) on each request and return it as a PNG.

Routes (via vercel.json):
  /kindle.png  -> rotated for the Kindle's native-portrait panel (1264x1680)
  /home.png    -> landscape preview (1680x1264)
Query: ?rot=cw|ccw|none to override rotation (default cw).
"""
from http.server import BaseHTTPRequestHandler
from datetime import datetime
from io import BytesIO
from urllib.parse import urlparse, parse_qs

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


def build_png(path, query):
    now = datetime.now(_TZ) if _TZ else datetime.utcnow()
    try:
        wx = weather.home_weather()
    except Exception as e:
        print("weather error:", e)
        wx = {}
    d = {"time": now.strftime("%H:%M"),
         "date": "%s, %d %s" % (DAYS[now.weekday()], now.day, MONTHS[now.month - 1]),
         "weather": wx}
    img = render_home.render_image(d)
    # rotation: /kindle.png defaults to cw (portrait panel); /home.png no rotation
    rot = (query.get("rot", ["cw"])[0])   # default rotated for the Kindle; ?rot=none for landscape preview
    if rot == "cw":
        img = img.rotate(-90, expand=True)
    elif rot == "ccw":
        img = img.rotate(90, expand=True)
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        try:
            png = build_png(parsed.path, parse_qs(parsed.query))
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.end_headers()
            self.wfile.write(png)
        except Exception as e:
            msg = ("render error: %s" % e).encode()
            self.send_response(500)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)
