"""Show English names where the game fills a character's name into text.

The game keeps each character's Japanese full name ("family<full-width space>given")
and uses it as a key in scripts, battle data and the program, so the name itself
cannot change (an English name in CHR000-002 crashed a new game). Instead, a
routine runs where a text expander hands back its finished line. It copies the
line as before, then swaps every known Japanese full name in it for the English
one. Lines with no name are left alone.

Battle messages fill their tags (<fullname> and the rest) through one setter in
the main program, 0x2ccc20(message, value, tag), which keeps the value pointer.
A routine runs at its start: a value that is exactly a known full name
is swapped for a pointer to the English name in the table, which stays put.

Scenario scripts fill dialogue tokens with set_txtchg(token, value). That call
(SITE) already goes to the menu substitution routine, which ends in the original
setter. A routine now runs first: a value that is exactly a known full name is
replaced by a read-only descriptor of the English name, then the substitution
routine runs as before. The setter copies the text, so nothing else changes.

The speaker's name box is sized at 9 px per byte of the name it is given, in
0x1c8ab0(window, text, side). It was given the Japanese name, so a longer English
name ran past the box. A routine at its first comparison (BOX_HOOK) swaps a known
full name for the English one before anything is measured or drawn.

Unit Setup draws names and gear in text boxes of its own class. A routine at
HANGAR_HOOK looks the text up in the item table, then in the label tables.

Space: the routine and the name table go where developer log messages were.
Those messages are only ever the format of the debug print at 0x133418, which a
retail console never shows. Each reused run keeps its first byte as an empty
string, and every print that used a message in the run now prints that instead.

Run it to see the layout: python tools/name_display.py
"""
import json
import re
import struct
from pathlib import Path

ELF_BASE = 0xfff00
PRINTF = 0x133418
COPY = 0x108210       # string copy constructor (dst, src)
ASSIGN = 0x1074c0     # dst = C string; replaces all of dst with a copy of the text
# Where expanders hand back a finished line: jal COPY (dst, finished line).
HOOKS = {
    0x24ff54: "cutscene tags such as [主人公]",
}
# The battle tag setter's "move s1, a1" (s1 keeps the value) becomes jal PICK.
TAG_HOOK, TAG_WORD = 0x2ccc38, 0x00a0882d
# set_txtchg's call, which tools/substitutions.py points at its own routine.
SITE = 0x1e8a60
# The speaker box compares its text (kept in s0) with a "no name" label first.
BOX_HOOK, STRCMP = 0x1c8ae0, 0x134410
# Where a window element takes its text: jal SET_TEXT (element, string object, flags).
LABEL_HOOK, SET_TEXT = 0x212c4c, 0x223330
# Unit Setup's text boxes (hangar::CTextBox) take theirs here, with the same arguments.
HANGAR_HOOK, HANGAR_TEXT = 0x3750ec, 0x267db0
# The free-roam overlay joins its morning messages (pay, promotions, deliveries) from
# pieces. These calls add a string object: an item, a name, a class or a grade. The calls
# that only add numbers are left alone.
OVERLAY_BASE, JOIN_TEXT = 0x478d00, 0x4820d0
JOIN_SITES = (0x4c268c, 0x4c281c, 0x4c283c, 0x4c2a04, 0x4c2afc, 0x4c2ca0, 0x4c2cc0, 0x4c2ce0,
              0x4c2d1c, 0x4c2da0, 0x4c2f24, 0x4c2fec, 0x4c30b4, 0x4c3120)
# The room name in the corner is placed by its length: s0 = the name (string object),
# s1+0x3c = its length in 24-pixel cells, written just before this call.
ROOM_HOOK, MAKE_STRING = 0x203028, 0x13b0d0
TEMP = 0x20            # the caller's dead sp+0x20 temporary, as substitutions.py uses
CHR = (10263, 10264, 10265)
FRAME = 0x480
BUFFER = 0x40          # sp+0x40, 960 bytes before the limit check
LIMIT = 0x400


def words(elf, a):
    return struct.unpack_from("<I", elf, a - ELF_BASE)[0]


