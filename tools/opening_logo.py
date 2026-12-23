"""English chapter name and subtitle on the logo in the prologue.

The logo is picture 4 of D01-K4_2.TUFF (12119), 472x320 with a linear 256-colour
palette. Only the pixels under the two Japanese captions change."""
import hashlib
import struct

MEMBER, PICTURE = 12119, 4
SHA1 = "a7fd620fed596b2da315f0a888bbda0e85b868c5"
AREAS = ((207, 0, 251, 116), (159, 283, 312, 313))      # the Japanese captions
LABELS = (("Green", 229, 32, 100, 25), ("Chapter", 229, 60, 100, 25),
          ("The Wolf and His Boy", 240, 298, 176, 22))
INK, GLOW = (32, 104, 56), (226, 232, 206)


def picture(data):
    """Offset of the logo's pixels, and its size."""
    table, = struct.unpack_from("<I", data, 48)
    start, = struct.unpack_from("<I", data, table+4+20*PICTURE+8)
    w, h, _, kind, count = struct.unpack_from("<5I", data, start+16)
    if (w, h, kind, count) != (472, 320, 13, 256):
        raise ValueError("Unexpected logo picture")
    return start+44, w, h


def translated(data, sheet, widths):
    from kerning import glyphs
    from ui_labels import typeset
    if hashlib.sha1(data).hexdigest() != SHA1:
        raise ValueError("Unexpected prologue pictures")
    out, (p, w, h) = bytearray(data), picture(data)
    colors = list(struct.iter_unpack("4B", data[p+w*h+4:p+w*h+4+1024]))
    cache = {}

    def nearest(color):
        """Closest palette entry as drawn, so a clear pixel's colour does not matter."""
        def look(c):
            return (*(v*c[3]/128 for v in c[:3]), 2*c[3])
        key = tuple(round(v) for v in color)
        if key not in cache:
            want = look(key)
            cache[key] = min(range(256), key=lambda j: sum((a-b)**2 for a, b in zip(look(colors[j]), want)))
        return cache[key]
    for x0, y0, x1, y1 in AREAS:
        for y in range(y0, y1):
            out[p+y*w+x0:p+y*w+x1] = bytes([nearest((0, 0, 0, 0))])*(x1-x0)
    alphabet = glyphs(sheet, widths)
    for label, cx, cy, width, height in LABELS:
        cover = typeset(alphabet, label, width, height, 1.1)
        dh, dw = len(cover), len(cover[0])
        x0, y0 = cx-dw//2, cy-dh//2

        def ink(u, v):
            return cover[v][u] if 0 <= u < dw and 0 <= v < dh else 0
        for v in range(-4, dh+4):
            for u in range(-4, dw+4):
                halo = max(ink(u+a, v+b)*max(0, 1.25-(a*a+b*b)**.5/4)
                           for a in range(-3, 4) for b in range(-3, 4))
                if halo <= .05:
                    continue
                t = ink(u, v)
                color = [g+(i-g)*t for g, i in zip(GLOW, INK)]
                out[p+(y0+v)*w+x0+u] = nearest((*color, 128*min(1, halo)))
    return bytes(out)
