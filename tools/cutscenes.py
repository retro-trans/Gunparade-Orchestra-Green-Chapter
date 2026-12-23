"""Check the cutscene translations and write them into the game's demo scripts.

Sources are work/translation/en/cutscenes/*.txt, message by message in script order.
A demo script shows each run of tab-indented lines as one message, so the number of
lines is free but the messages must stay in step with the commands between them.
Compiled copies go to cutscene_<member>.en.json, one list of messages per file.
"""
import json
import re
from pathlib import Path

from extract import TOKEN

EN = Path("work/translation/en")
SOURCES = EN / "cutscenes"
BIOGRAPHIES = 12056
SEQUENCE = 12122  # D15.SUFF, drawn by the movie player like the prologue
# Message windows in MESSAGEWINDOW.DBX and DEMOTEXTBOX.DBX. The game wraps by counting
# 12 px per letter, so both the letter count and the drawn width must fit.
DIALOGUE = {12056, 12058, 12086, 12096, 12104, 12106, 12107, 12110, 12161}
WINDOW = {True: (554, 46, 3), False: (576, 48, 12)}  # width, letters, lines
CAPTION = (576, 48, 12)
FILLED = re.compile(r"\[[^\]]+\]|\{[^}]+\}")
# English names for the values the game fills in, so that the English files hold no Japanese.
TAGS = {"[lead]": "[主人公]", "[saito calls lead]": "[斎藤呼称]", "{fallen}": "{戦死者,0}",
        "{accused}": "{軍事裁判,0}", "{quest}": "{探し物,0}"}
FILLED_LETTERS = 20  # room kept for a name the game fills in
MESSAGE = re.compile(rb"(?:(?<=\n)\t[^\r\n]+\r\n)+")
# A text line must not start like a script command.
COMMANDS = set("""image loadpopup showpopup hidepopup destiny blackfade whitefade shutter zoom
offsetmove scroll model motion movefor loadmotion npc npcmotion hide voice se se2 stop wait bustup
face bustrot quit goto centering lipsync msgnowait msgwait overlay skip""".split())
LABELS = {"上官": "Officer", "クラスメイト": "Classmates", "事務員": "Clerk",
          "アノレテミス": "Arternis", "アントニアスＪｒ": "Antonius Jr."}
SHARED = {"@end": "What will {} accomplish in this land,\nwhere {} now commands a unit?",
          "@5121": "Transferred from the 5121st Platoon,\nwhich fought through the Kyushu front.\n"
                   "Details unknown."}


def pages(message, most=3):
    """Break a biography between entries, so that the window never splits one itself."""
    out = []
    for entry in re.split(r"\n(?=Age |Around )", message):
        if out and (out[-1] + entry).count("\n") + 2 <= most:
            out[-1] += "\n" + entry
        else:
            out.append(entry)
    return "\n---\n".join(out)


def sources():
    """Return {member: [message, ...]}. A page break inside a message is a `---` line."""
    out = {}
    for path in sorted(SOURCES.glob("*.txt")):
        text = re.sub(r"(?m)^#.*\n", "", path.read_text(encoding="utf8"))
        for number, body in re.findall(r"(?ms)^=== (\d+)\n(.*?)(?=^=== |\Z)", text):
            messages = []
            for m in re.split(r"\n{2,}", body.strip("\n")):
                key, _, who = m.partition(" ")
                m = SHARED[key].format(who, who) if key in SHARED else m
                messages.append(pages(m) if int(number) == BIOGRAPHIES and "---" not in m else m)
            if int(number) in out:
                raise ValueError(f"{number} is translated twice")
            out[int(number)] = messages
    return out


def check(member, messages, widths):
    from vwf import measure
    px, letters, most = CAPTION if member == SEQUENCE else WINDOW[member in DIALOGUE]
    for message in messages:
        for page in message.split("\n---\n"):
            lines = page.split("\n")
            if len(lines) > most:
                raise ValueError(f"{member}: {len(lines)} lines: {lines[0]}")
            for line in lines:
                shown = FILLED.sub("n" * FILLED_LETTERS, line)
                if not shown.isascii():
                    raise ValueError(f"{member}: not plain English: {line}")
                if len(shown) > letters or measure(shown, widths) > px:
                    raise ValueError(f"{member}: {len(shown)} letters, {measure(shown, widths)} px: {line}")
                if line.split(" ")[0] in COMMANDS or line[:1] in ";:!\t" and line:
                    raise ValueError(f"{member}: reads like a command: {line}")