def log_runs(elf, avoid=()):
    """Runs of developer log messages: [(start, end, [message addresses])]."""
    refs = {}
    for a in range(0x100000, 0x380000, 4):
        w = words(elf, a)
        if w >> 26 != 9:
            continue
        rs, rt, lo = (w >> 21) & 31, (w >> 16) & 31, w & 0xffff
        lo -= 0x10000 if lo & 0x8000 else 0
        for j in range(1, 10):
            v = words(elf, a - 4 * j)
            if v >> 26 == 15 and (v >> 16) & 31 == rs:
                t = ((v & 0xffff) << 16) + lo
                if 0x380000 <= t < 0x3c4000:
                    refs.setdefault(t, []).append((a, rt))
                break
    call = 0x0c000000 | (PRINTF >> 2)
    def log_only(t):
        return all(rt == 4 and any(words(elf, a + 4 * k) == call for k in (-1, 0, 1, 2))
                   for a, rt in refs[t])
    runs, cur = [], None
    for t in sorted(t for t in refs if log_only(t)):
        end = (elf.index(0, t - ELF_BASE) + ELF_BASE + 1 + 7) & ~7
        if cur and t == cur[1]:
            cur[1] = end
            cur[2].append(t)
        else:
            if cur:
                runs.append(cur)
            cur = [t, end, [t]]
    runs.append(cur)
    good = []
    for start, end, msgs in runs:
        if any(x in refs and x not in msgs for x in range(start, end)):
            continue
        if (start + 0x8000) >> 16 != (end + 0x8000) >> 16:
            continue
        if any(start < b and a < end for a, b in avoid):
            continue
        good.append((start, end, msgs, [r for m in msgs for r in refs[m]]))
    return sorted(good, key=lambda r: r[0] - r[1])


def table():
    """(Japanese, English) for every character's full name as written in CHR,
    then the unnamed speakers that scripts put in the name box."""
    from extract import entries
    catalog = entries()
    cast = {c["jp"]: c["en"] for c in json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]}
    extra = {"ハードボイルドペンギン": "Hard-Boiled Penguin",
             "スキピオ・ヌマ・ブフリコラ": "Scipio Numa Bufricola"}
    pairs = []
    for m in CHR:
        text = catalog[m].path.read_bytes().decode("cp932")
        for jp in re.findall(r"(?m)^\tname\t+([^\t\r\n]+)", text):
            en = extra.get(jp) or cast[jp.replace("\u3000", "")]
            pairs.append((jp.encode("cp932"), en.encode("ascii")))
    speakers = json.loads(Path("work/glossary/speakers.json").read_bytes())
    pairs += [(jp.encode("cp932"), en.encode("ascii")) for jp, en in speakers.items()]
    # Longest first, so a name that starts like another can't be cut short.
    pairs.sort(key=lambda p: -len(p[0]))
    if len(pairs) != 69 + len(speakers):
        raise ValueError("Unexpected character count")
    return pairs


def labels():
    """(Japanese, English) for whole labels the status screen and map corner draw.
    Kept apart from table(): single characters here must never touch dialogue."""
    status = json.loads(Path("work/glossary/status_labels.json").read_bytes())
    words_ = {}
    for group in ("sex", "class", "grade"):
        words_.update(status[group])
    stage = json.loads(Path("work/glossary/stage_labels.json").read_bytes())
    words_.update(stage)
    # Protect full names against shorter matches in the joined-label scanner.
    for raw, en in table():
        name = raw.decode("cp932")
        if any(name.startswith(key) and name != key for key in stage if len(key)>1):
            words_[name] = en.decode()
    for jp, en in json.loads(Path("work/glossary/map_signs.json").read_bytes()).items():
        if words_.setdefault(jp, en) != en:
            raise ValueError(f"Two names for {jp}")
    # Single characters first (whole-label matches only), then the longest first, so
    # `label_scan` can start past the single ones and never stops at a shorter word.
    order = sorted(words_.items(), key=lambda w: (len(w[0]) > 1, -len(w[0])))
    return [(jp.encode("cp932"), en.encode("ascii")) for jp, en in order]


# --- a small MIPS assembler for the routine --------------------------------
R = {n: i for i, n in enumerate("zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra".split())}


class Asm:
    """Just enough MIPS for these routines. Every branch gets a nop delay slot."""
    def __init__(self):
        self.code, self.labels, self.fixups = [], {}, []
    def i(self, op, rs, rt, imm):
        self.code.append((op << 26) | (R[rs] << 21) | (R[rt] << 16) | (imm & 0xffff))
    def r(self, fn, rs, rt, rd, sa=0):
        self.code.append((R[rs] << 21) | (R[rt] << 16) | (R[rd] << 11) | (sa << 6) | fn)
    def br(self, op, rs, rt, label):
        self.fixups.append((len(self.code), label))
        self.i(op, rs, rt, 0)
        self.code.append(0)
    def jal(self, target):
        self.code += [0x0c000000 | (target >> 2), 0]
    def call(self, off):
        """Call the setter that `label` kept in its frame."""
        self.lw("t9", off, "sp")
        self.code += [(R["t9"] << 21) | (R["ra"] << 11) | 9, 0]
    def label(self, name):
        self.labels[name] = len(self.code)
    def addiu(self, rt, rs, imm): self.i(9, rs, rt, imm)
    def lbu(self, rt, off, rs): self.i(0x24, rs, rt, off)
    def lw(self, rt, off, rs): self.i(0x23, rs, rt, off)
    def sb(self, rt, off, rs): self.i(0x28, rs, rt, off)
    def sd(self, rt, off, rs): self.i(0x3f, rs, rt, off)
    def ld(self, rt, off, rs): self.i(0x37, rs, rt, off)
    def andi(self, rt, rs, imm): self.i(0x0c, rs, rt, imm)
    def sltiu(self, rt, rs, imm): self.i(0x0b, rs, rt, imm)
    def lui(self, rt, imm): self.i(0x0f, "zero", rt, imm)
    def addu(self, rd, rs, rt): self.r(0x21, rs, rt, rd)
    def subu(self, rd, rs, rt): self.r(0x23, rs, rt, rd)
    def sltu(self, rd, rs, rt): self.r(0x2b, rs, rt, rd)
    def orr(self, rd, rs, rt): self.r(0x25, rs, rt, rd)
    def sll(self, rd, rt, sa): self.r(0x00, "zero", rt, rd, sa)
    def srl(self, rd, rt, sa): self.r(0x02, "zero", rt, rd, sa)
    def move(self, rd, rs): self.addu(rd, rs, "zero")
    def beq(self, a, b, l): self.br(4, a, b, l)
    def bne(self, a, b, l): self.br(5, a, b, l)
    def b(self, l): self.br(4, "zero", "zero", l)
    def jr_ra(self):
        self.code += [0x03e00008, 0]
    def bytes(self):
        for at, name in self.fixups:
            self.code[at] |= (self.labels[name] - at - 1) & 0xffff
        return b"".join(struct.pack("<I", w) for w in self.code)


