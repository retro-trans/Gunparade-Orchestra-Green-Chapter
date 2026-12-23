"""Check the fixed CALLNAME table and export reviewed English forms for staging."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from disc import Disc, decode
from pack import encode
from strip_jp import EN, STAGED, export, validate
from vwf import atlas, measure

MEMBER, NROWS, NCOLS, WIDTH = 11155, 74, 71, 20
SOURCE_HASH = "dc109f4e45a6cb04ef37135726bc0b2ffe1a8d442b5f37338788291dfa9c3687"
# An editor annotation, a space and two dashes. Preserve even the padding.
RESERVED = {1798,2077,2359,2360}


def records(data):
    if len(data)!=NROWS*NCOLS*WIDTH or hashlib.sha256(data).hexdigest()!=SOURCE_HASH:
        raise ValueError("Unexpected CALLNAME source")
    glossary = json.loads(Path("work/glossary/address.json").read_bytes())["recipients"]
    if [r["id"] for r in glossary]!=list(range(NCOLS)):
        raise ValueError("Recipient order changed")
    unused = [set(r["forms"]) for r in glossary]
    for slot in range(NROWS*NCOLS):
        off = slot*WIDTH
        field = data[off:off+WIDTH]
        raw = field.split(b"\0")[0]
        if field!=raw.ljust(WIDTH,b"\0"):
            raise ValueError(("Unexpected padding",slot))
        if not raw or slot in RESERVED:
            continue
        speaker,target = divmod(slot,NCOLS)
        original = raw.decode("cp932")
        label = glossary[target]["forms"][original]
        unused[target].discard(original)
        yield dict(id=f"{MEMBER}:{off:06x}",speaker=speaker,recipient=target,
                   jp=original,en=label)
    if any(unused):
        raise ValueError("Unmatched glossary entries")


def rebuild(data,translations):
    """The binary table is indexed by slot, including its empty cells."""
    validate(translations)
    buf = bytearray(data)
    expected = set()
    for r in records(data):
        k = r["id"]
        expected.add(k)
        en = translations[k]
        if (not en or en!=r["en"] or not en.isascii() or not en.isprintable()
                or en!=en.strip() or len(en)>=WIDTH or en.count("%")!=r["jp"].count("%")
                or en.startswith("%M")!=r["jp"].startswith("%M")):
            raise ValueError((k,en))
        off = int(k.split(":")[1],16)
        buf[off:off+WIDTH] = en.encode("ascii").ljust(WIDTH,b"\0")
    if expected!=translations.keys():
        raise ValueError("Unexpected translation slots")
    return bytes(buf)


def check(disc,write=False):
    e = disc.entries[MEMBER]
    data = disc.asset(e)
    if e.path.read_bytes()!=data:
        raise ValueError("Extracted file does not match the source ISO")
    rows = list(records(data))
    labels = {r["id"]:r["en"] for r in rows}
    new = rebuild(data,labels)
    packed = encode(e,new)
    disc.f.seek(disc.base+e.offset)
    source = disc.f.read(e.stored)
    for off in (0,4096):
        if struct.unpack_from("<iII",source,off)!=struct.unpack_from("<iII",packed,off):
            raise ValueError(("Block layout changed",off))
    if decode(e,packed)!=new:
        raise ValueError("Address table round trip failed")
    widths = atlas(disc.asset(disc.entries[10115]))[1]
    fixed = [v for v in labels.values() if "%M" not in v]
    longest = max(fixed,key=lambda s:measure(s,widths))
    print(len(rows),"forms,",sum(r["jp"]!=r["en"] for r in rows),"changes,",
          sum("%M" in v for v in labels.values()),"player slots,",len(packed),"bytes on disc")
    print("Widest fixed form",longest,measure(longest,widths),"px. Max bytes",max(map(len,fixed)))
    for i in (0,2,17,33,34,38,68,69,70):
        print(i,list(dict.fromkeys(r["en"] for r in rows if r["recipient"]==i)))
    path = EN/"address.json"
    output = STAGED/"address.en.json"
    if output.exists() and json.loads(output.read_bytes())!=labels:
        raise ValueError("Existing staged file differs")
    if path.exists() and json.loads(path.read_bytes())!=rows:
        raise ValueError("Working file has edits")
    print("Stage" if write else "Would stage",path,"and",output)
    if write:
        if not path.exists():
            with path.open("x",encoding="utf8") as f:
                json.dump(rows,f,ensure_ascii=False,indent=2)
        export(path,STAGED,True)
        if json.loads(output.read_bytes())!=labels:
            raise ValueError("Incomplete English export")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--write",action="store_true")
    args = p.parse_args()
    disc = Disc()
    try:
        check(disc,args.write)
    finally:
        disc.close()