def translated(member, data, messages):
    """Replace every message of a demo script and the speaker labels above them."""
    old = list(MESSAGE.finditer(data))
    if len(old) != len(messages):
        raise ValueError(f"{member}: {len(messages)} messages, expected {len(old)}")
    out, at = bytearray(), 0
    for m, new in zip(old, messages):
        for tag, jp in TAGS.items():
            new = new.replace(tag, jp)
        before = sorted(set(FILLED.findall(m[0].decode("cp932"))))
        if before != sorted(set(FILLED.findall(new))):
            raise ValueError(f"{member}: filled-in names differ: {new}")
        out += data[at:m.start()]
        # A new page hides the speaker's name unless the label is written again.
        label = data[:m.start()].split(b"\r\n")[-2].strip()
        label = label + b"\r\n" if label.startswith("【".encode("cp932")) else b""
        for line in new.split("\n"):
            out += b"\r\n" + label if line == "---" else (
                "\t" + ("\u3000" if line == "~" else line) + "\r\n").encode("cp932")
        at = m.end()
    out += data[at:]
    for jp, en in LABELS.items():
        out = out.replace(f"\n【{jp}】".encode("cp932"), f"\n【{en}】".encode("cp932"))
    return bytes(out)


def captions(messages):
    return ["/n".join("" if l == "~" else l for l in m.split("\n")) + "▽" for m in messages]


def path(member):
    return EN / f"cutscene_{member}.en.json"


def ready():
    return sorted(int(p.name[9:-8]) for p in EN.glob("cutscene_*.en.json"))


def asset(entry, widths):
    """Return the translated bytes of one compiled cutscene file."""
    messages = json.loads(path(entry.id).read_bytes())
    check(entry.id, messages, widths)
    if entry.id == SEQUENCE:
        from build import sequence
        return sequence(entry, captions(messages))
    return translated(entry.id, entry.path.read_bytes(), messages)


# D-09 ends with the fate of each person, chosen in code from 14 strings. English is
# longer, so the strings are dealt out again over their own space and four log messages
# that only a developer console would show.
ELF_BASE = 0xfff00
FATES = EN / "fates.en.json"
FATE_CODE = range(0x24f150, 0x24f870, 4)
LOG_SPACE = (0x3b2450, 0x3b24a0, 0x3b24d0, 0x3b2520)


def fates(elf, widths):
    """Return [(address, bytes)] that put the English fates into the program."""
    from vwf import measure
    rows = {int(k, 16): v for k, v in json.loads(FATES.read_bytes()).items()}
    word = lambda a: int.from_bytes(elf[a - ELF_BASE:a - ELF_BASE + 4], "little")

    def room(a):
        end = elf.index(0, a - ELF_BASE)
        while elf[end] == 0:
            end += 1
        return (end + ELF_BASE) // 8 * 8 - a
    space = {}  # neighbouring strings join into one free area
    for a in sorted((*rows, *LOG_SPACE)):
        last = max(space, default=0)
        if last and last + space[last] == a:
            space[last] += room(a)
        else:
            space[a] = room(a)
    blank = [(a, bytes(n)) for a, n in space.items()]
    edits = []
    for old, text in sorted(rows.items(), key=lambda r: -len(r[1])):
        if not text.isascii() or "%" in text or any(
                len(l) > 48 or measure(l, widths) > 576 for l in text.split("\n")):
            raise ValueError(f"Fate does not fit: {text}")
        # addiu a1,a1,low with lui a1,0x3b three instructions earlier
        uses = [a for a in FATE_CODE if word(a) == 0x24a50000 | old & 0xffff and word(a - 12) == 0x3c05003b]
        size = len(text) // 8 * 8 + 8
        at = min((a for a in space if space[a] >= size), key=space.get, default=None)
        if len(uses) != 1 or at is None:
            raise ValueError(f"No place for fate {old:x}: {text}")
        left = space.pop(at) - size
        if left:
            space[at + size] = left
        edits.append((at, text.encode().ljust(size, b"\0")))
        edits.append((uses[0], (0x24a50000 | at & 0xffff).to_bytes(4, "little")))
    return blank + edits


if __name__ == "__main__":
    from disc import ELF, SOURCE
    from extract import entries
    from vwf import atlas
    catalog = entries()
    widths = atlas(catalog[10115].path.read_bytes())[1]
    problems = total = 0
    for member, messages in sources().items():
        bad = []
        for m in messages:
            try:
                check(member, [m], widths)
            except ValueError as e:
                bad.append(str(e))
        path(member).write_text(json.dumps(messages, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
        try:
            asset(catalog[member], widths)
        except ValueError as e:
            if str(e) not in bad:
                bad.append(str(e))
        for b in bad:
            print(b)
        problems += len(bad)
        total += len(messages)
        print(member, catalog[member].name, len(messages), "messages")
    fates((SOURCE / ELF).read_bytes(), widths)
    print(total, "messages,", problems, "problems")
