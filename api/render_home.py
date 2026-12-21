#!/usr/bin/env python3
# Renders the home dashboard directly to a grayscale PNG sized for the
# Kindle Oasis 10th gen (1680x1264), for display via fbink/eips on e-ink.
# Pure Pillow, no browser. Supersampled 2x then downscaled for crisp edges.
import os, math
from PIL import Image, ImageDraw, ImageFont

# Device panel: Oasis 10 is 1264x1680 portrait; wall-mounted sideways => landscape 1680x1264
W, H = 1680, 1264
SS = 1  # supersample factor (1 = no supersampling, keeps render light)

# Fonts: Liberation Sans is metric-compatible with Arial/Helvetica.
FONT_DIRS = [
    os.path.join(os.environ.get("HOMEDASH_BASE", ""), "fonts"),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts"),
    "/usr/share/fonts/truetype/liberation",
]
def _font_path(name):
    for d in FONT_DIRS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    return None
def font(bold, px):
    p = _font_path("LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf")
    return ImageFont.truetype(p, int(px * SS))

# grayscale tones
BLACK = 0
INK = 30
GRAY = 90
MID = 130
LT = 160
FAINT = 210
HAIR = 228
WHITE = 255

def _run(data):
    img = Image.new("L", (W * SS, H * SS), WHITE)
    d = ImageDraw.Draw(img)
    w = data.get("weather", {})
    S = SS

    def text(x, y, s, f, fill=BLACK, anchor="la"):
        d.text((x * S, y * S), s, font=f, fill=fill, anchor=anchor)
    def tw(s, f):
        b = d.textbbox((0, 0), s, font=f); return (b[2] - b[0]) / S
    def line(x1, y1, x2, y2, fill, wd=1):
        d.line([(x1 * S, y1 * S), (x2 * S, y2 * S)], fill=fill, width=int(wd * S))

    PADX = 52
    RX = W - PADX
    # The Kindle hangs high on the wall, so the curve sits on top and the
    # clock / weather block at the bottom, closer to eye level.
    CY = -435   # vertical offset of the curve section
    IY = 800    # vertical offset of the clock / weather section
    # ---------- TOP: legend + hourly icons + temperature curve ----------
    fr = font(False, 32); fb = font(True, 32)
    lx = PADX
    text(lx, CY + 492, "Next 24 h \u00b7 ", fr, GRAY, anchor="ls")
    lx += tw("Next 24 h \u00b7 ", fr)
    text(lx, CY + 492, "temperature", fb, BLACK, anchor="ls")
    lx += tw("temperature", fb)
    text(lx, CY + 492, " solid, feels like dotted", fr, GRAY, anchor="ls")
    c = w.get("curve")
    if c:
        _curve(d, c, S, text, tw, line, CY)

    # ---------- divider between curve and info ----------
    line(PADX, IY + 10, W - PADX, IY + 10, FAINT, 2)

    # Text positions below are baselines (anchor "ls"/"rs") so sizes can change
    # without lines colliding.
    # ---------- BOTTOM LEFT: clock, date, humidity / sun ----------
    text(PADX, IY + 240, data.get("time", "--:--"), font(True, 270), BLACK, anchor="ls")
    text(PADX, IY + 320, data.get("date", ""), font(False, 56), INK, anchor="ls")
    meta = "Humidity %s%%   \u2191 %s   \u2193 %s" % (
        w.get("humidity", "--"), w.get("sunrise", "--:--"), w.get("sunset", "--:--"))
    text(PADX, IY + 392, meta, font(False, 44), GRAY, anchor="ls")

    # ---------- BOTTOM RIGHT: weather ----------
    place = "Copenhagen"
    if w.get("updated"):
        place += " \u00b7 updated " + w["updated"]   # time of the Open-Meteo data
    text(RX, IY + 60, place, font(False, 40), GRAY, anchor="rs")
    text(RX, IY + 240, str(w.get("temp", "--")) + "\u00b0", font(True, 200), BLACK, anchor="rs")
    text(RX, IY + 310, "Feels " + str(w.get("feels", "--")) + "\u00b0", font(True, 60), BLACK, anchor="rs")
    # "Milder than yesterday" with first word bold
    cmp = w.get("compare", "")
    if cmp:
        fb = font(True, 44); fr = font(False, 44)
        rest = " than yesterday"
        wrest = tw(rest, fr)
        text(RX - wrest, IY + 368, cmp, fb, BLACK, anchor="rs")
        text(RX, IY + 368, rest, fr, INK, anchor="rs")
    elif w.get("wind"):
        text(RX, IY + 368, w["wind"], font(False, 44), INK, anchor="rs")
    cond = w.get("cond", "")
    summ = w.get("summary", "")
    condline = cond + (" \u00b7 " + summ if summ else "")
    text(RX, IY + 420, condline, font(False, 40), GRAY, anchor="rs")

    img = img.resize((W, H), Image.LANCZOS)
    return img