def load_table(s, at):
    s.lui("t3", (at + 0x8000) >> 16)
    s.addiu("t3", "t3", at & 0xffff)


def scan():
    """Leaf routine. a0 = text, a1 = its end, a2 = output, a3 = output limit, t3 = table.
    Returns v0 = end of the output (zero-terminated) if a name was swapped, else 0."""
    s = Asm()
    s.move("v1", "zero")                          # v1 = a name was swapped
    s.label("loop")
    s.sltu("t0", "a0", "a1")
    s.beq("t0", "zero", "done")
    s.sltu("t0", "a2", "a3")
    s.beq("t0", "zero", "abort")                  # too long: keep the line as it was
    s.move("t6", "t3")
    s.label("record")
    s.lbu("t7", 0, "t6")                          # key length; 0 ends, 0xff links on
    s.beq("t7", "zero", "plain")
    s.addiu("t0", "zero", 0xff)
    s.bne("t7", "t0", "compare")
    s.lbu("t0", 1, "t6")
    s.lbu("t1", 2, "t6")
    s.lbu("t2", 3, "t6")
    s.sll("t1", "t1", 8)
    s.sll("t2", "t2", 16)
    s.orr("t0", "t0", "t1")
    s.orr("t6", "t0", "t2")
    s.b("record")
    s.label("compare")
    s.lbu("t8", 1, "t6")                          # English length
    s.subu("t0", "a1", "a0")
    s.sltu("t0", "t0", "t7")
    s.bne("t0", "zero", "next")
    s.move("t9", "zero")
    s.label("byte")
    s.addu("t0", "a0", "t9")
    s.lbu("t0", 0, "t0")
    s.addu("t1", "t6", "t9")
    s.lbu("t1", 2, "t1")
    s.bne("t0", "t1", "next")
    s.addiu("t9", "t9", 1)
    s.bne("t9", "t7", "byte")
    s.addu("t1", "t6", "t7")                      # match: copy the English name
    s.move("t9", "zero")
    s.label("copy")
    s.beq("t9", "t8", "copied")
    s.addu("t0", "t1", "t9")
    s.lbu("t0", 2, "t0")
    s.addu("t2", "a2", "t9")
    s.sb("t0", 0, "t2")
    s.addiu("t9", "t9", 1)
    s.b("copy")
    s.label("copied")
    s.addu("a2", "a2", "t8")
    s.addu("a0", "a0", "t7")
    s.addiu("v1", "zero", 1)
    s.b("loop")
    s.label("next")
    s.addu("t6", "t6", "t7")
    s.addu("t6", "t6", "t8")
    s.addiu("t6", "t6", 3)                        # lengths, key, English, NUL
    s.b("record")
    s.label("plain")                              # no name here: copy one character
    s.lbu("t0", 0, "a0")
    s.sb("t0", 0, "a2")
    s.addiu("a0", "a0", 1)
    s.addiu("a2", "a2", 1)
    s.sltiu("t1", "t0", 0x81)
    s.bne("t1", "zero", "loop")
    s.sltiu("t1", "t0", 0xa0)
    s.bne("t1", "zero", "second")
    s.sltiu("t1", "t0", 0xe0)
    s.bne("t1", "zero", "loop")
    s.label("second")                             # second byte of a Japanese character
    s.sltu("t1", "a0", "a1")
    s.beq("t1", "zero", "loop")
    s.lbu("t0", 0, "a0")
    s.sb("t0", 0, "a2")
    s.addiu("a0", "a0", 1)
    s.addiu("a2", "a2", 1)
    s.b("loop")
    s.label("abort")
    s.move("v1", "zero")
    s.label("done")
    s.move("v0", "zero")
    s.beq("v1", "zero", "out")
    s.sb("zero", 0, "a2")
    s.move("v0", "a2")
    s.label("out")
    s.jr_ra()
    return s.bytes()


