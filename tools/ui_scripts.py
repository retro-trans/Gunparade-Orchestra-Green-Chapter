"""English menus, prompts and messages in the compiled script banks.

CSNNAQA, CSNPAQA and CSPCAQA (11142, 11143, 11145) hold the school day's event
scripts. A bank is a table of offsets followed by programs. A program is a token
count and its tokens in prefix order: opcode, flags, 16-bit argument count, then
either an inline string or, with flag 0x80, a reference to an earlier token's
string. The top four bits of the argument extend the reference to 20 bits.

The same Japanese word is often both a label on screen and a key the script looks
things up by, sharing one string. So edits are per token: a token that keeps its
Japanese next to an edited one gets its own copy of the string.

work/translation/en/ui_scripts.en.json gives, for each program, the SHA-1 of the
program it was written for (after this project's other script edits) and the English
for each token. Menu labels and the comparisons that test them change together.
"""
import hashlib
import json
import struct
from pathlib import Path

EDITS = Path("work/translation/en/ui_scripts.en.json")
MEMBERS = (11142, 11143, 11145)
SYMBOLS = "○△□×●▲■★→⊃①②％"          # full-width characters the English may use


def split(bank):
    """The offset table's programs; None for an empty slot."""
    first = min(o for o in struct.unpack_from("<64I", bank) if o)
    table = struct.unpack_from(f"<{first//4}I", bank)
    ends = sorted({o for o in table if o} | {len(bank)})
    return [bank[o:ends[ends.index(o)+1]] if o else None for o in table]


def join(programs):
    out, table = bytearray(4*len(programs)), []
    for p in programs:
        table.append(len(out) if p else 0)
        out += p or b""
    struct.pack_into(f"<{len(table)}I", out, 0, *table)
    return bytes(out)


def parse(program):
    """[(opcode, flags, argument count, defining token, value)]"""
    count, = struct.unpack_from("<I", program)
    at, seen, out = 4, {}, []
    for i in range(count):
        opcode, flags, arg = struct.unpack_from("<BBH", program, at)
        if flags & 0x80:
            ref = struct.unpack_from("<H", program, at+4)[0] | (arg >> 12) << 16
            source, value = seen[ref]
            arg &= 0xfff
            at += 6
        else:
            end = program.index(b"\0", at+4)
            source, value = i, program[at+4:end]
            seen[at+4] = i, value
            at = end+1
        out.append((opcode, flags, arg, source, value))
    return out, program[at:]


def encode(tokens, edits, tail=b""):
    """`edits` maps token numbers to new values. References follow the values."""
    out, where = bytearray(struct.pack("<I", len(tokens))), {}
    for i, (opcode, flags, arg, source, value) in enumerate(tokens):
        value = edits.get(i, value)
        group = source, value
        if flags & 0x80 and group in where and where[group] < 0x100000:
            ref = where[group]
            out += struct.pack("<BBHH", opcode, flags, arg | (ref >> 16) << 12, ref & 0xffff)
            continue
        if b"\0" in value:
            raise ValueError("NUL in a string")
        where.setdefault(group, len(out)+4)
        out += struct.pack("<BBH", opcode, flags & 0x7f, arg)+value+b"\0"
    return bytes(out)+tail


def translated(member, bank):
    rows = json.loads(EDITS.read_bytes())[str(member)]
    programs = split(bank)
    if join(programs) != bank:
        raise ValueError(f"{member}: unexpected bank layout")
    for key, row in rows.items():
        old = programs[int(key)]
        if hashlib.sha1(old).hexdigest() != row["sha1"]:
            raise ValueError(f"{member}.{key}: not the program the edits were made for")
        tokens, tail = parse(old)
        if encode(tokens, {}, tail) != old:
            raise ValueError(f"{member}.{key}: does not re-encode")
        edits = {}
        for i, text in row["text"].items():
            if not all(c.isascii() or c in SYMBOLS for c in text):
                raise ValueError((member, key, i, text))
            edits[int(i)] = text.encode("cp932")
            if not tokens[int(i)][4]:
                raise ValueError(f"{member}.{key}.{i}: no string to replace")
        new = encode(tokens, edits, tail)
        got = parse(new)[0]
        if ([(a, b & 0x7f, c) for a, b, c, _, _ in got] != [(a, b & 0x7f, c) for a, b, c, _, _ in tokens]
                or [t[4] for t in got] != [edits.get(i, t[4]) for i, t in enumerate(tokens)]):
            raise ValueError(f"{member}.{key}: round trip")
        programs[int(key)] = new
    return join(programs)
