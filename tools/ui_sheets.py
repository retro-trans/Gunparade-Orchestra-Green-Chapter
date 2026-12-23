"""English labels drawn into the pictures White Chapter's port did not cover.

Seen in Unit Setup, the strategy meeting, battle orders and Mission Info. Labels use
the game's own letters (ui_labels.typeset) and each picture's own palette. Only
pixels change: headers, palettes and sizes stay as they were.

Battle also keeps every unit, terrain and building name as a picture: two sheets, and
a small tag each (FACE_NML*.TM2). Unit names match battle_names.json. TAGS lists the
tags' places and hashes.

work/translation/en/ui_sheets.en.json holds the text; PLACES lists every copy.
"""
import hashlib
import json
from pathlib import Path
import struct

from kerning import glyphs
from ui_labels import typeset

TEXT = Path("work/translation/en/ui_sheets.en.json")
TAGS = Path("work/ui/ui_tags.json")
# picture: [(member, offset)]
PLACES = {
    "hangar": [(11990, 176336)],
    "orders": [(1389, 292896), (1391, 292864), (2672, 0)],
    "skip": [(12222, 0)],
    "meeting": [(12224, 0)],
    "meeting_rows": [(12226, 0)],
    "units": [(1384, 232344)],
    "units_loose": [(1940, 0)],
    "targets": [(1384, 416152), (2041, 0)],
    "order_words": [(1389, 277632), (1391, 277600), (2674, 0)],
    "hospital": [(11990, 239568)],
    # Already in English; two labels ran into the text beside them.
    "mission": [(2557, 0), (1412, 291896), (1415, 314256), (1417, 314256)],
    # Also English: "Cost" ran into "Influence", which is drawn right after it.
    "cost": [(11990, 212304)],
}
# Start of the SHA-1 of the pixels and palette drawn over.
SHA1 = {"hangar": "4390135d5a5d", "orders": "3dfbfeaa189e", "skip": "f46b093f819f",
        "meeting": "32ba4b26b804", "meeting_rows": "a875462621b7", "mission": "e41b29d7dfee",
        "units": "4d4a3afca771", "units_loose": "3910524d22ae", "targets": "72c8993d7187",
        "order_words": "8362f954a0e4", "hospital": "a9b78dffc75e", "cost": "a6e61d774f99"}
FACE, EDGE = (225, 254, 255, 128), (52, 153, 254, 128)
FIELD_W = (55, 73, 73, 90, 55, 73, 54, 55, 55, 55, 46, 46, 109)
ACTION_W = (38, 38, 38, 38, 38, 38, 54, 74, 74, 38)


def mix(a, b, t):
    return tuple(x+(y-x)*t for x, y in zip(a, b))


