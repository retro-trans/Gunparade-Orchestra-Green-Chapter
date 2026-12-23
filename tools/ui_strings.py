"""English for display text in the main program and the two overlays.

work/translation/en/ui_strings.en.json maps file offsets to English, by file:
"ee" the main program, "free" OVL_FREE.BIN, "battle" OVL_BTL.BIN. work/ui/
ui_strings.json holds a hash of each original string, checked before writing.

Text that fits its original slot is replaced there. Longer text is moved: the
slots of all such strings, and the ends of shortened slots, are pooled and
refilled, and the pointers to them are updated. Only strings reached solely through pointer tables can move. A string
loaded by code keeps its slot. Strings the game also uses as lookup keys are not
listed; their English is drawn by the label tables.
"""
import hashlib
import json
import struct
from pathlib import Path

TEXT = Path("work/translation/en/ui_strings.en.json")
CHECK = Path("work/ui/ui_strings.json")
BASE = {"ee": 0xfff00, "free": 0x478d00, "battle": 0x478d00}


def digest(raw):
    return hashlib.sha1(raw).hexdigest()[:10]


def slot(data, at):
    """(string, bytes up to the next 8-byte boundary after its padding ends)"""
    end = data.index(0, at)
    limit = (end+8) & ~7
    if any(data[end:limit]):
        limit = end+1
    return bytes(data[at:end]), limit


def code_loads(data, base):
    """Addresses built by lui + addiu/ori pairs."""
    words = struct.unpack(f"<{len(data)//4}I", data[:len(data)//4*4])
    found, high = set(), {}
    for i, w in enumerate(words):
        op, rs, rt, low = w >> 26, w >> 21 & 31, w >> 16 & 31, w & 0xffff
        if op == 15:
            high[rt] = i, low
        elif op in (9, 13) and rs in high and i-high[rs][0] < 24:
            found.add(((high[rs][1] << 16)+(low if op == 13 else low-0x10000*(low >> 15))) & 0xffffffff)
    return found


def patch(name, data, others=()):
    """Edit a bytearray in place. `others` are files that may also point into it.

    The two overlays share one address range and are never loaded together, so
    neither counts as an `other` for its counterpart.
    """
    base, checks = BASE[name], json.loads(CHECK.read_bytes())[name]
    moving, spare = {}, []
    for key, text in json.loads(TEXT.read_bytes())[name].items():
        at, new = int(key, 16), text.encode("cp932")
        old, limit = slot(data, at)
        if digest(old) != checks[key]:
            raise ValueError(f"{name}:{key}: unexpected text")
        if old.count(b"%")-2*old.count(b"%%") != new.count(b"%")-2*new.count(b"%%") and b"%d" in old+new:
            raise ValueError(f"{name}:{key}: formats differ")
        if at+len(new) < limit:
            data[at:limit] = new.ljust(limit-at, b"\0")
            spare.append([at+len(new)//4*4+4, limit])
        else:
            moving[at] = new, limit
    if not moving:
        return {}
    wanted = {base+at: [] for at in moving}
    for i, (w,) in enumerate(struct.iter_unpack("<I", bytes(data[:len(data)//4*4]))):
        if w in wanted:
            wanted[w].append(4*i)
    loads = code_loads(bytes(data), base)
    for other in others:
        loads |= code_loads(bytes(other), 0) | {w for w, in struct.iter_unpack("<I", bytes(other[:len(other)//4*4])) if w in wanted}
    stuck = [hex(a-base) for a, refs in wanted.items() if a in loads or not refs]
    if stuck:
        raise ValueError(f"{name}: too long and not movable: {stuck}")
    # Join neighbouring slots, then fill the largest text into the tightest gap.
    gaps = []
    for at in sorted(moving):
        if gaps and gaps[-1][1] == at:
            gaps[-1][1] = moving[at][1]
        else:
            gaps.append([at, moving[at][1]])
    for a, b in gaps:
        data[a:b] = bytes(b-a)
    gaps += [g for g in spare if g[1]-g[0] >= 4]
    for at, (new, _) in sorted(moving.items(), key=lambda m: -len(m[1][0])):
        size = len(new)//4*4+4
        fit = [g for g in gaps if g[1]-g[0] >= size]
        if not fit:
            raise ValueError(f"{name}: no room for {new}")
        gap = min(fit, key=lambda g: g[1]-g[0])
        for ref in wanted[base+at]:
            struct.pack_into("<I", data, ref, base+gap[0])
        data[gap[0]:gap[0]+len(new)] = new
        moving[at] = new, gap[0]
        gap[0] += size
    return {at: to for at, (_, to) in moving.items()}
