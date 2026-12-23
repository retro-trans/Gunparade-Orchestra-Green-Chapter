"""Compile battle and cutscene assets. Optional trials run on copies of the build."""
import argparse
import json
import re
import shutil
import struct
from pathlib import Path

from build import TARGET, grow, shift_tail
from disc import Disc
from pack import encode
from vwf import atlas, measure

EN = Path("work/translation/en")
# The battle parser splits record lines on this string as well as on tabs, so any
# English text would stop at its first space. No battle file separates with
# spaces, and nothing else refers to this copy of the string.
ELF_BASE = 0xfff00
SEPARATOR = 0x3c0ec8
# Measured in battle on 0.1.39: the 18 px font is the 24 px advance table x 0.79,
# and the speaker's portrait starts 300 px into the line. The window has two
# lines. States 6 and 7 wait for a button and carry extra lines over to the next
# press; states 1 to 5 time out, so a third line there would never be seen.
SCALE = 0.79
LINE_PX = 302
WAITING = ("6", "7")
TAG_PX = {"<fullname>": 150, "<enemy>": 110, "<unit>": 110, "<num>": 24,
          "<year>": 32, "<month>": 16}
# SMSGDB1 is shown before the battle, two lines at a time, at the full 24 px size from
# x=88. 516 px ends at x=604, like the scenario text.
BRIEFING = 5114
BRIEF_PX = 516
BRIEF_SCALE = 1.0
BRIEF_TAG_PX = {"<tname>": 130, "<ccname>": 150, "<pmtime0>": 36, "<pmtime1>": 36,
                "<pmtime2>": 36, "<pmareadata>": 200}
# BAMSGDB1 is the centre banner. It has one line and counts 12 px per character, however
# wide the letter is. 34 characters were seen to fit; at 38 the end of the text was lost.
NOTICES = 5038
NOTICE_PX = 34 * 12
NOTICE_TAG_PX = {"<fullname>": 216, "<unit>": 216, "<num>": 36}
TRIAL = Path("work/emulator/battle-trial") / TARGET.name
BLOCK = re.compile(r"\{(.*?)\n\}", re.S)
MARKS = re.compile(r"<[a-z]\w*>|▽")
TAG = re.compile(r"<[a-z]\w*>")
TEXT = re.compile(r"(?m)^([ \t]*text[ \t]+)(.*?)(\r?)$")


def line_px(line, widths, member=None):
    """Estimated width of one line on screen."""
    if member == NOTICES:
        return 12 * len(TAG.sub("", line)) + sum(NOTICE_TAG_PX.get(t, 120) for t in TAG.findall(line))
    scale, tags = (BRIEF_SCALE, BRIEF_TAG_PX) if member == BRIEFING else (SCALE, TAG_PX)
    return (measure(TAG.sub("", line), widths) * scale
            + sum(tags.get(t, 75) for t in TAG.findall(line)))


def limit_px(member=None):
    return {BRIEFING: BRIEF_PX, NOTICES: NOTICE_PX}.get(member, LINE_PX)


def fits(number, state, text, widths, member=None):
    """Reject text the window would cut off."""
    for page in text.split("▽"):
        lines = page.split("\\n")
        most = 1 if member == NOTICES else 2
        if state not in WAITING and len(lines) > most:
            raise ValueError(f"msgno {number}: {len(lines)} lines in a timed message")
        for line in lines:
            px = line_px(line, widths, member)
            if px > limit_px(member):
                raise ValueError(f"msgno {number}: {px:.0f} px: {line}")


def parts(body):
    """Return [(key, match)] for a block's text lines. Lines after a `#` are ignored.

    A block with several texts, shown one after another, uses keys 12.0, 12.1, ...
    """
    number = re.search(r"(?m)^[ \t]*msgno[ \t]+(\d+)", body)
    found = list(TEXT.finditer(body)) if number else []
    if len(found) == 1:
        return [(number[1], found[0])]
    return [(f"{number[1]}.{i}", m) for i, m in enumerate(found)]