class Picture:
    """One TIM2 picture with 16 or 256 colours of 32 bits."""
    def __init__(self, data, at):
        self.data, self.at = data, at
        head = at+(128 if data[at+5] else 16)
        _, clut, size, header, count, _, mips, ct, fmt, self.w, self.h = struct.unpack_from("<IIIHH4BHH", data, head)
        if data[at:at+4] != b"TIM2" or ct != 3 or mips != 1 or (fmt, count) not in ((4, 16), (5, 256)):
            raise ValueError("Unexpected picture")
        self.start, self.size, self.four = head+header, size, fmt == 4
        raw = data[self.start:self.start+size]
        self.px = bytearray(v for x in raw for v in (x & 15, x >> 4)) if self.four else bytearray(raw)
        pal = data[self.start+size:self.start+size+4*count]
        # 256-colour palettes swap entries 8-15 and 16-23 of every 32.
        order = [k if self.four else (k & ~0x18) | (k & 8) << 1 | (k & 16) >> 1 for k in range(count)]
        self.colors = [tuple(pal[4*k:4*k+4]) for k in order]
        self.cache = {}
        self.digest = hashlib.sha1(raw+pal).hexdigest()[:12]

    def color(self, x, y):
        return self.colors[self.px[y*self.w+x]]

    def set(self, x, y, color):
        key = tuple(round(c) for c in color)
        if key not in self.cache:
            # Compare as drawn, so a clear pixel's hidden colour does not matter.
            def look(c):
                return (*(v*c[3]/128 for v in c[:3]), 2*c[3])
            want = look(key)
            self.cache[key] = min(range(len(self.colors)),
                                  key=lambda j: sum((a-b)**2 for a, b in zip(look(self.colors[j]), want)))
        self.px[y*self.w+x] = self.cache[key]

    def clear(self, x, y, w, h, color=(0, 0, 0, 0)):
        for v in range(y, y+h):
            for u in range(x, x+w):
                self.set(u, v, color)

    def write(self, alphabet, label, x, y, w, h, center=False, shadow=False,
              face=(255, 255, 255, 128)):
        cover = typeset(alphabet, label, w-2, h-3)
        dh, dw = len(cover), len(cover[0])
        dx, dy = (w-dw)//2 if center else 1, (h-dh)//2

        def alpha(u, v):
            return cover[v][u] if 0 <= u < dw and 0 <= v < dh else 0
        for v in range(h):
            for u in range(w):
                a, b = u-dx, v-dy
                t = alpha(a, b)
                if shadow:
                    rim, edge = max(alpha(a-1, b-1), alpha(a, b-1), alpha(a-1, b)), (0, 0, 0, 128)
                    ink = face
                else:
                    rim, edge = max(alpha(a-1, b), alpha(a+1, b), alpha(a, b-1), alpha(a, b+1)), EDGE
                    ink = FACE
                if t or rim:
                    base = self.color(x+u, y+v)
                    if not base[3]:
                        base = (*edge[:3], 0)
                    self.set(x+u, y+v, mix(mix(base, edge, rim), ink, t))

    def save(self):
        px = self.px
        self.data[self.start:self.start+self.size] = (
            bytes(a | b << 4 for a, b in zip(px[::2], px[1::2])) if self.four else px)


def hangar(p, abc, text):
    for j, (label, w) in enumerate(zip(text["hangar_fields"], FIELD_W)):
        p.clear(0, 20*j, w, 20)
        p.write(abc, label, 0, 20*j, w, 20)
    for j, (label, w) in enumerate(zip(text["hangar_actions"], ACTION_W)):
        p.clear(90, 20*j, w, 20)
        p.write(abc, label, 90, 20*j, w, 20)
    p.clear(144, 131, 14, 9)            # the full stop-like end of the old "remove"


def orders(p, abc, text):
    """44x26 badges, five a row. The badge is rebuilt from the columns beside its text."""
    for j, label in enumerate(text["orders"]):
        x, y = j % 5*44, j//5*26
        glow = 11 <= j <= 13                    # these three only have a clean left edge
        a, b = (1, 41) if glow else (4, 39)
        for v in range(y+3, y+23):
            left, right = p.color(x+a, v), p.color(x+(a if glow else b), v)
            for u in range(a+1, b):
                p.set(x+u, v, mix(left, right, (u-a)/(b-a)))
        p.write(abc, label, x+3, y+3, 38, 20, center=True, shadow=True)


def skip(p, abc, text):
    p.clear(0, 0, 56, 13)
    for v in (13, 14):                  # its glow reaches the row above the arrow
        for u in range(56):
            r, _, b, a = p.color(u, v)
            if a and b > r+40:
                p.set(u, v, (0, 0, 0, 0))
    p.write(abc, text["skip"], 0, 0, 56, 14, center=True)


def meeting(p, abc, text):
    for label, x, w in zip(text["meeting"], (28, 268), (60, 64)):
        for v in range(9, 31):
            p.clear(x, v, w, 1, p.color(x-2, v))
        p.write(abc, label, x, 10, w, 20, center=x > 100)


def meeting_rows(p, abc, text):
    for j, label in enumerate(text["meeting_rows"]):
        p.clear(0, 18*j, 52, 18)
        p.write(abc, label, 0, 18*j, 52, 18)


