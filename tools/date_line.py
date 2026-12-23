"""English calendar text in the free-roam overlay, as in White Chapter.

Two routines join year, month, day, weekday and weather: the title card of each
day and the status and report date. "2000/3/1, Wed. (Clear)" keeps their order.
"""
import struct

BASE = 0x478d00
# Month and day suffixes share a string with Monday and Sunday, so their loads
# (addiu a1) move to separate punctuation. The digits use the original half-width
# formatter 0x1a76a0 in place of its full-width twin 0x1a7610.
WIDE, NARROW = 0x0c000000 | 0x1a7610 >> 2, 0x0c000000 | 0x1a76a0 >> 2
DAYS = ("月", "火", "水", "木", "金", "土", "日")
NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
SLOTS = {
    **{0xc34d0 + 8 * i: (8, jp, en) for i, (jp, en) in enumerate(zip(DAYS, NAMES))},
    0xc3510: (8, "年", "/"), 0xc3518: (8, "日\u3000", ", "), 0xc3520: (8, "曜日", "."),
    0xc3528: (16, "（晴れ）", " (Clear)"), 0xc3538: (16, "（曇り）", " (Cloudy)"),
    0xc3548: (8, "（雪）", " (Snow)"), 0xc3550: (16, "（雨）", " (Rain)"),
    **{0xc75f8 + 8 * i: (8, jp, en) for i, (jp, en) in enumerate(zip(DAYS, NAMES))},
    0xc7630: (8, "晴れ", "Clear"), 0xc7638: (8, "曇り", "Cloudy"),
    0xc7640: (8, "雪", "Snow"), 0xc7648: (8, "雨", "Rain"),
    0xc7650: (8, "年", "/"), 0xc7658: (8, "曜日", "."),
    0xc7660: (8, "（", " ("), 0xc7668: (8, "）", ")"),
}
# Load address: (string it used, string it uses now).
LOADS = {0x4c1e10: (0xc34d0, 0xc3510), 0x52d2d0: (0xc75f8, 0xc7650), 0x52d330: (0xc7628, 0xc7654)}
# Each routine's three number calls lie in this range.
NUMBERS = ((0x4c1dc0, 0x4c1e30), (0x52d240, 0x52d340))


def patch(overlay):
    out = bytearray(overlay)
    for at, (size, jp, en) in SLOTS.items():
        old, new = jp.encode("cp932"), en.encode("ascii")
        if out[at:at + size] != old.ljust(size, b"\0") or len(new) >= size:
            raise ValueError(f"Unexpected date text at {at:x}")
        out[at:at + size] = new.ljust(size, b"\0")
    out[0xc7654:0xc7657] = b", \0"               # spare half of the "/" slot
    for pc, (old, new) in LOADS.items():
        want = 0x24a50000 | (BASE + old & 0xffff)
        if struct.unpack_from("<I", out, pc - BASE)[0] != want:
            raise ValueError(f"Unexpected date code at {pc:x}")
        struct.pack_into("<I", out, pc - BASE, 0x24a50000 | (BASE + new & 0xffff))
    for lo, hi in NUMBERS:
        calls = [pc for pc in range(lo, hi, 4) if struct.unpack_from("<I", out, pc - BASE)[0] == WIDE]
        if len(calls) != 3:
            raise ValueError(f"Unexpected date numbers after {lo:x}")
        for pc in calls:
            struct.pack_into("<I", out, pc - BASE, NARROW)
    return bytes(out)