PICK_RECORD = 20            # pick's "record" label, past s1 and the table address


def pick(table_at):
    """Leaf routine at the battle tag setter. a1 = the tag's value (a C string).
    Sets s1 to the English name if a1 is exactly a known label or full name, else to a1.
    Keeps a0-a3: the setter reads them after the call. Keeps t3-t5 for `box`."""
    s = Asm()
    s.move("s1", "a1")
    s.beq("a1", "zero", "out")
    s.lui("t6", (table_at + 0x8000) >> 16)
    s.addiu("t6", "t6", table_at & 0xffff)
    if 4 * len(s.code) != PICK_RECORD:
        raise ValueError("PICK_RECORD is stale")
    s.label("record")
    s.lbu("t7", 0, "t6")
    s.beq("t7", "zero", "out")
    s.addiu("t0", "zero", 0xff)
    s.bne("t7", "t0", "compare")
    s.lbu("t0", 1, "t6")
    s.lbu("t1", 2, "t6")
    s.lbu("t2", 3, "t6")
    s.sll("t1", "t1", 8)
    s.sll("t2", "t2", 16)
    s.orr("t0", "t0", "t1")
    s.orr("t6", "t0", "t2")
    s.b("record")
    s.label("compare")
    s.lbu("t8", 1, "t6")
    s.move("t9", "zero")
    s.label("byte")                               # a shorter value meets its NUL here
    s.addu("t0", "a1", "t9")
    s.lbu("t0", 0, "t0")
    s.addu("t1", "t6", "t9")
    s.lbu("t1", 2, "t1")
    s.bne("t0", "t1", "next")
    s.addiu("t9", "t9", 1)
    s.bne("t9", "t7", "byte")
    s.addu("t0", "a1", "t7")                      # and a longer one must end here
    s.lbu("t0", 0, "t0")
    s.bne("t0", "zero", "next")
    s.addu("t1", "t6", "t7")
    s.addiu("s1", "t1", 2)
    s.b("out")
    s.label("next")
    s.addu("t6", "t6", "t7")
    s.addu("t6", "t6", "t8")
    s.addiu("t6", "t6", 3)
    s.b("record")
    s.label("out")
    s.jr_ra()
    return s.bytes()


def box(pick_at):
    """Runs at the speaker box's strcmp call. a0 = s0 = the name to draw.
    Sets s0 to the English name if it is known, then goes on to strcmp with the
    other registers as they were."""
    s = Asm()
    s.move("t3", "ra")
    s.move("t4", "s1")
    s.move("t5", "a1")
    s.move("a1", "a0")
    s.jal(pick_at)
    s.move("s0", "s1")
    s.move("s1", "t4")
    s.move("a1", "t5")
    s.move("ra", "t3")
    s.code += [0x08000000 | (STRCMP >> 2), 0]
    return s.bytes()


LABEL_ENTRY = 8             # past the default setter


def hangar(lookup_at, label_at, self_at, setter=HANGAR_TEXT):
    """Runs where a Unit Setup text box takes its text: a0 = box, a1 = string object,
    a2 = style. An item name is looked up in the item table (item_labels.py, which
    goes on at a3); anything else goes through `label`. The box copies the text.
    With JOIN_TEXT as the setter it serves the overlay's joined messages instead."""
    s = Asm()
    s.addiu("sp", "sp", -0x40)
    s.sd("ra", 0x30, "sp")
    s.sd("s6", 0x28, "sp")
    s.sd("a1", 0x20, "sp")
    s.sd("a2", 8, "sp")
    s.lw("t0", 0, "a1")                           # bit 0 set: length at +4, text at *(+8)
    s.andi("t1", "t0", 1)
    s.beq("t1", "zero", "short")
    s.lw("a2", 4, "a1")
    s.lw("t0", 8, "a1")
    s.b("got")
    s.label("short")
    s.andi("a2", "t0", 0xff)
    s.srl("a2", "a2", 1)
    s.addiu("t0", "a1", 1)
    s.label("got")
    s.sd("t0", 0, "sp")
    s.fixups.append((len(s.code), "back"))        # a3 = back; filled in below
    s.code += [0, 0]
    s.code += [0x08000000 | (lookup_at >> 2), 0]
    s.label("back")
    back = self_at + 4 * s.labels["back"]
    at = s.fixups.pop()[0]
    s.code[at] = 0x3c070000 | ((back + 0x8000) >> 16)
    s.code[at + 1] = 0x24e70000 | (back & 0xffff)
    s.ld("t1", 0, "sp")
    s.move("t2", "s6")
    s.ld("s6", 0x28, "sp")
    s.ld("a2", 8, "sp")
    s.beq("t0", "t1", "other")
    s.addiu("a1", "sp", 0x10)
    s.addiu("t1", "zero", 0x21)
    s.i(0x2b, "a1", "t1", 0)
    s.i(0x2b, "a1", "t2", 4)
    s.i(0x2b, "a1", "t0", 8)
    s.jal(setter)
    s.ld("ra", 0x30, "sp")
    s.code += [0x03e00008]                        # jr ra, frame popped in the delay slot
    s.addiu("sp", "sp", 0x40)
    s.label("other")
    s.ld("a1", 0x20, "sp")
    s.ld("ra", 0x30, "sp")
    s.lui("t9", (setter + 0x8000) >> 16)
    s.addiu("t9", "t9", setter & 0xffff)
    s.code += [0x08000000 | ((label_at + LABEL_ENTRY) >> 2)]    # j label
    s.addiu("sp", "sp", 0x40)
    return s.bytes()


