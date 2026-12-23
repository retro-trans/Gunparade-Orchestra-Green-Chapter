"""Build a local, offset-addressed corpus. Does not overwrite translation files."""
import argparse
import collections
import json
import re
import struct
from pathlib import Path

from disc import SOURCE, EXE, Entry

JP = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uff01-\uffef\u2600-\u266f]")
SUBSTITUTION = re.compile(r"%(?:[0-9]{3}[A-Za-z]|QUES|E[0-9]{3}|[AM])")
# The two incomplete name codes at 11075:000e80 and 11076:000dba
# must survive intact. Their final letter is absent on the original disc.
TOKEN = re.compile(SUBSTITUTION.pattern + r"|%[-+0-9.]*[disuxf]|%20[45](?![0-9A-Za-z])|%[0-9]|%%|\\[nrt]|/n|[<>▽|]")
LINE = re.compile(rb"[^\r\n\0]+")
IGNORED = (b"/*", b"//", b"#", b";")
DIALOGUE = ("dialogue","demo")
CATALOG = SOURCE / "text.jsonl"


def entries():
    return [Entry(*(e[k] for k in Entry._fields)) for e in json.loads((SOURCE/"manifest.json").read_bytes())]


def parts(data):
    n = struct.unpack_from("<I", data)[0]
    if n > len(data)//4 - 1:
        raise ValueError("Not an indexed text container")
    off = list(struct.unpack_from(f"<{n}I", data, 4)) + [len(data)]
    if off[0] != 4 + 4*n or off != sorted(off):
        raise ValueError("Invalid section table")
    return list(zip(off, off[1:]))


def row(source, off, raw, kind, **fields):
    text = raw.decode("cp932", "replace")
    return dict(id=f"{source}:{off:06x}", source=source, offset=off, bytes=len(raw),
                kind=kind, jp=text, controls=TOKEN.findall(text), **fields)


def scan_text(e, data):
    indexed = e.name.endswith("TXT.BIN") or (e.name.startswith("SC") and e.name.endswith(".BIN"))
    sections = parts(data) if indexed else [(0, len(data))]
    for section,(lo,hi) in enumerate(sections):
        cue = voice = context = ""
        for line, m in enumerate(LINE.finditer(data, lo, hi), 1):
            raw = m[0].lstrip(b" \t")
            if not raw:
                continue
            start = m.end()-len(raw)
            txt = raw.decode("cp932", "replace")
            indent = m.start() < start
            if raw.startswith(IGNORED):
                if not JP.search(txt):
                    continue
                context = txt[:100]
                kind = "comment"
            elif e.name.endswith((".TXT", "TXT.BIN")):
                if re.fullmatch(r"\d+\s*:\s*",txt):
                    cue, voice = txt.strip(), ""
                    continue
                if re.fullmatch(r"\d+\s*,\s*",txt):
                    voice = txt.strip()
                    continue
                if indent and e.id < 11990:
                    kind = "dialogue"
                elif indent and e.id >= 11990 and not re.match(r"[a-z]+\s",txt):
                    kind = "demo"
                elif JP.search(txt):
                    kind = "script_check"
                else:
                    continue
            elif not JP.search(txt):
                continue
            else:
                kind = "layout" if e.name.endswith(".DBX") else "logic_check"
            yield row(e.id, start, raw, kind, section=section, line=line, cue=cue,
                      voice=voice, context=context if kind in DIALOGUE else "")


def scan_binary(source, data, start, kind):
    for m in re.finditer(rb"[^\0]+", data[start:]):
        raw = m[0]
        if len(raw) > 4096 or raw.isascii():
            continue
        # Accept embedded ASCII, newlines and half-width kana. Table data can
        # include binary prefixes, so retry on the final printable suffix.
        raw = re.split(rb"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", raw)[-1]
        try:
            s = raw.decode("cp932")
        except UnicodeDecodeError:
            continue
        if not JP.search(s):
            continue
        off = start + m.end() - len(raw)
        if kind == "exe" and off % 4 and len(s) < 3:
            continue
        if kind == "binary_check" and len(s) < 2:
            continue
        likely = re.search(r"[\u3000-\u30ff\u3400-\u9fff\uff01-\uff60]",s)
        kana = re.search(r"[\uff61-\uff9f]{3,}",s)
        clean = not re.search(r"[\x80-\x9f\ue000-\uf8ff]",s)
        label = kind if clean and (likely or kana) else "noise_check"
        yield row(source, off, raw, label)


def scan(e, data):
    if e.name.endswith(".SUFF"):
        start, length, end = struct.unpack_from("<3Q",data,16)
        if data[:8]!=b"UFF File" or end!=start+length:
            raise ValueError(e.name)
        count = struct.unpack_from("<I",data,start)[0]
        p = start+4
        for slot in range(count):
            q = data.index(0,p,end)
            raw = data[p:q]
            if not raw.isascii():
                yield row(e.id,p,raw,"sequence",slot=slot)
            p = q+1
        if any(data[p:end]):
            raise ValueError(e.name)
    elif e.name.endswith((".DBX",".AQA",".TXT",".FILTER",".PT","TXT.BIN")) or (e.name.startswith("SC") and e.name.endswith(".BIN")):
        yield from scan_text(e, data)
    elif e.name == "CALLNAME.BIN":
        for i in range(0, len(data), 20):
            raw = data[i:i+20].split(b"\0")[0]
            if raw:
                yield row(e.id, i, raw, "address", slot=i//20)
    elif e.name.endswith((".BIN",".TBL")) and not e.name.startswith(("FONT_", "CLUT", "HANGER")):
        yield from scan_binary(e.id, data, 0, "binary_check")


def scan_exe(name, data):
    start = 0x280000 if name == EXE[0] else struct.unpack_from("<I", data, 12)[0]
    yield from scan_binary(name, data, start, "exe")


def rows():
    for name in EXE:
        yield from scan_exe(name, (SOURCE/name).read_bytes())
    for e in entries():
        if e.name.endswith((".DBX",".AQA",".TXT",".BIN",".TBL",".SUFF",".FILTER",".PT")):
            yield from scan(e,e.path.read_bytes())


def load_rows():
    with CATALOG.open(encoding="utf8") as f:
        for line in f:
            yield json.loads(line)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--write", action="store_true")
    a = p.parse_args()
    counts = collections.Counter()
    unique = set()
    errors = collections.Counter()
    ids = set()
    temp = CATALOG.with_suffix(".tmp")
    out = temp.open("w",encoding="utf8") if a.write else None
    for r in rows():
        if r["id"] in ids:
            raise ValueError(r["id"])
        ids.add(r["id"])
        k = r["kind"]
        counts[k] += 1
        if "\ufffd" in r["jp"]:
            errors[k] += 1
        if k in DIALOGUE:
            unique.add(r["jp"])
        if counts[k] == 1 or r["id"] == "11180:00008a":
            print(k, r["id"], ascii(r["jp"][:32]))
        if out:
            out.write(json.dumps(r,ensure_ascii=False)+"\n")
    if out:
        out.close()
        temp.replace(CATALOG)
    print(dict(counts), "unique dialogue/demo",len(unique),"decode warnings",dict(errors))