def _curve(d, c, S, text, tw, line, dy=0):
    pl, pr = 52, 92
    row_y = 568 + dy     # hourly icon row center
    plot_top = 660 + dy
    plot_bot = 1170 + dy
    G = 1.5              # glyph scale
    actual = c["actual"]; feels = c["feels"]; cond = c.get("cond", [3] * 24)
    N = len(actual)
    allv = actual + feels
    dmn, dmx = min(allv), max(allv)
    lo = math.floor((dmn - 2) / 3) * 3
    hi = math.ceil((dmx + 2) / 3) * 3
    if hi - lo < 9:
        hi = lo + 9
    def X(i):
        return pl + i * (W - pl - pr) / (N - 1)
    def Y(v):
        return plot_top + (1 - (v - lo) / (hi - lo)) * (plot_bot - plot_top)

    # separators around the hourly row
    line(0, row_y - 50, W, row_y - 50, FAINT, 2)
    line(0, row_y + 50, W, row_y + 50, FAINT, 2)

    # gridlines + right axis labels
    fa = font(False, 34)
    t = lo
    while t <= hi:
        y = Y(t)
        line(pl, y, W - pr, y, FAINT, 1)
        text(W - pr + 12, y, str(t) + "\u00b0", fa, GRAY, anchor="lm")
        t += 3

    # 'now' is an index into the series and may fall between two hours
    now = c.get("now", 12)
    i0 = min(int(now), N - 1); i1 = min(i0 + 1, N - 1)
    nx = X(now)
    hours = c.get("hours", list(range(N)))
    # now vertical guide (left out when 'now' sits on the left edge)
    for yy in (range(int((row_y + 54) * S), int(plot_bot * S), int(12 * S)) if now >= 1 else ()):
        d.line([(nx * S, yy), (nx * S, yy + int(6 * S))], fill=MID, width=int(2 * S))

    # hourly glyphs every 2h
    sr = c.get("sunriseH", 8); ss = c.get("sunsetH", 16)
    for i in range(0, N, 2):
        cx = max(X(i), 36 * G)
        if i >= N - 2:
            cx = min(cx, W - pr - 28 * G)
        night = (hours[i] < sr or hours[i] >= ss)
        # scale the glyph by G: positions are divided by G, the pixel factor multiplied
        _glyph(d, cx / G, row_y / G, cond[i] if i < len(cond) else 3, night, S * G)

    # temperature paths
    past = [j for j in range(N) if j <= now]
    fut = [j for j in range(N) if j >= i0]
    _poly(d, feels, past, X, Y, S, fill=GRAY, wd=6, dotted=True)
    _poly(d, feels, fut, X, Y, S, fill=BLACK, wd=6, dotted=True)
    _poly(d, actual, past, X, Y, S, fill=70, wd=8, dotted=False)
    _poly(d, actual, fut, X, Y, S, fill=BLACK, wd=8, dotted=False)

    # H / L markers
    hiI = actual.index(max(actual)); loI = actual.index(min(actual))
    marks = ((hiI, "H"),) if hiI == loI else ((hiI, "H"), (loI, "L"))
    for i, lab in marks:
        x = X(i); y = Y(actual[i])
        d.ellipse([((x - 9) * S, (y - 9) * S), ((x + 9) * S, (y + 9) * S)], fill=BLACK)
        text(x, y - 22, lab, font(True, 42), BLACK, anchor="mb")
    # now dot (white ring)
    x = nx; y = Y(actual[i0] + (actual[i1] - actual[i0]) * (now - i0))
    d.ellipse([((x - 15) * S, (y - 15) * S), ((x + 15) * S, (y + 15) * S)], fill=WHITE)
    d.ellipse([((x - 13) * S, (y - 13) * S), ((x + 13) * S, (y + 13) * S)], fill=BLACK)
    d.ellipse([((x - 6) * S, (y - 6) * S), ((x + 6) * S, (y + 6) * S)], fill=WHITE)

    # bottom hour labels
    for i in range(0, N, 3):
        text(X(i), plot_bot + 14, "%02d" % hours[i], font(False, 34), GRAY, anchor="ma")


def _poly(d, series, idx, X, Y, S, fill, wd, dotted):
    pts = [(X(i), Y(series[i])) for i in idx]
    if len(pts) < 2:
        return
    if not dotted:
        d.line([(x * S, y * S) for x, y in pts], fill=fill, width=int(wd * S), joint="curve")
        return
    # dotted: sample along the polyline
    step = 11.0
    gap = 13.0
    acc = 0.0
    draw_on = True
    for k in range(len(pts) - 1):
        x0, y0 = pts[k]; x1, y1 = pts[k + 1]
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg == 0:
            continue
        dist = 0.0
        while dist < seg:
            # draw a dot
            t = dist / seg
            px = x0 + (x1 - x0) * t; py = y0 + (y1 - y0) * t
            r = wd * 0.5
            d.ellipse([((px - r) * S, (py - r) * S), ((px + r) * S, (py + r) * S)], fill=fill)
            dist += gap