def joined_at():
    """The same routine for the overlay's messages sits right after `hangar`."""
    import item_labels
    return item_labels.NAME_POOL + 4 * len(item_labels.program()[0]) + len(hangar(0, 0, 0))


def patch_overlay(data):
    """Send the overlay's joined pieces through the lookup. Edits a bytearray in place."""
    for site in JOIN_SITES:
        if struct.unpack_from("<I", data, site - OVERLAY_BASE)[0] != 0x0c000000 | (JOIN_TEXT >> 2):
            raise ValueError(f"Unexpected overlay call at {site:x}")
        struct.pack_into("<I", data, site - OVERLAY_BASE, 0x0c000000 | (joined_at() >> 2))


def label(labels_at, pick_at, end_at):
    """Runs where a window element takes its text. a1 = string object.
    If the whole text is a known label or full name, SET_TEXT gets a read-only
    descriptor of the English instead. SET_TEXT copies, so nothing outlives this.
    Split in two (goes on in label_end) because no free run holds it whole.
    `hangar` enters at LABEL_ENTRY with another setter in t9."""
    s = Asm()
    s.lui("t9", (SET_TEXT + 0x8000) >> 16)
    s.addiu("t9", "t9", SET_TEXT & 0xffff)
    if 4 * len(s.code) != LABEL_ENTRY:
        raise ValueError("LABEL_ENTRY is stale")
    s.addiu("sp", "sp", -0x40)
    s.i(0x2b, "sp", "t9", 0x38)                   # sw: the setter to finish with
    s.sd("ra", 0x30, "sp")
    s.sd("s1", 0x28, "sp")
    s.move("t3", "a1")
    s.lw("t0", 0, "a1")                           # bit 0 set: length at +4, text at *(+8)
    s.andi("t1", "t0", 1)
    s.beq("t1", "zero", "short")
    s.lw("a1", 8, "t3")
    s.b("got")
    s.label("short")
    s.addiu("a1", "a1", 1)
    s.label("got")
    s.lbu("t0", 0, "a1")
    s.move("s1", "a1")
    s.sltiu("t0", "t0", 0x81)
    s.bne("t0", "zero", "end")                    # not Japanese
    s.lui("t6", (labels_at + 0x8000) >> 16)
    s.addiu("t6", "t6", labels_at & 0xffff)
    s.jal(pick_at + PICK_RECORD)                  # pick's loop with this table
    s.label("end")
    s.code += [0x08000000 | (end_at >> 2), 0]     # j label_end
    return s.bytes()


def cells(length):
    """24-pixel cells for an English label, at 11.25 pixels a letter. `room` does this sum."""
    return (length * 30 + 63) >> 6


def room(labels_at, pick_at):
    """Runs before the room name is placed. If it has an English label, stores that
    label's length in cells. Goes on to MAKE_STRING with every argument unchanged."""
    s = Asm()
    s.move("t3", "ra")
    s.move("t4", "s1")
    s.move("t5", "a1")
    s.lw("t0", 0, "s0")                           # bit 0 set: text at *(+8), else at +1
    s.andi("t1", "t0", 1)
    s.addiu("a1", "s0", 1)
    s.beq("t1", "zero", "got")
    s.lw("a1", 8, "s0")
    s.label("got")
    s.move("s1", "a1")
    s.lui("t6", (labels_at + 0x8000) >> 16)
    s.addiu("t6", "t6", labels_at & 0xffff)
    s.jal(pick_at + PICK_RECORD)                  # on a match t8 is the English length
    s.beq("s1", "a1", "keep")
    s.sll("t0", "t8", 5)
    s.sll("t1", "t8", 1)
    s.subu("t0", "t0", "t1")
    s.addiu("t0", "t0", 63)
    s.srl("t0", "t0", 6)
    s.i(0x2b, "t4", "t0", 0x3c)                   # sw t0, 0x3c(t4)
    s.label("keep")
    s.move("s1", "t4")
    s.move("a1", "t5")
    s.move("ra", "t3")
    s.code += [0x08000000 | (MAKE_STRING >> 2), 0]
    return s.bytes()


