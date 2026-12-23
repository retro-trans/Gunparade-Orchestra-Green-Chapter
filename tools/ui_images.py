"""English versions of the UI pictures this game shares with White Chapter.

Both games carry many of the same TIM2 pictures, byte for byte. White Chapter's
translation already redrew their labels, at the same size and with the same
palette. work/translation/en/ui_images.bin holds only the bytes that differ, keyed
by the SHA-256 of the original picture, so nothing is applied unless the picture
is exactly the one that was redrawn. A picture can sit in a file of its own or
uncompressed inside a pack; every copy is replaced.

work/ui/ui_images.json lists the members and the offset of each picture.
"""
import hashlib
import json
import struct
import zlib
from pathlib import Path

STORE = Path("work/translation/en/ui_images.bin")
LIST = Path("work/ui/ui_images.json")


def pictures(data):
    """(start, end) of every TIM2 file in `data`."""
    p = data.find(b"TIM2")
    while p >= 0:
        count, = struct.unpack_from("<H", data, p+6)
        q = p+(128 if data[p+5] else 16)
        good = 0 < count < 20
        for _ in range(count if good else 0):
            size = struct.unpack_from("<I", data, q)[0] if q+48 <= len(data) else 0
            q += size
            if size < 48 or q > len(data):
                good = False
                break
        if good:
            yield p, q
        p = data.find(b"TIM2", q if good else p+4)


def runs(old, new):
    """Changed stretches as (offset, bytes), joining ones less than 8 apart."""
    if len(old) != len(new):
        raise ValueError("Picture size changed")
    out, i, n = [], 0, len(old)
    diff = [k for k in range(n) if old[k] != new[k]]
    for k in diff:
        if out and k-out[-1][1] < 8:
            out[-1][1] = k+1
        else:
            out.append([k, k+1])
    return [(a, new[a:b]) for a, b in out]


def pack(pairs):
    body = bytearray()
    for old, new in sorted(pairs, key=lambda p: hashlib.sha256(p[0]).digest()):
        edits = runs(old, new)
        body += hashlib.sha256(old).digest()+hashlib.sha256(new).digest()+struct.pack("<I", len(edits))
        for at, data in edits:
            body += struct.pack("<II", at, len(data))+data
    return zlib.compress(bytes(body), 9)


def load():
    body, p, out = zlib.decompress(STORE.read_bytes()), 0, {}
    while p < len(body):
        old, new = body[p:p+32], body[p+32:p+64]
        count, = struct.unpack_from("<I", body, p+64)
        p += 68
        edits = []
        for _ in range(count):
            at, size = struct.unpack_from("<II", body, p)
            edits.append((at, body[p+8:p+8+size]))
            p += 8+size
        out[old] = new, edits
    return out


def replace(data, at, new, edits):
    end = next(b for a, b in pictures(data[at:]) if a == 0)
    picture = bytearray(data[at:at+end])
    for off, value in edits:
        picture[off:off+len(value)] = value
    if hashlib.sha256(picture).digest() != new:
        raise ValueError(f"Picture at {at:x} came out wrong")
    data[at:at+end] = picture


def members(read, done=()):
    """`read(i)` gives an original member. Members in `done` are drawn elsewhere."""
    store, out = load(), {}
    for key, row in json.loads(LIST.read_bytes()).items():
        i = int(key)
        if i in done:
            raise ValueError(f"{i} is drawn twice")
        data = bytearray(read(i))
        for at in row["pictures"]:
            end = next(b for a, b in pictures(data[at:]) if a == 0)
            replace(data, at, *store[hashlib.sha256(data[at:at+end]).digest()])
        out[i] = bytes(data)
    return out