def mission(p, abc, text):
    for j, label in enumerate(text["mission"]):
        p.clear(0, 19*(12+j), p.w, 19)
        p.write(abc, label, 0, 19*(12+j), 44, 19)


def grid(p, abc, labels, columns):
    for j, label in enumerate(labels):
        x, y = j % columns*164, j//columns*20
        p.clear(x, y, 164, 20)
        p.write(abc, label, x, y, 162, 20, shadow=True)


def units(p, abc, text):
    grid(p, abc, text["units"], 4)


def units_loose(p, abc, text):
    """The copy outside the pack names three units differently."""
    labels = list(text["units"])
    for j, label in text["units_loose"].items():
        labels[int(j)] = label
    grid(p, abc, labels, 4)


def targets(p, abc, text):
    grid(p, abc, text["targets"], 3)


def tag(p, abc, label):
    p.clear(0, 0, p.w, p.h)
    p.write(abc, label, 0, 0, 164, 20, shadow=True)


def order_words(p, abc, text):
    """34x18 cells, eleven a row: white, grey, then four white and four grey."""
    p.clear(0, 0, p.w, 54)
    white, grey = (255, 255, 255, 128), (118, 118, 118, 128)
    first, second = text["order_words"], text["order_words_2"]
    for j, label in enumerate(first+first+second+second):
        face = white if j < 11 or 22 <= j < 26 else grey
        p.write(abc, label, j % 11*34, j//11*18, 34, 18, center=True, shadow=True, face=face)


def hospital(p, abc, text):
    """60x56 stamps: a red triangle or cross with white words over it. The red is put
    back from the same spot in another stamp or its mirror image, where no word is."""
    def clean(c):
        return c[3] < 8 or c[0] > 170 and c[1] < 60 and c[3] > 100
    red = (220, 12, 16, 128)
    old = [[p.color(x, y) for x in range(p.w)] for y in range(56)]
    triangle = {}
    for y in range(56):
        for u in range(60):
            spots = [old[y][x+k] for x in (0, 60, 120, 300) for k in (u, 59-u)]
            triangle[u, y] = next((c for c in spots if clean(c)), red)
    word = text["hospital"]
    for x, lines in ((0, (word[1], word[0])), (60, (word[2], word[0])), (120, (word[3], word[0])), (300, (word[5],))):
        for (u, y), c in triangle.items():
            p.set(x+u, y, c)
        for k, line in enumerate(lines):
            p.write(abc, line, x+1, (17 if len(lines) == 1 else 8+22*k), 58, 22, center=True, shadow=True)
    for y in range(17, 41):
        for u in range(60):
            if not clean(old[y][180+u]):
                p.set(180+u, y, red if abs(abs(u-29.5)-abs(y-27.5)) < 6 else (0, 0, 0, 0))
    p.write(abc, word[4], 181, 17, 58, 22, center=True, shadow=True)


def cost(p, abc, text):
    p.clear(94, 0, 48, 28)
    p.write(abc, text["cost"], 95, 0, 34, 22)


def apply(assets, read, sheet, widths):
    """Draw into `assets` (member: bytes), reading members not there yet."""
    text, abc = json.loads(TEXT.read_bytes()), glyphs(sheet, widths)
    done = {}
    for kind, places in PLACES.items():
        for member, at in places:
            data = done.setdefault(member, bytearray(assets.get(member) or read(member)))
            p = Picture(data, at)
            if SHA1[kind] != p.digest:
                raise ValueError(f"Unexpected picture in {member}")
            globals()[kind](p, abc, text)
            p.save()
    for name, (digest, places) in json.loads(TAGS.read_bytes()).items():
        for member, at in places:
            data = done.setdefault(member, bytearray(assets.get(member) or read(member)))
            p = Picture(data, at)
            if p.digest != digest:
                raise ValueError(f"Unexpected tag in {member}")
            tag(p, abc, text["tags"][name])
            p.save()
    for member, data in done.items():
        if len(data) != len(read(member)):
            raise ValueError("Picture size changed")
        assets[member] = bytes(data)
    return assets