def translated(source, rows, widths, member=None):
    """Replace text by msgno. Tags and page marks must match the original."""
    text = source.decode("cp932")
    left = dict(rows)
    def block(m):
        body = m[0]
        for key, old in reversed(parts(body)):
            if key not in left:
                continue
            new = left.pop(key)
            if sorted(MARKS.findall(old[2])) != sorted(MARKS.findall(new)):
                raise ValueError(f"msgno {key}: tags or pages differ")
            # The window formats the text, so "40% damage" would print as "40 amage".
            if not new.replace("▽", "").isascii() or any(c in new for c in "\n{}%"):
                raise ValueError(f"msgno {key}: unsupported character")
            state = re.search(r"(?m)^[ \t]*state[ \t]+(\d+)", body)[1]
            fits(key, state, new, widths, member)
            body = body[:old.start(2)] + new + body[old.end(2):]
        return body
    result = BLOCK.sub(block, text)
    if left:
        raise ValueError(f"No such message: {sorted(left)}")
    return result.encode("cp932")


def ready():
    """Archive members that have a translated battle file."""
    return sorted(int(p.name[7:-8]) for p in EN.glob("battle_[0-9]*.en.json"))


def compile_assets(d, program, widths):
    """Apply the verified trial changes before the main archive is packed."""
    import cast_names
    import cutscenes
    import name_display
    if ready()!=list(range(5038,5115)) or len(cutscenes.ready())!=19:
        raise ValueError("Incomplete battle or cutscene translations")
    off = SEPARATOR - ELF_BASE
    if program[off:off+8]!=b" ".ljust(8,b"\0"):
        raise ValueError("Unexpected battle separator")
    edits = cutscenes.fates(program,widths)
    used = [(at,at+len(data)) for at,data in edits]
    used.extend((a,a+0x50) for a in cutscenes.LOG_SPACE)
    edits.extend(name_display.patch(program,used))
    program[off] = 9
    for at,data in edits:
        program[at-ELF_BASE:at-ELF_BASE+len(data)] = data
    output = cast_names.members(lambda i: d.asset(d.entries[i]))
    for i in cutscenes.ready():
        output[i] = cutscenes.asset(d.entries[i],widths)
    for i in ready():
        rows = json.loads((EN/f"battle_{i}.en.json").read_bytes())
        output[i] = translated(d.asset(d.entries[i]),rows,widths,i)
    return output


def write(members, extra=None, target=TRIAL):
    """Write the trial disc. `extra` gives raw bytes for further members, for test discs."""
    import cutscenes
    extra = dict(extra or {})
    scenes = cutscenes.ready()
    d = Disc(TARGET)
    blobs, grown, done = {}, {}, {}
    try:
        widths = atlas(d.asset(d.entries[10115]))[1]
        table = bytearray(d.table)
        table_at = d.loc("GPOFILES.TBL")[0]
        if d.read("SCPS_151.08")[SEPARATOR-ELF_BASE]!=9:
            raise ValueError("Expected a current build with the battle separator")
        for member in sorted({*members, *scenes, *extra}):
            e = d.entries[member]
            if member in extra:
                rows, data = (), extra[member]
            elif member in scenes:
                rows = json.loads(cutscenes.path(member).read_bytes())
                data = cutscenes.asset(e, widths)
            else:
                rows = json.loads((EN / f"battle_{member}.en.json").read_bytes())
                data = translated(e.path.read_bytes(), rows, widths, member)
            try:
                blobs[member] = encode(e._replace(size=len(data)), data)
            except ValueError:
                # Too large for its sectors. Later members move up, as in build.py.
                blobs[member], grown[member] = grow(e, data)
            struct.pack_into("<I", table, d.index + 20 * member + 12, len(data))
            done[member] = data
            print(e.name, len(rows), "lines", e.size, "->", len(data), "bytes",
                  "(grown)" if member in grown else "")
        if grown:
            writes = shift_tail(d, table, blobs, grown)
        else:
            writes = {d.base + d.entries[m].offset: b for m, b in blobs.items()}
        writes[table_at] = bytes(table)
    finally:
        d.close()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".partial")
    shutil.copyfile(TARGET, tmp)
    with tmp.open("r+b") as f:
        for at, blob in writes.items():
            f.seek(at)
            f.write(blob)
    check = Disc(tmp)
    try:
        for member, data in done.items():
            if check.asset(check.entries[member]) != data:
                raise ValueError(f"Re-extraction failed: {member}")
        if grown:
            source = Disc(TARGET)
            try:
                for e in check.entries:
                    if e.id not in done and e.offset != source.entries[e.id].offset:
                        if check.asset(e) != source.asset(source.entries[e.id]):
                            raise ValueError(f"Moved member differs: {e.id}")
            finally:
                source.close()
    finally:
        check.close()
    tmp.replace(target)
    print("Wrote", target, "with", len(done), "files")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("members", type=int, nargs="*",
                   help="Archive members, e.g. 5113. Default: every translated battle file")
    write(p.parse_args().members or ready())
