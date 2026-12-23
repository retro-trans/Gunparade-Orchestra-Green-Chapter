"""Files shared with White Chapter that need their own handling: player commands,
the illustrated story cards, the "Look" thoughts and the credits.

Command labels sit in fixed 32-byte fields. The script tag after each label is what
the game runs, so the label itself is only shown."""
import hashlib
import json
import re
import struct
import zlib
from pathlib import Path

TEXT = Path("work/translation/en")
COMMANDS = {11144: 484, 11147: 5}
THOUGHTS, CREDITS = 11157, 12054
CARDS = (12121, 12125, 12127, 12129, 12131, 12133, 12135, 12137, 12139, 12141, 12143, 12145, 12147, 12149, 12151)
KANA = re.compile("[ぁ-んァ-ヶ一-龥]")


def key(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def records(bank):
    """{offset: (script tag, label)}"""
    out = {}
    for m in re.finditer(rb"CS_\d{3}_\d{3}\0", bank):
        field = bank[m.start()-32:m.start()]
        label = field.split(b"\0")[0]
        if not label or field != label.ljust(32, b"\0"):
            raise ValueError(f"Unexpected command field at {m.start()-32:x}")
        out[m.start()-32] = m[0][:-1].decode(), label.decode("cp932")
    return out


def commands(member, bank):
    names = json.loads((TEXT/"commands.en.json").read_bytes())[str(member)]
    found = records(bank)
    if len(found) != COMMANDS[member]:
        raise ValueError(f"{member}: {len(found)} commands")
    out = bytearray(bank)
    for at, (tag, label) in found.items():
        new = names[key(f"{tag}|{label}")].encode("ascii")
        if not 0 < len(new) < 32:
            raise ValueError((tag, new))
        out[at:at+32] = new.ljust(32, b"\0")
    return bytes(out)


def cards(data):
    body, p = zlib.decompress((TEXT/"story_cards.bin").read_bytes()), 0
    digest = hashlib.sha256(data).digest()
    while p < len(body):
        old, new = body[p:p+32], body[p+32:p+64]
        count, = struct.unpack_from("<I", body, p+64)
        p += 68
        out = bytearray(data)
        for _ in range(count):
            at, size = struct.unpack_from("<II", body, p)
            if old == digest:
                out[at:at+size] = body[p+8:p+8+size]
            p += 8+size
        if old == digest:
            if hashlib.sha256(out).digest() != new or len(out) != len(data):
                raise ValueError("Story card came out wrong")
            return bytes(out)
    raise ValueError("Unknown story card file")


def lines(data, change):
    """Change text lines in place, keeping line endings and everything unlisted."""
    text = data.decode("cp932")
    return "".join(change(line) for line in text.splitlines(True)).encode("cp932")


def credits_roll(data):
    names = json.loads((TEXT/"credits.en.json").read_bytes())["credits"]
    def change(line):
        body = line.rstrip("\r\n")
        return names[key(body.strip())]+line[len(body):] if KANA.search(body) else line
    return lines(data, change)


def thoughts(data):
    names = json.loads((TEXT/"credits.en.json").read_bytes())["thoughts"]
    seen = []
    def change(line):
        m = re.match(r"(\t[A-H]\t\t)(.+?)(\r?\n)$", line)
        if not m or key(m[2]) not in names:
            return line
        seen.append(key(m[2]))
        return m[1]+names[key(m[2])]+m[3]
    out = lines(data, change)
    if sorted(seen) != sorted(names):
        raise ValueError("Look thoughts not found")
    return out


def members(read):
    out = {i: commands(i, read(i)) for i in COMMANDS}
    out.update({i: cards(read(i)) for i in CARDS})
    out[THOUGHTS] = thoughts(read(THOUGHTS))
    out[CREDITS] = credits_roll(read(CREDITS))
    return out


def encode_cards(e, stored, data):
    """Pack a story card file, keeping every block of the original.

    Pictures that do not compress are stored raw: a positive size, an 8-byte header
    and at most 65528 bytes. The block boundaries are kept, and a block is packed
    again only if its captions changed. The file never outgrows its sectors."""
    from pack import compact, compress
    out, p, q = bytearray(stored), 0, 0
    for i in range(e.blocks):
        span, size = struct.unpack_from("<iI", stored, p)
        block = data[q:q+size]
        if len(block) != size or not span or span % 2048:
            raise ValueError((e.name, i, span, size))
        if span > 0:
            if size+8 > span:
                raise ValueError((e.name, i, "raw block"))
            out[p+8:p+8+size] = block
        elif block != unpacked(stored, p):
            room = -span-16
            packed = compress(block)
            if len(packed) > room:
                packed = compact(block)
            if len(packed) > room:
                raise ValueError((e.name, i, len(packed), room))
            struct.pack_into("<I", out, p+12, len(packed))
            out[p+16:p-span] = bytes(packed).ljust(room, b"\0")
        p += abs(span)
        q += size
    if p != e.stored or q != len(data) or len(out) != e.stored:
        raise ValueError((e.name, "layout"))
    return bytes(out)


def unpacked(stored, p):
    from disc import decompress
    packed, = struct.unpack_from("<I", stored, p+12)
    return bytes(decompress(stored[p+16:p+16+packed]))