def label_scan(scan_at, words_at):
    """Goes on from label_end when the text is not a label as a whole: s1 = the text,
    t3 = its string object. If it holds Japanese, swaps every known name, room, class
    and grade inside it ("<room> Map", "<name> arrived"). Uses 0x400 more stack, only then."""
    s = Asm()
    s.sd("a0", 0, "sp")
    s.sd("a2", 8, "sp")
    s.sd("t3", 0x20, "sp")
    s.move("a1", "s1")
    s.move("t1", "zero")
    s.label("find")
    s.lbu("t0", 0, "a1")
    s.beq("t0", "zero", "end")
    s.addiu("a1", "a1", 1)
    s.sltiu("t0", "t0", 0x81)
    s.bne("t0", "zero", "find")
    s.addiu("t1", "zero", 1)
    s.b("find")
    s.label("end")
    s.beq("t1", "zero", "plain")
    s.addiu("sp", "sp", -0x400)
    s.move("a0", "s1")
    s.addiu("a2", "sp", 0x10)
    s.addiu("a3", "sp", 0x3b0)                    # a name may run up to 0x40 past this
    load_table(s, words_at)
    s.jal(scan_at)
    s.ld("a0", 0x400, "sp")
    s.ld("a2", 0x408, "sp")
    s.ld("a1", 0x420, "sp")
    s.beq("v0", "zero", "set")
    s.addiu("t1", "sp", 0x10)
    s.subu("t2", "v0", "t1")
    s.addiu("a1", "sp", 0x410)
    s.addiu("t0", "zero", 0x21)
    s.i(0x2b, "a1", "t0", 0)
    s.i(0x2b, "a1", "t2", 4)
    s.i(0x2b, "a1", "t1", 8)
    s.label("set")
    s.call(0x438)
    s.addiu("sp", "sp", 0x400)
    s.b("return")
    s.label("plain")
    s.move("a1", "t3")
    s.call(0x38)
    s.label("return")
    s.ld("s1", 0x28, "sp")
    s.ld("ra", 0x30, "sp")
    s.code += [0x03e00008]                        # jr ra, frame popped in the delay slot
    s.addiu("sp", "sp", 0x40)
    return s.bytes()


def label_end(more_at):
    s = Asm()
    s.beq("s1", "a1", "keep")
    s.move("t9", "zero")
    s.label("length")
    s.addu("t0", "s1", "t9")
    s.lbu("t0", 0, "t0")
    s.beq("t0", "zero", "ready")
    s.addiu("t9", "t9", 1)
    s.b("length")
    s.label("ready")
    s.addiu("a1", "sp", 0x10)
    s.addiu("t0", "zero", 0x21)
    s.i(0x2b, "a1", "t0", 0)                      # sw t0, 0(a1)
    s.i(0x2b, "a1", "t9", 4)
    s.i(0x2b, "a1", "s1", 8)
    s.call(0x38)
    s.ld("s1", 0x28, "sp")
    s.ld("ra", 0x30, "sp")
    s.code += [0x03e00008]                        # jr ra, frame popped in the delay slot
    s.addiu("sp", "sp", 0x40)
    s.label("keep")
    s.code += [0x08000000 | (more_at >> 2), 0]    # j label_scan
    return s.bytes()


def chosen(table_at, pick_at, then):
    """Runs at set_txtchg's call. a0 = token, a1 = value (string object).
    If the value is exactly a full name, a1 becomes a read-only descriptor of the
    English name at sp+TEMP. Then jumps to `then` with ra unchanged."""
    s = Asm()
    s.move("t3", "ra")
    s.move("t4", "s1")
    s.move("t5", "a1")
    s.lw("t0", 0, "a1")                           # bit 0 set: text at *(+8), else at +1
    s.andi("t1", "t0", 1)
    s.addiu("a1", "a1", 1)
    s.beq("t1", "zero", "got")
    s.lw("a1", 8, "t5")
    s.label("got")
    s.move("s1", "a1")
    s.lui("t6", (table_at + 0x8000) >> 16)
    s.addiu("t6", "t6", table_at & 0xffff)
    s.jal(pick_at + PICK_RECORD)                  # on a match t8 is the English length
    s.move("t0", "a1")
    s.move("a1", "t5")
    s.beq("s1", "t0", "go")
    s.addiu("a1", "sp", TEMP)                     # match: same descriptor as substitutions.py
    s.addiu("t0", "zero", 0x21)
    s.i(0x2b, "a1", "t0", 0)                      # sw t0, 0(a1)
    s.i(0x2b, "a1", "t8", 4)
    s.i(0x2b, "a1", "s1", 8)
    s.label("go")
    s.move("s1", "t4")
    s.move("ra", "t3")
    s.code += [0x08000000 | (then >> 2), 0]       # j then
    return s.bytes()


