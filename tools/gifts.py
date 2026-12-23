"""Read CS064 gift display values from the disc. Optional saved-state cross-check."""
import argparse
import csv
import json
import re
import struct
import zipfile
from functools import lru_cache
from pathlib import Path

from extract import entries
from vwf import atlas, measure


def records(data):
    rows = []
    for m in re.finditer(r'i(\d+)\s+([^\n\r]+);',data.decode("cp932")):
        fields = next(csv.reader([m[2]],skipinitialspace=True))
        if len(fields)!=35 or int(fields[1])!=int(m[1]):
            raise ValueError("Unexpected item format")
        rows.append((int(fields[0]),int(fields[1]),fields[2],int(fields[9]),int(fields[20])))
    if len(rows)!=489:
        raise ValueError("Unexpected item count")
    return rows


def check_state(path,rows):
    with zipfile.ZipFile(path) as z:
        mem=z.read("eeMemory.bin")
    def word(pos):
        return struct.unpack_from("<I",mem,pos)[0]
    def name(pos):
        if mem[pos]&1:
            n,p=word(pos+4),word(pos+8)
        else:
            n,p=mem[pos]//2,pos+1
        return mem[p:p+n].decode("cp932")
    # EE startup sets gp at 0x1001c0. The 0x22c7e0 wrapper reads the
    # directory at +0x618. Its vector uses +4 for count, +8 for storage.
    table=word(word(0x43e770-0x77c8)+0x618)
    if word(table+4)!=len(rows):
        raise ValueError("Item table not loaded")
    for i,row in enumerate(rows):
        p=word(word(table+8)+4*i)
        actual=(struct.unpack_from("<i",mem,p)[0],word(p+4),name(p+8),word(p+0x3c),word(p+0x64))
        if actual!=row:
            raise ValueError(f"Item mismatch at {i}")
    print(len(rows),"item records match the saved state")


def eligible(rows,script):
    # random_item at 0x171320 matches the requested preference using
    # +0x3c, excludes four categories and requires the flag at +0x64.
    # Use the union over all preferences. The fallback string is empty.
    for p,expected in [(195196,b"%391A\0"),(195355,b"random_item\0"),
                       (197026,b"%391B\0"),(197096,b"%391C\0"),
                       (197006,"靴下".encode("cp932")+b"\0")]:
        if not script.startswith(expected,p):
            raise ValueError("Unexpected CS064 binding")
    return {name for kind,_,name,_,flag in rows if kind not in (-1,6,7,15) and flag}


@lru_cache(maxsize=1)
def limits():
    catalog=entries()
    words=eligible(records(catalog[11168].path.read_bytes()),catalog[11145].path.read_bytes())
    widths=atlas(catalog[10115].path.read_bytes())[1]
    def width(text):
        return sum(measure(ch,widths) if ch.isascii() else 24 for ch in text)
    cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
    from substitutions import SHORT_NAME, replacements
    names={jp:en for jp,k,en in replacements(catalog) if k==SHORT_NAME}
    return max(width(names.get(c["jp"],c["jp"])) for c in cast),max(map(width,words))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--state",type=Path)
    args=parser.parse_args()
    catalog=entries()
    items=records(catalog[11168].path.read_bytes())
    if args.state:
        check_state(args.state,items)
    gifts=eligible(items,catalog[11145].path.read_bytes())
    print(len(gifts),"distinct gift names. Character and gift widths",limits())
    print("Longest by byte length",max(gifts,key=lambda name:len(name.encode("cp932"))))
