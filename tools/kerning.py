"""Pair kerning for the 24-pixel menu text box, ported from White Chapter.

White Chapter (../Gunparade Orchestra 1 Shiro no Sou/tools/kerning.py) measures
the gap between two letters from their outlines and moves the second one by -3 to
+2 pixels. Both games use the same ASCII sheets, so the table is the same.

Code and table sit in the empty tails of 71 static 64-byte texture names
(stride 68). Each name keeps its terminator and the cell size after it.
"""
from math import exp, log
import string
import struct

BASE = 0xfff00
NAMES, ROWS, STRIDE = 0x3b9670, 71, 68
HOOK = NAMES + 16                       # rows 0-2: code
TABLE = NAMES + 13 * STRIDE + 34        # rows 13-70: one row of pairs per letter
NEXT = 0x2178d8                         # menu text loop: next character


def glyphs(sheet, widths):
    """The 24-pixel ASCII glyphs as rows of 0-15, cut to their advance."""
    result = {}
    for n, width in enumerate(widths):
        p = 64 + n // 16 * 24 * 96 + n % 16 * 6
        result[chr(n + 32)] = [[(sheet[p + 96 * y + x // 2] >> (4 * (x % 2))) & 15
                                for x in range(width)] for y in range(24)]
    return result


def pairs(alphabet):
    """Signed shifts for A-z by A-z, 64 bytes per first letter."""
    letters = [c for c in alphabet if c in string.ascii_letters]

    def edge(rows):
        result = []
        for row in rows[8:21]:
            covered = total = 0.0
            for v in row:
                covered += v / 15
                total += max(0.0, 1 - covered)
            result.append(total)
        return result
    left = {c: edge(alphabet[c]) for c in letters}
    right = {c: edge([row[::-1] for row in alphabet[c]]) for c in letters}
    table = bytearray(58 * 64)
    for a in letters:
        for b in letters:
            near = [exp(-(x + y) / 1.5) for x, y in zip(right[a], left[b])]
            gap = -1.5 * log(sum(near) / len(near))
            k = -1 if a + b == "ot" else max(-3, min(2, round(3.25 - gap)))
            # Never let two strokes overlap.
            while k < 0 and any(p > 3 and q > 3 for r, s in zip(alphabet[a], alphabet[b])
                                for p, q in zip(r[k - 1:], s[:1 - k])):
                k += 1
            table[(ord(a) - 65) * 64 + ord(b) - 65] = k & 255
    return bytes(table)


def shift(table, text):
    """Total kerning of a line, in pixels."""
    at = lambda c: ord(c) - 65
    return sum(struct.unpack_from("b", table, at(a) * 64 + at(b))[0]
               for a, b in zip(text, text[1:]) if 0 <= at(a) < 58 and 0 <= at(b) < 58)


def install(elf, sheet, widths):
    def jump(to):
        return 0x08000000 | to >> 2
    # In the loop s1 = this character, s0 = the next, s4 = X, 0x40(s5) = font size.
    done = HOOK + 2 * STRIDE + 24

    def skip(n):
        return (done - HOOK - 4 * n - 4) // 4
    blocks = [
        [0x8ea40040, 0x24030018,                 # only the 24-pixel font
         0x14830000 | skip(2), 0x2624ffbf,       # a0 = this - 'A'
         0x2c83003a, 0x10600000 | skip(5), 0x2603ffbf,   # v1 = next - 'A'
         0x2c62003a, 0x10400000 | skip(8), 0, jump(HOOK + STRIDE), 0],
        [0x00041080, 0x00042180, 0x00822021, 0x00031042,  # a0 = a0*68 + v1/2
         0x00822021, 0x3c020000 | (TABLE + 0x8000) >> 16, 0x00822021,
         0x90840000 | TABLE & 65535, 0x30630001, jump(HOOK + 2 * STRIDE), 0x00031880],
        [0x00642006, 0x3084000f, 0x2484fffc, 0x0284a021,  # s4 += nibble - 4
         0, 0, jump(NEXT), 0]]
    parts = {HOOK + STRIDE * j: struct.pack(f"<{len(b)}I", *b) for j, b in enumerate(blocks)}
    table = pairs(glyphs(sheet, widths))
    for j in range(58):
        row = struct.unpack_from("58b", table, j * 64)
        parts[TABLE + STRIDE * j] = bytes(a + 4 | (b + 4) << 4 for a, b in zip(row[::2], row[1::2]))
    for at, data in parts.items():
        p = at - BASE
        if any(elf[p - 1:p + len(data)]):
            raise ValueError(f"Occupied kerning space at {at:x}")
        elf[p:p + len(data)] = data
    return parts