def hooks():
    return set(HOOKS) | {TAG_HOOK, SITE, BOX_HOOK, LABEL_HOOK, ROOM_HOOK, HANGAR_HOOK}


def dump(s, src, dst, size):
    """Debug only: copy `size` bytes from register src to the address dst."""
    s.lui("t4", (dst + 0x8000) >> 16)
    s.addiu("t4", "t4", dst & 0xffff)
    s.move("t9", "zero")
    here = f"dump{dst:x}"
    s.label(here)
    s.addu("t0", src, "t9")
    s.lbu("t5", 0, "t0")
    s.addu("t0", "t4", "t9")
    s.sb("t5", 0, "t0")
    s.addiu("t9", "t9", 1)
    s.sltiu("t0", "t9", size)
    s.bne("t0", "zero", here)


def wrapper(scan_at, table_at, debug=None):
    """Replaces jal COPY at a hook: copy as before, then swap names in the copy.
    `debug`, for tests only, is an address that receives the line and the result."""
    s = Asm()
    saved = ("ra", "s0", "s1")
    s.addiu("sp", "sp", -FRAME)
    for n, reg in enumerate(saved):
        s.sd(reg, LIMIT + 0x40 + 8 * n, "sp")
    s.move("s0", "a0")
    s.jal(COPY)                                   # the original copy, a0/a1 unchanged
    s.move("s1", "v0")
    s.lw("t0", 0, "s0")                           # bit 0 set: length at +4, text at *(+8)
    s.andi("t1", "t0", 1)
    s.beq("t1", "zero", "short")
    s.lw("a1", 4, "s0")
    s.lw("a0", 8, "s0")
    s.b("got")
    s.label("short")                              # inline: length in byte 0 >> 1, text at +1
    s.andi("a1", "t0", 0xff)
    s.srl("a1", "a1", 1)
    s.addiu("a0", "s0", 1)
    s.label("got")
    s.addu("a1", "a0", "a1")
    s.addiu("a2", "sp", BUFFER)
    s.addiu("a3", "sp", LIMIT)
    load_table(s, table_at)
    s.jal(scan_at)
    if debug:
        s.move("t3", "v0")
        s.addiu("t6", "sp", BUFFER)
        dump(s, "t6", debug, 48)
        s.move("v0", "t3")
    s.beq("v0", "zero", "return")
    s.move("a0", "s0")
    s.addiu("a1", "sp", BUFFER)
    s.jal(ASSIGN)
    if debug:
        dump(s, "s0", debug + 48, 12)
        s.lw("t6", 8, "s0")
        dump(s, "t6", debug + 64, 32)
    s.label("return")
    s.move("v0", "s1")
    for n, reg in enumerate(saved):
        s.ld(reg, LIMIT + 0x40 + 8 * n, "sp")
    s.code += [0x03e00008]                        # jr ra, frame popped in the delay slot
    s.addiu("sp", "sp", FRAME)
    if LIMIT + 0x40 + 8 * len(saved) > FRAME:
        raise ValueError("Frame too small")
    return s.bytes()


