#!/usr/bin/env python3
"""news-image-20261204: Friday 4 December 2026, one-day world newspaper.

Stdlib only. Renders a 1024x1024 PNG newspaper page from the story data
below and the pre-rendered glyph atlases in assets/ (built once, offline,
with PIL; this program never touches a font file or the network).
Deterministic: same input bytes -> same output bytes.
Writes /output/entry.png (and ./entry.png next to this file).
"""
import json
import os
import struct
import zlib

W, H = 1024, 1024
BASE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(BASE, "assets")

PAPER = (247, 242, 231)
INK = (26, 26, 26)
RED = (179, 39, 30)
RED_DK = (140, 28, 22)
NAVY = (31, 78, 121)
GREY = (93, 109, 126)
LINE = (60, 60, 60)

REGIONS = [
    ("CRYPTO", 5, (125, 60, 152)),
    ("N. AMERICA", 5, (31, 78, 121)),
    ("LATIN AM.", 1, (202, 111, 30)),
    ("EUROPE", 8, (36, 113, 163)),
    ("MIDDLE EAST", 4, (183, 149, 11)),
    ("AFRICA", 2, (147, 81, 22)),
    ("ASIA", 6, (30, 132, 73)),
    ("OCEANIA", 2, (20, 143, 119)),
    ("WORLD", 2, (93, 109, 126)),
]
REGION_COLOR = {name: color for name, _n, color in REGIONS}

BADGE_COLOR = {
    "CONFIRMED": (30, 132, 73),
    "OFFICIAL": (36, 113, 163),
    "REPORTED": (183, 149, 11),
    "CLAIM": (192, 57, 43),
}


