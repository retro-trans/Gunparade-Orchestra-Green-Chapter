"""Draw English labels into the button prompt and title sheets.

The drawing is ported from White Chapter's tools/ui_font.py: the game's own
24-pixel letters, scaled down and coloured with each sheet's own palette. Four of
the six sheets are identical in both games. Layouts pick labels by cell or
rectangle, so only pixels change. Headers, palettes, sizes and code do not.
"""
import json
from pathlib import Path
import struct

from kerning import glyphs

LABELS = Path("work/translation/en/ui_labels.en.json")
# Prompt sheets: 91x19 cells, two per row, and how many are used.
PROMPTS = {1838: 36, 10171: 36, 10208: 36, 12176: 24, 12256: 26}
WIDE_SWITCH = (12176, 12256)            # cell 20 spans both columns there
TITLE = 12282


def typeset(alphabet, label, w, h, scale=.86):
    """Coverage rows for a label, area-filtered to fit w by h."""
    lines = [sum((alphabet[c][y] for c in label), []) for y in range(24)]
    ink = [x for line in lines for x, a in enumerate(line) if a]
    lo, hi = min(ink), max(ink) + 1
    lines = [line[lo:hi] for line in lines]
    while not any(lines[0]):
        lines.pop(0)
    while not any(lines[-1]):
        lines.pop()
    sw, sh = hi - lo, len(lines)
    dh = min(h, round(sh * scale))
    dw = min(w, round(sw * min(max(1.0, scale), dh / sh * 1.08)))
    if dw < sw * .38:
        raise ValueError(("Label too wide", label))

    def spans(n, d):
        return [[(j, min((i + 1) * n, (j + 1) * d) - max(i * n, j * d))
                 for j in range(i * n // d, ((i + 1) * n + d - 1) // d)] for i in range(d)]
    xs, ys = spans(sw, dw), spans(sh, dh)
    return [[min(1, sum(lines[j][i] * a * b for i, a in xx for j, b in yy) / (sw * sh * 12))
             for xx in xs] for yy in ys]


class Sheet:
    """A 4-bit TIM2 image with 16 colors."""
    def __init__(self, data):
        head = 128 if data[5] else 16
        total, clut, size, header, count, _, mips, ct, fmt, self.w, self.h = struct.unpack_from("<IIIHH4BHH", data, head)
        if data[:4] != b"TIM2" or head + total != len(data) or (fmt, ct, mips, count) != (4, 3, 1, 16):
            raise ValueError("Unexpected label sheet")
        self.data, self.start = data, head + header
        self.end = self.start + size
        self.pixels = bytearray(v for x in data[self.start:self.end] for v in (x & 15, x >> 4))
        self.colors = [tuple(data[self.end + 4 * k:self.end + 4 * k + 4]) for k in range(16)]
        self.changed = set()

    def nearest(self, color):
        return min(range(16), key=lambda j: sum((a - b) ** 2 for a, b in zip(self.colors[j], color)))

    def put(self, alphabet, label, x, y, w, h, limit, center=False):
        if x + w > self.w or y + h > self.h:
            raise ValueError(("Label outside its sheet", label))
        cover = typeset(alphabet, label, limit - 2, h - 3) if label else []
        dh, dw = len(cover), len(cover[0]) if cover else 0
        dx, dy = (w - dw) // 2 if center else 1, (h - dh) // 2

        def alpha(u, v):
            return cover[v][u] if 0 <= u < dw and 0 <= v < dh else 0
        for v in range(h):
            for u in range(w):
                k = (y + v) * self.w + x + u
                if k in self.changed:
                    raise ValueError(("Labels overlap", label))
                self.changed.add(k)
                a, b = u - dx, v - dy
                t = alpha(a, b)
                glow = max(alpha(a - 1, b), alpha(a + 1, b), alpha(a, b - 1), alpha(a, b + 1))
                value = 15                        # transparent
                if t or glow:
                    t, glow = round(t * 6) / 6, round(glow * 3) / 3
                    face, edge = (225, 254, 255, 128), (52, 153, 254, 128)
                    base = self.colors[15] if self.colors[15][3] else (*edge[:3], 0)
                    value = self.nearest(tuple(round(f * t + (e * glow + c * (1 - glow)) * (1 - t))
                                               for f, e, c in zip(face, edge, base)))
                self.pixels[k] = value

    def encode(self):
        px = self.pixels
        return self.data[:self.start] + bytes(a | b << 4 for a, b in zip(px[::2], px[1::2])) + self.data[self.end:]


def prompt(member, data, alphabet, labels):
    sheet = Sheet(data)
    for j, text in enumerate(labels["buttons"][:PROMPTS[member]]):
        span = 91
        if j == 20 and member in WIDE_SWITCH:
            text, span = labels["unit"], 182
        if j == 21 and member == 1838:
            text = labels["animals"]
        if text is None or j == 23 and member == 12176:   # empty in the original
            continue
        # Room before the next icon in the tightest layout that uses each cell.
        limit = (36, 36, 36, 39)[j] if j < 4 else 41 if j in (15, 19, 24, 25, 26, 28) or j >= 30 else 85
        sheet.put(alphabet, text, j % 2 * 91, j // 2 * 19, span, 19, limit)
    return sheet.encode()


def title(data, alphabet, labels):
    """TITLE.DBX places every rectangle as its own sprite, so Hero and (Player) stack."""
    sheet = Sheet(data)
    for j, text in enumerate(labels["story"]):
        x, y, w = j % 4 * 98, j // 4 * 18, 98
        if j == 6:
            x, w = 198, 90
        sheet.put(alphabet, text, x, y, w, 18, w - 8, center=True)
    for x, y, w in ((392, 0, 8), (196, 18, 2), (288, 18, 6), (392, 18, 8), (294, 36, 106)):
        sheet.put(alphabet, "", x, y, w, 18, w)
    return sheet.encode()


def members(read, sheet, widths):
    labels = json.loads(LABELS.read_bytes())
    alphabet = glyphs(sheet, widths)
    result = {i: prompt(i, read(i), alphabet, labels) for i in PROMPTS}
    result[TITLE] = title(read(TITLE), alphabet, labels)
    return result