def patch(elf, avoid=()):
    """[(address, bytes)] that install the routine and the hooks in `elf`."""
    runs = log_runs(elf, avoid)
    pairs = table()
    out = []
    # The first byte of each run becomes the empty string its prints now use.
    def place(start, end, msgs, refs):
        out.append((start, bytes(8)))
        for a, rt in refs:
            w = words(elf, a)
            out.append((a, struct.pack("<I", (w & 0xffff0000) | (start & 0xffff))))
        return start + 8, end
    scan_at, end0 = place(*runs[0])
    table_at = (scan_at + len(scan()) + 3) & ~3
    if table_at + 8 > end0:
        raise ValueError("No room for the table")
    site = words(elf, SITE)
    if site >> 26 != 3:
        raise ValueError("set_txtchg's call is not a jal")
    then = (site & 0x3ffffff) << 2
    build = {"wrap": lambda: wrapper(scan_at, table_at), "pick": lambda: pick(labels_at),
             "chosen": lambda: chosen(table_at, at.get("pick", 0), then),
             "box": lambda: box(at.get("pick", 0)),
             "label": lambda: label(labels_at, at.get("pick", 0), at.get("label_end", 0)),
             "label_end": lambda: label_end(at.get("label_scan", 0)),
             "label_scan": lambda: label_scan(scan_at, words_at),
             "hangar": lambda: hangar(lookup_at, at.get("label", 0), at.get("hangar", 0)),
             "joined": lambda: hangar(lookup_at, at.get("label", 0), at.get("joined", 0), JOIN_TEXT),
             "room": lambda: room(labels_at, at.get("pick", 0))}
    import item_labels
    program, marks = item_labels.program()
    lookup_at = marks["lookup"]
    # What item_labels.py leaves free of the old menu text holds one more routine.
    free = item_labels.NAME_POOL + 4 * len(program)
    if any(elf[free - ELF_BASE:item_labels.NAME_END - ELF_BASE]):
        raise ValueError("The old menu text area is in use")
    labels_at = words_at = 0
    # Each routine goes in the smallest remaining run it fits in, largest first.
    spare, at = list(runs[1:]), {}
    at["hangar"], at["joined"] = free, joined_at()
    if at["joined"] + len(build["joined"]()) > item_labels.NAME_END:
        raise ValueError("No room for the Unit Setup routine")
    for name in sorted(build.keys() - {"hangar", "joined"}, key=lambda k: (-len(build[k]()), k)):
        size = len(build[name]())
        fit = [r for r in spare if r[1] - r[0] - 8 >= size]
        if not fit:
            raise ValueError("No room for the routines")
        run = min(fit, key=lambda r: r[1] - r[0])
        spare.remove(run)
        at[name] = place(*run)[0]
        rest = (at[name] + size + 3) & ~3         # what is left can hold another
        if run[1] - rest >= 64:
            spare.append((rest, run[1], [], []))
    spare.sort(key=lambda r: r[0] - r[1])         # the tables take the largest first
    label_run = spare.pop(0)
    labels_at = place(*label_run)[0]
    single = [w for w in labels() if len(w[0]) == 2]
    words_at = labels_at + sum(3 + len(jp) + len(en) for jp, en in single)
    if words_at + 64 > label_run[1]:
        raise ValueError("The single-character labels must stay in the first run")
    out += [(at[name], build[name]()) for name in build]    # now every address is known
    out.append((scan_at, scan()))
    code_at, pick_at, chosen_at = at["wrap"], at["pick"], at["chosen"]
    # Records fill a run and then the next runs, joined by 0xff links.
    def fill(records, here, limit, tail):
        data = bytearray()
        for jp, en in records:
            rec = bytes((len(jp), len(en))) + jp + en + b"\0"
            if here + len(data) + len(rec) + 4 > limit:
                if not spare:
                    raise ValueError("Name table does not fit")
                nxt, nend = place(*spare.pop(0))
                data += bytes((0xff,)) + nxt.to_bytes(3, "little")
                out.append((here, bytes(data)))
                data, here, limit = bytearray(), nxt, nend
            data += rec
        out.append((here, bytes(data + tail)))
    fill(pairs, table_at, end0, b"\0")
    # Labels first, then on to the full names.
    fill(labels(), labels_at, label_run[1], bytes((0xff,)) + table_at.to_bytes(3, "little"))
    for site in HOOKS:
        if words(elf, site) != 0x0c000000 | (COPY >> 2):
            raise ValueError(f"Unexpected call at {site:x}")
        out.append((site, struct.pack("<I", 0x0c000000 | (code_at >> 2))))
    if words(elf, TAG_HOOK) != TAG_WORD:
        raise ValueError("Unexpected battle tag setter")
    out.append((TAG_HOOK, struct.pack("<I", 0x0c000000 | (pick_at >> 2))))
    out.append((SITE, struct.pack("<I", 0x0c000000 | (chosen_at >> 2))))
    if words(elf, BOX_HOOK) != 0x0c000000 | (STRCMP >> 2):
        raise ValueError("Unexpected speaker box")
    out.append((BOX_HOOK, struct.pack("<I", 0x0c000000 | (at["box"] >> 2))))
    if words(elf, ROOM_HOOK) != 0x0c000000 | (MAKE_STRING >> 2):
        raise ValueError("Unexpected room name code")
    out.append((ROOM_HOOK, struct.pack("<I", 0x0c000000 | (at["room"] >> 2))))
    if words(elf, HANGAR_HOOK) != 0x0c000000 | (HANGAR_TEXT >> 2):
        raise ValueError("Unexpected Unit Setup text box")
    out.append((HANGAR_HOOK, struct.pack("<I", 0x0c000000 | (at["hangar"] >> 2))))
    if words(elf, LABEL_HOOK) != 0x0c000000 | (SET_TEXT >> 2):
        raise ValueError("Unexpected element text setter")
    out.append((LABEL_HOOK, struct.pack("<I", 0x0c000000 | (at["label"] >> 2))))
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    from disc import Disc, ELF
    from build import TARGET
    d = Disc(TARGET)
    elf = d.read(ELF)
    d.close()
    edits = patch(elf)
    for at, data in edits:
        if len(data) > 4:
            print(f"{at:x} {len(data)} bytes")
    print(len([e for e in edits if len(e[1]) == 4]), "words changed,", len(table()), "names")
