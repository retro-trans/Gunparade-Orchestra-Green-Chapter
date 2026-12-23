"""Compile inventory, status and hangar help, menu captions and map signs.

Read-only when run directly. Source hashes guard fields that use ordinal keys.
All edits are to display strings, never item names, traits or event keys.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from build import load, grow
from extract import entries
from pack import encode
from strip_jp import validate
from vwf import atlas, measure

ITEM = 11168
STATUS = 10213
HANGAR = 10173
MENU = (0,4,11,16,10174,10218,12266,12267,12269,12274)
DIGEST = {
    ITEM: "6b815045e0bbc95b7951ef2ed6e4f706f32a9c47d2ae17f00f9a875037da750a",
    STATUS: "7b5df580a6b79c4378f82024a9520211d260064a0f723e9283b0d820f2281869",
    HANGAR: "711d56bde2aada1be6489ead4cde5aee4f18455a104b568fbead7fd4903b3dac",
    MENU: "d5b816a19ea471ef6120721c465aa68c65fb10b879c8bcbedbba9562f776c508",
}
QUOTED = re.compile(r'"([^"\r\n]*)"')
FIELD = re.compile(r"(?m)^[ \t]*([a-z]\d{2,3})[ \t]+[^;\r\n]+;")
TEXT = re.compile(r"(?m)^([ \t]*text[ \t]+)([^\r\n]+)")
JAPANESE = re.compile(r"[ぁ-ヺ一-鿿]")
SKILLS = {"開発技能": "Development", "車両": "Driving"}


def guard(key, raw):
    if hashlib.sha256(raw).hexdigest() != DIGEST[key]:
        raise ValueError(f"Unexpected source for {key}")


def width(s, widths):
    return measure(s.replace("★", "").replace("°", ""), widths) + 24 * (s.count("★")+s.count("°"))


def safe(s):
    if not s.isascii() or not s.isprintable() or s.strip()!=s or re.search(r'["\\%#{};]',s):
        raise ValueError(f"Unsafe UI string {s!r}")
    return s


def wrap(s, widths, px, cells, count):
    """Word wrap with both a glyph limit and the unscaled font advances."""
    if not s:
        return ""
    lines = []
    line = ""
    for word in s.split():
        test = (line+" "+word).strip()
        if len(test.encode("cp932"))>cells or width(test,widths)>px:
            if not line or len(word.encode("cp932"))>cells or width(word,widths)>px:
                raise ValueError(f"Word exceeds window: {word}")
            lines.append(line)
            line = word
        else:
            line = test
    lines.append(line)
    if len(lines)>count:
        raise ValueError(f"{len(lines)} lines, maximum {count}: {s}")
    return r"\n".join(lines)


def aqua(member, raw, rows, widths):
    guard(member, raw)
    first,last = {ITEM:(0,489),STATUS:(0,71),HANGAR:(71,104)}[member]
    keys = iter(range(first,last))
    def record(m):
        i = next(keys, None)
        if i is None or (member==ITEM and m[1]!=f"i{i:03}"):
            raise ValueError("Unexpected Aqua row")
        tokens = list(QUOTED.finditer(m[0]))
        if len(tokens)!=(9 if member==ITEM else 2):
            raise ValueError(f"{member} row {i} fields")
        if member==ITEM:
            tokens = tokens[1:3]
        old = [v[1] for v in tokens]
        pair = rows[str(i)]
        if len(pair)!=2 or list(map(bool,old))!=list(map(bool,pair)):
            raise ValueError(f"{member} row {i} missing or extra field")
        a,b = map(safe,pair)
        if member==ITEM:
            req = re.search(r"\\n要・([^★]+)(★+)$",old[0])
            if req:
                a += " Needs "+SKILLS[req[1]]+req[2]
            if a.count("★")!=old[0].count("★"):
                raise ValueError(f"Item {i} requirement")
            a,b = [wrap(s,widths,500,44,2) for s in (a,b)]
        else:
            a = wrap(a,widths,256,28,1)
            b = wrap(b,widths,266,30,9)
        out = m[0]
        for t,s in zip(reversed(tokens),(b,a)):
            out = out[:t.start(1)]+s+out[t.end(1):]
        if member==ITEM:
            # Only trim separators between numeric fields outside quotes.
            out = re.sub(r'"[^"]*"|(?<=\d), (?=-?\d)',
                         lambda v: v[0] if v[0][0]=='"' else ',',out)
        else:
            out = re.sub(r'"\s*,\s*"', '","',out.lstrip())
        return out
    result = FIELD.sub(record,raw.decode("cp932"))
    if member!=ITEM:
        result = re.sub(r"(?m)^[ \t]*#[^\r\n]*\r?\n","",result)
    if next(keys,None) is not None:
        raise ValueError(f"Missing Aqua records in {member}")
    return result.encode("cp932")


def layout(raw, values, widths, sign=False):
    it = iter(values)
    def sub(m):
        if not JAPANESE.search(m[2]):
            return m[0]
        new = values[m[2]] if sign else next(it,None)
        if not new or new.count(r"\n")!=m[2].count(r"\n"):
            raise ValueError(f"Unexpected layout field {m[2]}")
        for line in new.split(r"\n"):
            if line!="°":
                safe(line)
            if width(line,widths) > (198 if sign else 252):
                raise ValueError(f"Too wide: {line}")
        return m[1]+new
    result = TEXT.sub(sub,raw.decode("cp932"))
    if not sign and next(it,None) is not None:
        raise ValueError("Unused menu text")
    return result.encode("cp932")


def members(read, widths, catalog):
    items,help_rows,menus = map(load,("item_text","help_text","menu_text"))
    for rows,keys in [(items,range(489)),(help_rows,range(104)),(menus,MENU)]:
        validate(rows)
        if set(rows)!=set(map(str,keys)):
            raise ValueError("Incomplete UI table")
    output = {i:aqua(i,read(i),items if i==ITEM else help_rows,widths)
              for i in (ITEM,STATUS,HANGAR)}
    guard(MENU,b"".join(read(i) for i in MENU))
    for i in MENU:
        output[i] = layout(read(i),menus[str(i)],widths)
    signs = json.loads(Path("work/glossary/map_signs.json").read_bytes())
    seen = set()
    for e in catalog:
        if e.name.endswith("_SIGN.DBX"):
            raw = read(e.id)
            seen.update(s for _,s in TEXT.findall(raw.decode("cp932")) if JAPANESE.search(s))
            output[e.id] = layout(raw,signs,widths,True)
    if seen!=signs.keys():
        raise ValueError("Unused map signs")
    return output


def check_state(path, data):
    """Compare the game's parsed item vector with the compiled Aqua fields."""
    import struct
    from debug import ram
    mem = ram(path)
    def word(p):
        if not 0 <= p <= len(mem)-4:
            raise ValueError("Wait until the inventory has loaded")
        return struct.unpack_from("<I",mem,p)[0]
    def value(p):
        if not 0 <= p <= len(mem)-12:
            raise ValueError(f"Bad item string descriptor at {p:#x}")
        n,start = (word(p+4),word(p+8)) if mem[p]&1 else (mem[p]//2,p+1)
        if n>255 or start+n>len(mem):
            raise ValueError(f"Bad item string descriptor at {p:#x}")
        return mem[start:start+n]
    root = word(0x436fa8)
    table = word(root+0x618) if root else 0
    if not table or word(table+4)!=489:
        raise ValueError("Wait until the inventory has loaded")
    rows = list(FIELD.finditer(data.decode("cp932")))
    if len(rows)!=489:
        raise ValueError("Missing inventory rows")
    for i,row in enumerate(rows):
        p = word(word(table+8)+4*i)
        expected = QUOTED.findall(row[0])[:3]
        if word(p+4)!=i or [value(p+j) for j in (8,36,48)]!=[s.encode("cp932") for s in expected]:
            raise ValueError(f"Loaded item {i} differs")
    print("All 489 item IDs, original keys, descriptions and use fields match the game.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--state",type=Path,help="Verify a save state from this build after inventory load")
    args = parser.parse_args()
    catalog = entries()
    widths = atlas(catalog[10115].path.read_bytes())[1]
    result = members(lambda i: catalog[i].path.read_bytes(),widths,catalog)
    if args.state:
        check_state(args.state,result[ITEM])
    for i,buf in result.items():
        e = catalog[i]
        try:
            size = len(encode(e._replace(size=len(buf)),buf))
        except ValueError:
            size = len(grow(e,buf)[0])
        if i in (ITEM,STATUS,HANGAR,16,525) or size!=e.stored:
            print(i,e.name,e.size,"->",len(buf),"stored",e.stored,"->",size)
            t=buf.decode("cp932")
            if i in (ITEM,STATUS,HANGAR):
                fields = [QUOTED.findall(s[0])[1:3] if i==ITEM else QUOTED.findall(s[0])
                          for s in FIELD.finditer(t)]
                print(fields[0],fields[-1])
                print("Longest",max((len(s.encode("cp932")),s) for pair in fields for s in pair))
            else:
                print([s for _,s in TEXT.findall(t)][:5])
    print(len(result),"members checked in memory")