# ---------------- weather glyphs (grayscale, e-ink friendly) ----------------
def _glyph(d, x, y, code, night, S):
    if code <= 1:
        (_moon if night else _sun)(d, x, y, S)
    elif code == 2:
        (_moon(d, x + 8, y - 6, S, r=11) if night else _sun(d, x + 8, y - 8, S, r=9))
        _cloud(d, x - 4, y + 4, S, s=0.85, fill=MID)
    elif code in (3, 45, 48):
        _cloud(d, x, y, S, 1, GRAY)
        if code >= 45:
            _fog(d, x, y, S)
    elif 51 <= code <= 57:
        _cloud(d, x, y, S, 1, GRAY); _precip(d, x, y, S, 3, dots=True)
    elif (61 <= code <= 67) or (80 <= code <= 82) or code >= 95:
        _cloud(d, x, y, S, 1, GRAY); _precip(d, x, y, S, 3, dots=False)
    elif 71 <= code <= 86:
        _cloud(d, x, y, S, 1, GRAY); _snow(d, x, y, S, 3)
    else:
        _cloud(d, x, y, S, 1, GRAY)

def _sun(d, x, y, S, r=13):
    bb = [((x - r) * S, (y - r) * S), ((x + r) * S, (y + r) * S)]
    d.ellipse(bb, outline=INK, width=int(3 * S))
    for a in range(8):
        an = a * math.pi / 4
        x1 = x + math.cos(an) * (r + 4); y1 = y + math.sin(an) * (r + 4)
        x2 = x + math.cos(an) * (r + 11); y2 = y + math.sin(an) * (r + 11)
        d.line([(x1 * S, y1 * S), (x2 * S, y2 * S)], fill=INK, width=int(3 * S))

def _moon(d, x, y, S, r=15):
    d.ellipse([((x - r) * S, (y - r) * S), ((x + r) * S, (y + r) * S)], fill=GRAY)
    rr = r * 0.92; cx = x + r * 0.5; cy = y - r * 0.25
    d.ellipse([((cx - rr) * S, (cy - rr) * S), ((cx + rr) * S, (cy + rr) * S)], fill=WHITE)

def _cloud(d, x, y, S, s=1, fill=GRAY):
    def e(cx, cy, r):
        d.ellipse([((cx - r) * S, (cy - r) * S), ((cx + r) * S, (cy + r) * S)], fill=fill)
    e(x - 10 * s, y + 2 * s, 10 * s)
    e(x + 3 * s, y - 4 * s, 13 * s)
    e(x + 15 * s, y + 2 * s, 10 * s)
    d.rectangle([((x - 20 * s) * S, (y + 2 * s) * S), ((x + 20 * s) * S, (y + 12 * s) * S)], fill=fill)

def _precip(d, x, y, S, n, dots):
    for k in range(n):
        rx = x - 10 + k * 10
        if dots:
            d.ellipse([((rx - 2) * S, (y + 18) * S), ((rx + 2) * S, (y + 22) * S)], fill=INK)
        else:
            d.line([(rx * S, (y + 16) * S), ((rx - 4) * S, (y + 26) * S)], fill=INK, width=int(3 * S))

def _snow(d, x, y, S, n):
    f = font(False, 16)
    for k in range(n):
        d.text(((x - 8 + k * 9) * S, (y + 14) * S), "*", font=f, fill=GRAY, anchor="ma")

def _fog(d, x, y, S):
    for k in range(3):
        yy = y + 14 + k * 7
        d.line([((x - 16) * S, yy * S), ((x + 16) * S, yy * S)], fill=GRAY, width=int(3 * S))


def render_image(data):
    """Return the rendered PIL Image (landscape 1680x1264)."""
    return _run(data)


def render(data, out_path):
    img = _run(data)
    img.save(out_path, "PNG")
    return out_path


if __name__ == "__main__":
    import json, sys
    cond = [0,0,0,0,0,0,2,2,2,3,3,3,3,3,3,3,61,61,61,61,61,0,0,0]
    sample = {
        "time": "18:02", "date": "Sunday, 20 December",
        "weather": {"temp": 5, "feels": 2, "cond": "Cloudy",
            "summary": "rain this evening", "wind": "Wind 4 m/s \u00b7 gusts 9",
            "humidity": 86, "sunrise": "08:38", "sunset": "15:39", "updated": "17:30",
            "curve": {"now": 0.1, "hours": [(18 + i) % 24 for i in range(24)],
                "sunriseH": 8, "sunsetH": 16,
                "actual": [3,3,3,3,3,3,4,4,4,5,5,6,6,6,6,6,5,5,5,4,4,4,4,4],
                "feels":  [1,1,0,0,0,1,1,1,2,2,3,4,4,4,4,4,3,2,2,2,1,1,1,1],
                "cond": cond}}}
    out = sys.argv[1] if len(sys.argv) > 1 else "/home/claude/home_png.png"
    render(sample, out)
    print("wrote", out)
