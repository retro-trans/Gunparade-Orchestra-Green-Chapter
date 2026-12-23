"""English names in the results window ("History +2 => 62").

The window at 0x1761b0 takes three strings: a name and two optional columns. It
makes display copies, pads each to 12 bytes with full-width spaces, then uses the
originals to look the stat up. Translating the originals would break the lookup,
so only the padding loop is replaced: a copy whose original is a known name gets
the English label, and anything else is padded as before.

Labels are records in developer-log space (see name_display.log_runs), linked in
one list: next record, pointer to the Japanese name, then a pointer to the shared padded label. The
Japanese name is the game's own string. Labels are padded with spaces to the
width of the six full-width characters the columns were laid out for.
"""
import json
import struct
from pathlib import Path

from name_display import ASSIGN, ELF_BASE, Asm, log_runs, words

LABELS = Path("work/ui/stat_names.json")
START, END = 0x176294, 0x176398
WIDTH = 144
APPEND, PAD = 0x15d870, 0x39f770
FIRST = 0xe8                       # display copies at sp+e8, d8, c8


def routine(head):
    s = Asm()
    # The word after each 12-byte copy is unused; it holds the original.
    for reg, at in (("s2", 0xf4), ("s1", 0xe4), ("s0", 0xd4)):
        s.i(0x2b, "sp", reg, at)
    s.addiu("s5", "sp", FIRST)
    s.label("item")
    s.lw("a1", 12, "s5")
    s.lw("v0", 0, "a1")
    s.andi("v0", "v0", 1)
    s.addiu("t5", "a1", 1)
    s.beq("v0", "zero", "inline")
    s.lw("t5", 8, "a1")
    s.label("inline")
    s.lui("t0", (head + 0x8000) >> 16)
    s.addiu("t0", "t0", head)
    s.label("search")
    s.beq("t0", "zero", "pad")
    s.lw("t1", 4, "t0")
    s.move("t2", "t5")
    s.label("compare")
    s.lbu("t3", 0, "t1")
    s.lbu("t4", 0, "t2")
    s.addiu("t1", "t1", 1)
    s.addiu("t2", "t2", 1)
    s.bne("t3", "t4", "other")
    s.bne("t3", "zero", "compare")
    s.move("a0", "s5")
    s.lw("a1", 8, "t0")
    s.jal(ASSIGN)
    s.b("next")
    s.label("other")
    s.lw("t0", 0, "t0")
    s.b("search")
    s.label("pad")
    s.lw("v0", 0, "s5")
    s.andi("v1", "v0", 1)
    s.andi("v0", "v0", 0xff)
    s.srl("v0", "v0", 1)
    s.beq("v1", "zero", "sized")
    s.lw("v0", 4, "s5")
    s.label("sized")
    s.beq("v0", "zero", "next")    # an unused column stays empty
    s.sltiu("v1", "v0", 12)
    s.beq("v1", "zero", "next")
    s.lui("a1", (PAD + 0x8000) >> 16)
    s.addiu("a1", "a1", PAD)
    s.move("a0", "s5")
    s.jal(APPEND)
    s.b("pad")
    s.label("next")
    s.addiu("s5", "s5", -16)
    s.addiu("v0", "sp", FIRST - 48)
    s.bne("s5", "v0", "item")
    code = s.bytes()
    if len(code) > END - START:
        raise ValueError(f"Results routine is {len(code)} bytes")
    return code.ljust(END - START, b"\0")


def install(elf, original, measure):
    """Edit `elf`. `original` is the unpatched program, to confirm the loop."""
    span = slice(START - ELF_BASE, END - ELF_BASE)
    if elf[span] != original[span] or bytes(elf[PAD - ELF_BASE:PAD - ELF_BASE + 3]) != b"\x81\x40\0":
        raise ValueError("Unexpected results window")
    # Runs whose messages were already blanked for other text are no longer free.
    free = [r for r in log_runs(original) if elf[r[0] - ELF_BASE:r[1] - ELF_BASE] == original[r[0] - ELF_BASE:r[1] - ELF_BASE]
            and all(words(elf, a) == words(original, a) for a, _ in r[3])]
    free.sort(key=lambda r: r[1] - r[0])

    def reserve(size, alignment):
        for run in free:
            start, end, _, refs = run
            at = (start + alignment) & -alignment  # leave an empty log string
            if at + size <= end:
                free.remove(run)
                for a, _ in refs:
                    struct.pack_into("<I", elf, a - ELF_BASE, words(elf, a) & 0xffff0000 | start & 0xffff)
                elf[start - ELF_BASE:end - ELF_BASE] = bytes(end - start)
                return at
        raise ValueError("No room for the results labels")

    strings = {}
    head = 0
    for jp, en in json.loads(LABELS.read_bytes()).items():
        key = bytes(elf).find(b"\0" + jp.encode("cp932") + b"\0", 0x280000)
        if key < 0:
            raise ValueError(f"The game no longer has {jp}")
        while measure(en + " ") <= WIDTH:
            en += " "
        if en not in strings:
            data = en.encode("ascii") + bytes(1)
            address = reserve(len(data), 1)
            elf[address - ELF_BASE:address - ELF_BASE + len(data)] = data
            strings[en] = address
        at = reserve(12, 4)
        struct.pack_into("<III", elf, at - ELF_BASE, head, key + 1 + ELF_BASE, strings[en])
        head = at
    elf[span] = routine(head)