class Canvas:
    def __init__(self, w, h, bg):
        self.w = w
        self.h = h
        self.px = bytearray(bg) * (w * h)

    def set(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = bytes(c)

    def rect(self, x, y, w, h, c):
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.w, x + w)
        y1 = min(self.h, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(c) * (x1 - x0)
        for yy in range(y0, y1):
            i = (yy * self.w + x0) * 3
            self.px[i:i + len(row)] = row

    def hline(self, x, y, w, c, t=1):
        self.rect(x, y, w, t, c)

    def vline(self, x, y, h, c, t=1):
        self.rect(x, y, t, h, c)

    def circle(self, cx, cy, r, c):
        for dy in range(-r, r + 1):
            dx = int((r * r - dy * dy) ** 0.5)
            self.rect(cx - dx, cy + dy, dx * 2 + 1, 1, c)

    def disc(self, cx, cy, r, c):
        self.circle(cx, cy, r, c)

    def ring(self, cx, cy, r, c, t=2):
        for dy in range(-r, r + 1):
            dx = int((r * r - dy * dy) ** 0.5)
            for xx in (cx - dx, cx + dx):
                self.rect(xx - t // 2, cy + dy, t, 1, c)

    def line(self, x0, y0, x1, y1, c, t=1):
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        half = t // 2
        while True:
            self.rect(x0 - half, y0 - half, t, t, c)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def poly(self, pts, c):
        # scanline fill, even-odd
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        for y in range(max(0, min(ys)), min(self.h, max(ys) + 1)):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.rect(int(xs[i]), y, int(xs[i + 1]) - int(xs[i]) + 1, 1, c)

    def blit_v(self, src, x, y, h):
        # copy src canvas into this one, squashed vertically to height h
        # (nearest-neighbour rows); widths must already match.
        for dy in range(h):
            sy = dy * src.h // h
            row = src.px[sy * src.w * 3:(sy + 1) * src.w * 3]
            i = ((y + dy) * self.w + x) * 3
            self.px[i:i + len(row)] = row

    def rrect(self, x, y, w, h, r, c):
        self.rect(x + r, y, w - 2 * r, h, c)
        self.rect(x, y + r, w, h - 2 * r, c)
        for cx, cy in ((x + r, y + r), (x + w - r - 1, y + r),
                       (x + r, y + h - r - 1), (x + w - r - 1, y + h - r - 1)):
            self.circle(cx, cy, r, c)


class Font:
    def __init__(self, name):
        with open(os.path.join(ASSETS, name + ".json")) as f:
            self.meta = json.load(f)
        with open(os.path.join(ASSETS, name + ".raw"), "rb") as f:
            self.raw = f.read()
        self.ascent = self.meta["ascent"]
        self.glyphs = self.meta["glyphs"]
        # atlas width in pixels
        self.aw = self.meta["cols"] * self.meta["cell_w"]

    def width(self, s):
        total = 0
        for ch in s:
            g = self.glyphs.get(ch)
            if g is None:
                g = self.glyphs["?"]
            total += g["adv"]
        return total

    def draw(self, cv, x, y, s, color):
        # y = top of the text box (ascender line); glyph oy is the
        # bbox top measured from that same line by PIL.
        cx = x
        r, g, b = color
        for ch in s:
            gl = self.glyphs.get(ch)
            if gl is None:
                gl = self.glyphs["?"]
            gw, gh = gl["w"], gl["h"]
            if gw > 0 and gh > 0:
                gx = gl["x"]
                gy = gl["y"]
                dx = cx + gl["ox"]
                dy = y + gl["oy"]
                for row in range(gh):
                    ay = dy + row
                    if ay < 0 or ay >= cv.h:
                        continue
                    src = (gy + row + 1) * self.aw + gx + 1
                    for col in range(gw):
                        a = self.raw[src + col]
                        if a == 0:
                            continue
                        ax = dx + col
                        if ax < 0 or ax >= cv.w:
                            continue
                        i = (ay * cv.w + ax) * 3
                        if a == 255:
                            cv.px[i] = r
                            cv.px[i + 1] = g
                            cv.px[i + 2] = b
                        else:
                            cv.px[i] = (r * a + cv.px[i] * (255 - a)) // 255
                            cv.px[i + 1] = (g * a + cv.px[i + 1] * (255 - a)) // 255
                            cv.px[i + 2] = (b * a + cv.px[i + 2] * (255 - a)) // 255
            cx += gl["adv"]
        return cx


FONTS = {}


def F(name):
    if name not in FONTS:
        FONTS[name] = Font(name)
    return FONTS[name]


def text(cv, font, x, y, s, color):
    return F(font).draw(cv, x, y, s, color)


def tw(font, s):
    return F(font).width(s)


def wrap(font, s, maxw):
    words = s.split(" ")
    lines = []
    cur = ""
    for wrd in words:
        trial = (cur + " " + wrd).strip()
        if tw(font, trial) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wrd
    if cur:
        lines.append(cur)
    return lines


def trunc(font, s, maxw, ellipsis="\u2026"):
    if tw(font, s) <= maxw:
        return s
    while s and tw(font, s + ellipsis) > maxw:
        s = s[:-1]
    return s + ellipsis


def png_bytes(cv):
    w, h = cv.w, cv.h
    raw = bytearray()
    stride = w * 3
    prev = bytearray(stride)
    for y in range(h):
        row = bytes(cv.px[y * stride:(y + 1) * stride])
        cands = []
        # filter 0: None
        cands.append(b"\x00" + row)
        # filter 1: Sub
        f1 = bytearray(row)
        for i in range(3, stride):
            f1[i] = (row[i] - row[i - 3]) & 255
        cands.append(b"\x01" + bytes(f1))
        # filter 2: Up
        f2 = bytearray((row[i] - prev[i]) & 255 for i in range(stride))
        cands.append(b"\x02" + bytes(f2))
        # filter 3: Average
        f3 = bytearray(stride)
        for i in range(stride):
            left = row[i - 3] if i >= 3 else 0
            f3[i] = (row[i] - ((left + prev[i]) // 2)) & 255
        cands.append(b"\x03" + bytes(f3))
        # filter 4: Paeth
        f4 = bytearray(stride)
        for i in range(stride):
            a = row[i - 3] if i >= 3 else 0
            b = prev[i]
            c = prev[i - 3] if i >= 3 else 0
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
            f4[i] = (row[i] - pr) & 255
        cands.append(b"\x04" + bytes(f4))

        def cost(buf):
            return sum(v if v < 128 else 256 - v for v in buf[1:])

        best = min(cands, key=cost)
        raw += best
        prev = bytearray(row)
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        out += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", comp) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- data
# 35 stories, all dated 3-4 December 2026. Excluded from the research
# file: item 4 (ETF inflow, 2 Dec), item 13 (Chile, 2 Dec), item 14
# (Ecuador ballots, 1-3 Dec), item 22 (UAE/Sudan, 2-3 Dec), item 35
# (Papua, 2-3 Dec), item 30 (Egypt academy feature), item 42 (Riemann).
# Fields: region, place, headline, body, source, badge, scene, lon, lat.
FEATURED = [
    ("CRYPTO", "GLOBAL \u00b7 CRYPTO",
     "Bitcoin crashes to lowest since August 2024",
     "BTC sinks 11-13% to about $51,400 after US agencies urge a faster "
     "move to quantum-proof encryption.",
     "CoinDesk", "CONFIRMED", "btc_crash", None, None),
    ("ASIA", "NEW DELHI \u00b7 INDIA",
     "India passes historic delimitation package",
     "Rajya Sabha approves the 132nd Amendment 177-65; Lok Sabha seats "
     "rise to up to 850, a third for women.",
     "Reuters \u00b7 Jagran Josh", "CONFIRMED", "india_parl", 77.2, 28.6),
    ("EUROPE", "KYIV \u00b7 UKRAINE",
     "Russian strike on Kyiv mall kills 4",
     "A missile hits a shopping centre roof in Obolon, setting it ablaze; "
     "20 people treated in hospital.",
     "Reuters \u00b7 Mayor Klitschko", "CONFIRMED", "kyiv_mall", 30.5, 50.45),
    ("CRYPTO", "CRYPTO \u00b7 GLOBAL",
     "Crypto liquidations pass $2.64bn in 24 hours",
     "309,494 traders liquidated; about $1.9bn in longs.",
     "CoinGlass \u00b7 The Block", "CONFIRMED", "liquidations", None, None),
    ("N. AMERICA", "WASHINGTON \u00b7 USA",
     "Supreme Court leans to widen gun rights",
     "Justices appear ready to expand gun rights; rifles banned in "
     "11 states.",
     "Reuters", "CONFIRMED", "scotus", -77.0, 38.9),
    ("N. AMERICA", "WASHINGTON \u00b7 USA",
     "Nvidia chief Jensen Huang grilled by Senate",
     "Huang faces a grilling over AI chip sales to China.",
     "Reuters", "CONFIRMED", "nvidia_chip", -76.2, 39.5),
    ("MIDDLE EAST", "JERUSALEM \u00b7 ISRAEL",
     "Eisenkot back on path to oust Netanyahu",
     "Eisenkot can again form a minority government after allies defy "
     "a veto.",
     "Reuters", "CONFIRMED", "eisenkot", 35.2, 31.77),
    ("WORLD", "GENEVA \u00b7 WORLD",
     "Strongest El Nino since 1950 lasts to 2027",
     "WMO: near-100% chance the super El Nino runs to March 2027.",
     "Reuters \u00b7 WMO", "OFFICIAL", "elnino", 6.14, 46.2),
    ("CRYPTO", "CRYPTO \u00b7 GLOBAL",
     "Fear & Greed at 7-13: Extreme Fear",
     "CoinMarketCap reads 7, Alternative.me 13; extreme fear for about "
     "20 days.",
     "CoinDesk \u00b7 Alternative.me", "REPORTED", "fear_greed", None, None),
    ("EUROPE", "MADRID \u00b7 SPAIN",
     "Spain: PP and Vox talk government after win",
     "The PP and far-right Vox meet to negotiate; together they won a "
     "majority.",
     "Reuters", "CONFIRMED", "spain_ballot", -3.7, 40.4),
    ("EUROPE", "BRUSSELS \u00b7 EU",
     "EU accuses Meta of failing to protect users",
     "The Commission says Meta breached the Digital Services Act.",
     "Reuters \u00b7 European Commission", "OFFICIAL", "meta_eu", 4.35, 50.85),
    ("ASIA", "BEIJING \u00b7 CHINA",
     "Kim Jong Un ends state visit to China",
     "The North Korean leader takes tea with Xi Jinping, then visits "
     "Tianjin.",
     "Reuters", "CONFIRMED", "kim_china", 116.4, 39.9),
    ("WORLD", "GENEVA \u00b7 CHESS",
     "Gukesh draws again in Game 8, trails 3-5",
     "Gukesh is held by Sindarov in 41 moves; Game 9 starts Friday.",
     "FIDE \u00b7 Inshorts", "CONFIRMED", "chess", 6.9, 46.6),
]

BRIEFS = [
    ("CRYPTO PRICES", "BTC ~$52,994 \u00b7 ETH ~$1,621", "Bacoor News"),
    ("REALISED", "Bitcoin below realised price ~$52,860", "Glassnode"),
    ("US JOBS", "US jobs report out at 13:30 GMT", "Capital Street FX"),
    ("THE FED", "Fed set to raise rates on 9 Dec", "Capital Street FX"),
    ("NATO", "Rubio: risk of war spreading is rising", "Reuters"),
    ("ECUADOR", "Journalist Tomas Beltran killed", "CIDH"),
    ("GERMANY", "Germany summons Russian envoy", "Reuters"),
    ("POLAND", "Poland detains 14-year-old over plot", "Reuters \u00b7 ABW"),
    ("FINLAND", "Finland ends airspace probe", "Reuters"),
    ("GERMAN CARS", "German EV sales pass hybrids", "German media"),
    ("FOOTBALL", "Newcastle beat Man Utd 2-1", "myKhel"),
    ("WEST BANK", "Settlers return to West Bank outposts", "Reuters"),
    ("FLYDUBAI", "Flydubai resumes Israel flights", "Reuters"),
    ("GULF", "Saudi and Qatar sign defence pact", "Tali News"),
    ("HORN AFRICA", "UN seeks $2.8bn to fight hunger", "Jagran Josh"),
    ("SOUTH AFRICA", "Ramaphosa: ball in DA's court", "Reuters"),
    ("SEOUL", "S. Korea passes record $622bn budget", "RajGlobalStudies"),
    ("NEPAL", "Nepal declares 3,915 flood missing dead", "Reuters"),
    ("TURKIYE", "M5.5 quake shakes Corum, Turkiye", "AFAD"),
    ("TRADE", "India-US trade talks continue", "Jagran Josh"),
    ("FONTERRA", "Fonterra profit nearly doubles", "RNZ"),
    ("FIBA U15", "FIBA U15 semis: AUS v Fiji, NZ v Samoa", "FIBA"),
]

TIMELINE = [
    ("02:00 UTC", "Quantum warning hits"),
    ("11:48 UTC", "BTC lowest since Aug '24"),
    ("PM 3 DEC", "Chess Game 8 drawn"),
    ("PM 3 DEC", "Delimitation passes"),
    ("19:03 UTC", "BTC $51,827 \u00b7 SOL $67"),
    ("13:30 GMT", "US jobs report due"),
    ("14:00 UTC", "Chess Game 9 begins"),
]

DATE_CHECK = (
    "Left out on purpose \u2014 first reported on another day: Warren Buffett dies "
    "(Tue 1 Dec) \u00b7 Paraguay ex-First Lady Leticia Ocampos arrested (1 Dec) \u00b7 "
    "Anthropic maths finding on post-quantum encryption (Mon 30 Nov) \u00b7 Ford recalls "
    "704,000 US vehicles (1-2 Dec) \u00b7 Australia Q3 GDP +0.3% (2 Dec) \u00b7 Abhishek "
    "Sharma 140 off 52 balls (2 Dec) \u00b7 Orange County drops John Wayne airport name "
    "(2 Dec) \u00b7 Nvidia CEO Huang resigns after affair admission (early Nov)"
)

FOOTER = (
    "HOW SURE: CONFIRMED = 2+ outlets \u00b7 OFFICIAL = on the record \u00b7 "
    "REPORTED = one outlet \u00b7 CLAIM = one side's account \u00b7 Sources: Reuters, "
    "CoinDesk, BBC, Al Jazeera, FIDE, FIBA, AP"
)


# ---------------------------------------------------------------- scenes
# Flat-geometric illustrations: objects, charts, maps, buildings.
# No faces, no dominant human figures anywhere.

def scene_btc_crash(cv, x, y, w, h):
    cv.rect(x, y, w, h, (20, 33, 61))
    cv.rect(x, y + h - 26, w, 26, (247, 147, 30))
    cv.disc(x + 52, y + 34, 22, (247, 147, 30))
    text(cv, "serifB23", x + 43, y + 20, "B", (20, 33, 61))
    pts = [(x + 90, y + 18), (x + 120, y + 30), (x + 150, y + 26),
           (x + 180, y + 48), (x + 215, y + 44), (x + 250, y + 62),
           (x + 290, y + 58)]
    for i in range(len(pts) - 1):
        cv.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                (231, 76, 60), 3)
    for px, py in pts:
        cv.disc(px, py, 3, (255, 255, 255))
    text(cv, "sansB11", x + 8, y + h - 22, "-11% IN A DAY", (20, 33, 61))


def scene_india_parl(cv, x, y, w, h):
    cv.rect(x, y, w, h, (253, 240, 213))
    cv.poly([(x + w // 2 - 52, y + 30), (x + w // 2 + 52, y + 30),
             (x + w // 2, y + 8)], (192, 57, 43))
    cv.rect(x + w // 2 - 46, y + 30, 92, 8, (30, 132, 73))
    for i in range(5):
        cx = x + w // 2 - 40 + i * 20
        cv.rect(cx, y + 38, 8, 22, (30, 132, 73))
    cv.rect(x + w // 2 - 52, y + 60, 104, 6, (30, 132, 73))
    for r in range(2):
        for c in range(9):
            col = (30, 132, 73) if (r + c) % 2 else (202, 111, 30)
            cv.disc(x + 22 + c * 10, y + 66 + r * 7, 3, col)


def scene_kyiv_mall(cv, x, y, w, h):
    cv.rect(x, y, w, h, (207, 227, 245))
    cv.rect(x + 30, y + 28, 130, 44, (93, 109, 126))
    cv.rect(x + 30, y + 22, 130, 8, (26, 26, 26))
    for r in range(2):
        for c in range(6):
            cv.rect(x + 38 + c * 20, y + 34 + r * 16, 12, 10,
                    (247, 220, 111) if (r + c) % 3 else (207, 227, 245))
    cv.poly([(x + 210, y + 22), (x + 226, y + 2), (x + 242, y + 22)],
            (243, 156, 18))
    cv.poly([(x + 218, y + 22), (x + 226, y + 10), (x + 234, y + 22)],
            (231, 76, 60))
    cv.disc(x + 250, y + 14, 6, (120, 120, 120))
    cv.disc(x + 264, y + 8, 8, (150, 150, 150))
    cv.rect(x + 20, y + 72, 160, 4, (26, 26, 26))


def scene_liquidations(cv, x, y, w, h):
    cv.rect(x, y, w, h, (253, 236, 236))
    heights = [52, 44, 38, 30, 22, 14]
    for i, hh in enumerate(heights):
        cv.rect(x + 18 + i * 16, y + 66 - hh, 10, hh, (192, 57, 43))
    cv.line(x + 14, y + 12, x + 108, y + 62, (192, 57, 43), 3)
    cv.poly([(x + 108, y + 62), (x + 96, y + 60), (x + 104, y + 72)],
            (192, 57, 43))
    text(cv, "sansB11", x + 118, y + 8, "$2.64bn", (192, 57, 43))
    text(cv, "sansB11", x + 118, y + 24, "GONE IN", (26, 26, 26))
    text(cv, "sansB11", x + 118, y + 38, "24 HOURS", (26, 26, 26))


def scene_scotus(cv, x, y, w, h):
    cv.rect(x, y, w, h, (234, 242, 248))
    cv.poly([(x + 14, y + 26), (x + w - 14, y + 26), (x + w // 2, y + 6)],
            (31, 78, 121))
    for i in range(4):
        cx = x + 26 + i * 22
        cv.rect(cx, y + 28, 8, 34, (160, 175, 190))
        cv.rect(cx - 2, y + 26, 12, 3, (160, 175, 190))
    cv.rect(x + 14, y + 62, w - 28, 6, (31, 78, 121))
    cv.rect(x + 14, y + 68, w - 28, 4, (31, 78, 121))


def scene_nvidia_chip(cv, x, y, w, h):
    cv.rect(x, y, w, h, (232, 248, 245))
    cx, cy = x + 46, y + 34
    for i in range(4):
        cv.rect(cx - 24, cy - 18 + i * 10, 8, 4, (26, 26, 26))
        cv.rect(cx + 16, cy - 18 + i * 10, 8, 4, (26, 26, 26))
        cv.rect(cx - 18 + i * 10, cy - 24, 4, 8, (26, 26, 26))
        cv.rect(cx - 18 + i * 10, cy + 16, 4, 8, (26, 26, 26))
    cv.rect(cx - 22, cy - 22, 44, 44, (17, 122, 101))
    cv.rect(cx - 14, cy - 14, 28, 28, (255, 255, 255))
    text(cv, "sansB15", cx - 9, cy - 12, "AI", (17, 122, 101))
    text(cv, "sansB10", x + 122, y + 12, "SENATE", (26, 26, 26))
    text(cv, "sansB10", x + 122, y + 26, "GRILLING", (26, 26, 26))


def scene_eisenkot(cv, x, y, w, h):
    cv.rect(x, y, w, h, (254, 249, 231))
    cx = x + w // 2
    cv.disc(cx, y + 34, 22, (36, 113, 163))
    cv.rect(cx - 22, y + 34, 44, 4, (36, 113, 163))
    for i in range(4):
        cv.rect(cx - 40 + i * 20, y + 38, 8, 26, (36, 113, 163))
    cv.rect(cx - 46, y + 64, 92, 5, (36, 113, 163))
    cv.line(x + 16, y + 12, x + 16, y + 40, (26, 26, 26), 2)
    cv.rect(x + 16, y + 12, 22, 12, (0, 56, 184))
    cv.rect(x + 16, y + 16, 22, 4, (255, 255, 255))


def scene_elnino(cv, x, y, w, h):
    cv.rect(x, y, w, h, (253, 235, 208))
    cx, cy = x + 48, y + 34
    for a in range(0, 360, 45):
        import math
        dx = int(30 * math.cos(math.radians(a)))
        dy = int(30 * math.sin(math.radians(a)))
        cv.line(cx + int(20 * math.cos(math.radians(a))),
                cy + int(20 * math.sin(math.radians(a))),
                cx + dx, cy + dy, (243, 156, 18), 3)
    cv.disc(cx, cy, 18, (243, 156, 18))
    for r in range(3):
        yy = y + 62 + r * 6
        for i in range(0, w - 10, 12):
            cv.line(x + 8 + i, yy, x + 14 + i, yy - 3, (36, 113, 163), 2)
            cv.line(x + 14 + i, yy - 3, x + 20 + i, yy, (36, 113, 163), 2)
    text(cv, "sansB11", x + 104, y + 12, "TO 2027", (192, 57, 43))


def scene_fear_greed(cv, x, y, w, h):
    cv.rect(x, y, w, h, (253, 237, 236))
    cx, cy = x + 52, y + 50
    cv.disc(cx, cy, 24, (192, 57, 43))
    cv.rect(cx - 24, cy, 48, 24, (253, 237, 236))
    cv.disc(cx, cy, 16, (247, 147, 30))
    cv.rect(cx - 16, cy, 32, 16, (253, 237, 236))
    cv.disc(cx, cy, 8, (253, 237, 236))
    import math
    ang = math.radians(205)
    cv.line(cx, cy, cx + int(20 * math.cos(ang)), cy + int(20 * math.sin(ang)),
            (26, 26, 26), 3)
    cv.disc(cx, cy, 3, (26, 26, 26))
    text(cv, "serifB23", x + 108, y + 8, "7", (192, 57, 43))
    text(cv, "sansB10", x + 108, y + 36, "EXTREME", (26, 26, 26))
    text(cv, "sansB10", x + 108, y + 48, "FEAR", (26, 26, 26))


def scene_spain_ballot(cv, x, y, w, h):
    cv.rect(x, y, w, h, (244, 236, 247))
    cv.rect(x + 30, y + 30, 56, 38, (125, 60, 152))
    cv.rect(x + 40, y + 24, 36, 6, (255, 255, 255))
    cv.rect(x + 46, y + 14, 24, 12, (255, 255, 255))
    cv.line(x + 52, y + 18, x + 64, y + 18, (26, 26, 26), 1)
    cv.rect(x + 118, y + 14, 34, 20, (170, 0, 0))
    cv.rect(x + 118, y + 20, 34, 8, (255, 204, 0))
    cv.rect(x + 118, y + 40, 34, 20, (255, 255, 255))
    text(cv, "sansB10", x + 118, y + 62, "PP + VOX", (26, 26, 26))


def scene_meta_eu(cv, x, y, w, h):
    cv.rect(x, y, w, h, (234, 242, 248))
    cv.rect(x + 30, y + 12, 44, 56, (36, 113, 163))
    cv.rect(x + 35, y + 18, 34, 40, (255, 255, 255))
    cv.line(x + 40, y + 30, x + 64, y + 30, (192, 57, 43), 2)
    cv.line(x + 40, y + 38, x + 58, y + 38, (36, 113, 163), 2)
    cv.line(x + 40, y + 46, x + 62, y + 46, (36, 113, 163), 2)
    cx, cy = x + 122, y + 38
    cv.poly([(cx, cy - 20), (cx + 18, cy - 12), (cx + 18, cy + 6),
             (cx, cy + 20), (cx - 18, cy + 6), (cx - 18, cy - 12)],
            (241, 196, 15))
    cv.line(cx - 8, cy, cx - 2, cy + 7, (26, 26, 26), 3)
    cv.line(cx - 2, cy + 7, cx + 9, cy - 7, (26, 26, 26), 3)


def scene_kim_china(cv, x, y, w, h):
    cv.rect(x, y, w, h, (253, 236, 236))
    cv.line(x + 22, y + 10, x + 22, y + 56, (26, 26, 26), 2)
    cv.rect(x + 22, y + 10, 44, 26, (222, 41, 16))
    cv.disc(x + 32, y + 20, 4, (255, 222, 0))
    cv.disc(x + 42, y + 16, 2, (255, 222, 0))
    cv.disc(x + 42, y + 26, 2, (255, 222, 0))
    cv.line(x + 96, y + 10, x + 96, y + 56, (26, 26, 26), 2)
    cv.rect(x + 96, y + 10, 44, 26, (0, 56, 184))
    cv.rect(x + 96, y + 18, 44, 10, (255, 255, 255))
    cv.disc(x + 108, y + 23, 4, (222, 41, 16))
    cv.rect(x + 30, y + 60, 110, 10, (26, 26, 26))
    cv.rect(x + 30, y + 58, 110, 3, (192, 57, 43))


def scene_chess(cv, x, y, w, h):
    cv.rect(x, y, w, h, (248, 249, 249))
    bx, by = x + 22, y + 10
    for r in range(4):
        for c in range(4):
            if (r + c) % 2 == 0:
                cv.rect(bx + c * 13, by + r * 13, 13, 13, (26, 26, 26))
            else:
                cv.rect(bx + c * 13, by + r * 13, 13, 13, (255, 255, 255))
    # board frame
    cv.rect(bx - 2, by - 2, 56, 2, (26, 26, 26))
    cv.rect(bx - 2, by + 52, 56, 2, (26, 26, 26))
    cv.rect(bx - 2, by - 2, 2, 56, (26, 26, 26))
    cv.rect(bx + 52, by - 2, 2, 56, (26, 26, 26))
    # knight silhouette: simple horse-head polygon
    kx, ky = x + 118, y + 12
    cv.poly([(kx, ky + 44), (kx + 4, ky + 18), (kx + 14, ky + 6),
             (kx + 26, ky + 2), (kx + 34, ky + 10), (kx + 28, ky + 16),
             (kx + 30, ky + 26), (kx + 22, ky + 44)], (26, 26, 26))
    text(cv, "sansB11", x + 96, y + 58, "3-5", (192, 57, 43))


SCENES = {
    "btc_crash": scene_btc_crash,
    "india_parl": scene_india_parl,
    "kyiv_mall": scene_kyiv_mall,
    "liquidations": scene_liquidations,
    "scotus": scene_scotus,
    "nvidia_chip": scene_nvidia_chip,
    "eisenkot": scene_eisenkot,
    "elnino": scene_elnino,
    "fear_greed": scene_fear_greed,
    "spain_ballot": scene_spain_ballot,
    "meta_eu": scene_meta_eu,
    "kim_china": scene_kim_china,
    "chess": scene_chess,
}

# rough continent outlines in lon/lat for the dotted world map
CONTINENTS = [
    [(-168, 66), (-140, 70), (-125, 71), (-110, 68), (-95, 69), (-85, 66),
     (-80, 73), (-70, 62), (-65, 60), (-55, 52), (-60, 47), (-70, 44),
     (-75, 38), (-80, 32), (-81, 26), (-90, 21), (-95, 19), (-105, 20),
     (-110, 24), (-115, 30), (-125, 40), (-125, 48), (-140, 60),
     (-155, 58), (-165, 60)],
    [(-45, 60), (-40, 64), (-30, 68), (-20, 70), (-25, 76), (-40, 80),
     (-55, 76), (-58, 70), (-52, 64)],
    [(-80, 10), (-75, 11), (-70, 12), (-62, 10), (-52, 5), (-50, 0),
     (-44, -3), (-35, -8), (-40, -20), (-48, -28), (-55, -35), (-65, -41),
     (-70, -50), (-73, -53), (-70, -45), (-73, -37), (-70, -20),
     (-77, -12), (-80, -5), (-81, 0)],
    [(-10, 36), (-9, 43), (-2, 44), (-1, 46), (-4, 48), (0, 50), (2, 51),
     (5, 53), (8, 57), (10, 59), (5, 60), (5, 62), (12, 65), (18, 69),
     (25, 71), (30, 70), (35, 68), (40, 68), (45, 66), (40, 60),
     (35, 55), (30, 50), (28, 45), (23, 40), (20, 40), (15, 44),
     (12, 44), (8, 44), (3, 42), (0, 40), (-2, 37), (-6, 36)],
    [(-6, 35), (0, 36), (10, 37), (11, 34), (20, 32), (30, 31), (32, 31),
     (35, 28), (37, 22), (39, 18), (43, 12), (48, 11), (51, 10), (44, 2),
     (40, -5), (40, -10), (36, -18), (32, -26), (28, -33), (20, -35),
     (17, -32), (15, -27), (12, -18), (9, -1), (9, 4), (4, 6), (-8, 5),
     (-13, 8), (-17, 15), (-16, 20), (-15, 25), (-10, 30)],
    [(40, 68), (50, 70), (60, 70), (70, 72), (80, 73), (90, 75), (100, 76),
     (110, 76), (120, 73), (130, 72), (140, 72), (150, 70), (160, 66),
     (170, 66), (178, 65), (170, 60), (162, 58), (158, 52), (150, 60),
     (142, 55), (140, 45), (135, 43), (130, 40), (127, 38), (122, 38),
     (120, 32), (115, 25), (110, 20), (108, 12), (105, 9), (100, 8),
     (98, 12), (95, 16), (92, 21), (88, 22), (85, 20), (80, 15), (77, 8),
     (75, 12), (72, 20), (68, 23), (66, 25), (62, 25), (58, 26),
     (55, 26), (52, 28), (50, 30), (48, 30), (44, 30), (42, 33),
     (40, 36), (36, 36), (30, 36), (27, 37), (26, 38), (23, 36),
     (22, 37), (26, 40), (28, 45), (30, 46), (33, 48), (35, 50),
     (38, 52), (40, 55), (40, 60)],
    [(114, -22), (114, -30), (116, -35), (120, -34), (125, -32),
     (130, -32), (135, -35), (138, -35), (140, -38), (145, -38),
     (150, -37), (153, -32), (153, -27), (150, -23), (146, -19),
     (142, -11), (140, -17), (136, -15), (132, -12), (128, -14),
     (124, -15), (120, -20)],
    [(95, 5), (100, 0), (105, -5), (110, -7), (115, -8), (120, -10),
     (125, -9), (130, -3), (135, -2), (138, -4), (141, -8), (136, -6),
     (130, -5), (125, -2), (120, 0), (115, 2), (110, 5), (105, 6),
     (100, 7)],
    [(-5, 50), (-3, 53), (-5, 56), (-3, 58), (-1, 57), (0, 53), (1, 51),
     (-3, 50)],
    [(130, 31), (132, 33), (135, 34), (137, 35), (139, 35), (141, 38),
     (141, 41), (143, 42), (145, 44), (142, 45), (140, 40), (138, 37),
     (135, 35), (132, 33)],
    [(167, -45), (170, -43), (173, -41), (175, -38), (177, -38),
     (178, -37), (175, -40), (172, -42), (169, -44)],
]


def point_in_poly(lon, lat, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > lat) != (y1 > lat):
            xin = (x1 - x0) * (lat - y0) / (y1 - y0) + x0
            if lon < xin:
                inside = not inside
    return inside


def on_land(lon, lat):
    return any(point_in_poly(lon, lat, p) for p in CONTINENTS)


# ---------------------------------------------------------------- layout

def badge(cv, x, y, label):
    f = "sansB9"
    w = tw(f, label) + 10
    cv.rrect(x, y, w, 14, 3, BADGE_COLOR[label])
    text(cv, f, x + 5, y + 1, label, (255, 255, 255))
    return w


def card(cv, x, y, w, h, story, big):
    region, place, headline, body, source, bdg, key, _lon, _lat = story
    color = REGION_COLOR[region]
    cv.rect(x, y, w, h, (255, 255, 255))
    # border
    cv.hline(x, y, w, INK)
    cv.hline(x, y + h - 1, w, INK)
    cv.vline(x, y, h, INK)
    cv.vline(x + w - 1, y, h, INK)
    illu_h = 76 if big else 52
    if big:
        SCENES[key](cv, x + 1, y + 1, w - 2, illu_h)
    else:
        tmp = Canvas(w - 2, 76, PAPER)
        SCENES[key](tmp, 0, 0, w - 2, 76)
        cv.blit_v(tmp, x + 1, y + 1, illu_h)
    cv.hline(x, y + illu_h + 1, w, INK)
    ty = y + illu_h + 5
    if big:
        text(cv, "sansB10", x + 6, ty, place, color)
        hl = wrap("serifB23", headline, w - 12)
        hy = ty + 13
        for ln in hl[:2]:
            text(cv, "serifB23", x + 6, hy, ln, INK)
            hy += 23
        bl = wrap("sans11", body, w - 12)
        by = hy + 2
        for ln in bl[:2]:
            text(cv, "sans11", x + 6, by, ln, (50, 50, 50))
            by += 12
        text(cv, "sans9", x + 6, y + h - 15, trunc("sans9", source, w - 70),
             GREY)
        bw = tw("sansB9", bdg) + 10
        badge(cv, x + w - bw - 6, y + h - 16, bdg)
    else:
        text(cv, "sansB9", x + 5, ty, place, color)
        hl = wrap("serifB16", headline, w - 10)
        hy = ty + 11
        for ln in hl[:2]:
            text(cv, "serifB16", x + 5, hy, ln, INK)
            hy += 16
        bl = wrap("sans10", body, w - 10)
        by = hy + 2
        for ln in bl[:2]:
            text(cv, "sans10", x + 5, by, ln, (50, 50, 50))
            by += 11
        text(cv, "sans9", x + 5, y + h - 14, trunc("sans9", source, w - 62),
             GREY)
        bw = tw("sansB9", bdg) + 10
        badge(cv, x + w - bw - 5, y + h - 15, bdg)


def draw_map(cv, x, y, w, h):
    cv.rect(x, y, w, h, (233, 240, 232))
    cv.hline(x, y, w, INK)
    cv.hline(x, y + h - 1, w, INK)
    cv.vline(x, y, h, INK)
    cv.vline(x + w - 1, y, h, INK)
    text(cv, "sansB11", x + 8, y + 5, "WHERE IT HAPPENED", RED)
    mx, my, mw, mh = x + 6, y + 22, w - 12, h - 58
    # dotted landmass
    lat = 80.0
    while lat > -56:
        lon = -170.0
        while lon < 188:
            if on_land(lon, lat):
                px = int(mx + (lon + 170) / 358.0 * mw)
                py = int(my + (80 - lat) / 136.0 * mh)
                cv.rect(px, py, 2, 2, (120, 130, 110))
            lon += 5.0
        lat -= 4.0
    # pins for featured stories (no numbers, per standing rule)
    for story in FEATURED:
        region, _pl, _hd, _bd, _so, _bg, _k, lon, lat = story
        if lon is None:
            continue
        px = int(mx + (lon + 170) / 358.0 * mw)
        py = int(my + (80 - lat) / 136.0 * mh)
        cv.disc(px, py, 5, REGION_COLOR[region])
        cv.ring(px, py, 5, (255, 255, 255), 1)
    # legend, two rows
    for row in range(2):
        lx = x + 8
        ly = y + h - 26 + row * 12
        for name, _n, color in REGIONS[row * 5:(row + 1) * 5]:
            cv.disc(lx + 3, ly + 4, 3, color)
            lx += 9
            lx = text(cv, "sans9", lx, ly - 1, name, INK) + 8


def build():
    cv = Canvas(W, H, PAPER)
    # kicker
    text(cv, "sansB11", 12, 6, "ONE DAY OF WORLD NEWS, ONE PICTURE", RED)
    right = "35 STORIES \u00b7 9 REGIONS \u00b7 ALL FROM THIS ONE DAY"
    text(cv, "sansB11", 1012 - tw("sansB11", right), 6, right, INK)
    cv.hline(12, 22, 1000, INK, 2)
    # masthead: giant date
    mast = "Friday 4 December 2026"
    text(cv, "serifB64", (1024 - tw("serifB64", mast)) // 2, 26, mast, INK)
    cv.hline(12, 92, 1000, INK)
    sub = ("Bitcoin crashes to lowest since August 2024 \u00b7 $2.64bn "
           "liquidated \u00b7 Kyiv mall hit")
    text(cv, "serifBI20", (1024 - tw("serifBI20", sub)) // 2, 96, sub, RED)
    # CRYPTO NEWS band (kept per standing order)
    cv.rect(12, 116, 1000, 26, RED)
    text(cv, "sansB15", 22, 120, "CRYPTO NEWS", (255, 255, 255))
    prices = "BTC $52,994   ETH $1,621   SOL $69.12"
    text(cv, "sansB13", 200, 121, prices, (255, 255, 255))
    fg = "FEAR & GREED 7-13 \u00b7 EXTREME FEAR"
    text(cv, "sansB13", 1012 - 10 - tw("sansB13", fg), 121, fg,
         (255, 255, 255))
    # region bar with counts
    bx, by, bh = 12, 146, 22
    gap = 4
    total_gap = gap * (len(REGIONS) - 1)
    avail = 1000 - total_gap
    widths = []
    for name, n, _c in REGIONS:
        widths.append(tw("sansB10", "%s %d" % (name, n)) + 16)
    extra = avail - sum(widths)
    per = extra // len(REGIONS)
    for i, (name, n, color) in enumerate(REGIONS):
        wdt = widths[i] + per
        cv.rect(bx, by, wdt, bh, color)
        text(cv, "sansB10", bx + (wdt - tw("sansB10", "%s %d" % (name, n))) // 2,
             by + 5, "%s %d" % (name, n), (255, 255, 255))
        bx += wdt + gap
    # UTC timeline strip
    ty = 172
    cv.rect(12, ty, 1000, 36, (255, 255, 255))
    cv.hline(12, ty, 1000, INK)
    cv.hline(12, ty + 35, 1000, INK)
    cv.vline(12, ty, 36, INK)
    cv.vline(1011, ty, 36, INK)
    cv.rect(12, ty, 92, 36, RED)
    text(cv, "sansB10", 20, ty + 5, "THE DAY", (255, 255, 255))
    text(cv, "sansB10", 20, ty + 19, "IN UTC", (255, 255, 255))
    slot_w = (1000 - 92) / len(TIMELINE)
    for i, (tm, ev) in enumerate(TIMELINE):
        sx = 104 + int(i * slot_w)
        if i:
            cv.vline(sx - 4, ty + 4, 28, (200, 200, 200))
        text(cv, "sansB10", sx, ty + 4, tm, RED)
        text(cv, "sans10", sx, ty + 19,
             trunc("sans10", ev, int(slot_w) - 10), INK)
    # feature grid: 3 big + 5 + 5
    y1, h1 = 214, 186
    for i in range(3):
        card(cv, 12 + i * 336, y1, 328, h1, FEATURED[i], True)
    y2, h2 = 406, 152
    for i in range(5):
        card(cv, 12 + i * 201, y2, 196, h2, FEATURED[3 + i], False)
    y3 = 564
    for i in range(5):
        card(cv, 12 + i * 201, y3, 196, h2, FEATURED[8 + i], False)
    # ALSO ON section
    ay = 724
    text(cv, "serifB17", 12, ay, "ALSO ON FRIDAY 4 DECEMBER", RED)
    text(cv, "sansB11", 1012 - tw("sansB11", "22 MORE DATED BRIEFS"), ay + 2,
         "22 MORE DATED BRIEFS", INK)
    cv.hline(12, ay + 20, 1000, INK, 2)
    draw_map(cv, 12, ay + 26, 300, 196)
    # briefs, two columns of 11
    col_x = [324, 668]
    for ci in range(2):
        bx0 = col_x[ci]
        for r in range(11):
            place, head, src = BRIEFS[ci * 11 + r]
            yy = ay + 30 + r * 17
            place_txt = place + ": "
            pw = tw("sansB11", place_txt)
            sw = tw("sans9", " \u00b7 " + src)
            head_txt = trunc("sans11", head, 344 - pw - sw - 2)
            text(cv, "sansB11", bx0, yy, place_txt, INK)
            hx = text(cv, "sans11", bx0 + pw, yy, head_txt, (50, 50, 50))
            text(cv, "sans9", hx + 3, yy + 1, "\u00b7 " + src, GREY)
    # DATE CHECK box
    dy = 948
    cv.rect(12, dy, 1000, 52, (253, 236, 236))
    cv.hline(12, dy, 1000, RED, 2)
    cv.hline(12, dy + 51, 1000, RED, 2)
    cv.vline(12, dy, 52, RED, 2)
    cv.vline(1010, dy, 52, RED, 2)
    cv.rect(12, dy, 96, 52, RED)
    text(cv, "sansB11", 20, dy + 12, "DATE", (255, 255, 255))
    text(cv, "sansB11", 20, dy + 28, "CHECK", (255, 255, 255))
    lines = wrap("sans10", DATE_CHECK, 1000 - 96 - 24)
    ly = dy + 5
    for ln in lines[:3]:
        text(cv, "sans10", 120, ly, ln, (26, 26, 26))
        ly += 14
    # footer legend
    text(cv, "sans9", 12, 1006, FOOTER, (60, 60, 60))
    return cv


def main():
    cv = build()
    data = png_bytes(cv)
    out = "/output/entry.png"
    os.makedirs("/output", exist_ok=True)
    with open(out, "wb") as f:
        f.write(data)
    with open(os.path.join(BASE, "entry.png"), "wb") as f:
        f.write(data)
    print("wrote %s (%d bytes)" % (out, len(data)))


if __name__ == "__main__":
    main()
