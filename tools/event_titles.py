"""Inspect common event title commands and patch unshared display strings."""
import hashlib
import json
from pathlib import Path
import re
import struct


# CSPCAQA includes the reviewed weekday and request patches.
DIGEST = {
    11142: "b665f5bc0c391ee82fe6b9c076d9a23a909f7677f8949a4692c6e303a42f51f2",
    11145: "1d87a29d401a08b0f236b340a81d22c4298d84a9e035c4539f17a7764bb017c3",
}
TITLE = re.compile(rb"i\x00[\x01\x02]\x00title\0")
ARG = b"\x16\0\1\0\0"
REF = re.compile(rb"[\x5c\x5a\x62\x66\x69\x77\x79][\x80-\x83].\0(..)",re.S)


def labels():
    return json.loads(Path("work/glossary/event_titles.json").read_bytes())


def sections(data):
    offsets = [x for x in struct.unpack_from("<156I",data) if x] + [len(data)]
    if offsets[0]!=624 or any(a>=b for a,b in zip(offsets,offsets[1:])):
        raise ValueError("Unexpected common event table")
    return zip(offsets,offsets[1:])


def inline_titles(data):
    for start,end in sections(data):
        block=data[start:end]
        first=TITLE.search(block)
        if not first:
            continue
        # Later commands in the section refer back to the name "title".
        index=struct.pack("<H",first.start()+4)
        repeat=rb"i\x80[\x01\x02]\0"+re.escape(index)
        calls=[first.end()]+[m.end() for m in re.finditer(repeat,block)]
        direct={}
        alias=set()
        for pos in calls:
            if not block.startswith(ARG,pos):
                raise ValueError("Unexpected title argument")
            val=pos+len(ARG)
            if block.startswith(b"Z\1\0\0",val):
                off=val+4
                direct[off]=block[off:block.index(0,off)]
            elif block.startswith(b"Z\x81\0\0",val):
                alias.add(val)
            elif not block.startswith(b"\x14\0\1\0\0",val):
                raise ValueError("Unknown title operand")
        # Surgery and changing clothes share text between title calls.
        # Ignore values borrowed from flags and other non-title strings.
        for ref in REF.finditer(block):
            target=int.from_bytes(ref[1],"little")
            for off,raw in direct.items():
                if off<=target<=off+len(raw) and (ref.start() not in alias or target!=off):
                    raise ValueError("Title operand used outside a title")
        for off,raw in direct.items():
            yield start+off,raw.decode("cp932")


def replacements(member,data):
    if hashlib.sha256(data).hexdigest()!=DIGEST[member]:
        raise ValueError("Unexpected common script or patch order")
    glossary=labels()
    records=list(inline_titles(data))
    if len(records)!={11142:2,11145:50}[member]:
        raise ValueError("Unexpected event title count")
    for pos,jp in records:
        en=glossary[jp]
        size=len(jp.encode("cp932"))
        if not en or en.strip()!=en or not en.isascii() or not en.isprintable() or len(en)>size:
            raise ValueError((pos,en,size))
        # Preserve the NUL position, command addresses and all branch targets.
        yield pos,en.center(size).encode("ascii")


def translated(member,data):
    result=bytearray(data)
    for pos,raw in replacements(member,data):
        result[pos:pos+len(raw)]=raw
    return bytes(result)


if __name__=="__main__":
    from extract import entries
    from pack import encode
    import request_menu
    import meeting_dates
    from vwf import atlas,measure
    catalog=entries()
    widths=atlas(catalog[10115].path.read_bytes())[1]
    for member in DIGEST:
        entry=catalog[member]
        data=entry.path.read_bytes()
        if member==11145:
            data=request_menu.translated(meeting_dates.translated(member,data))
        new=translated(member,data)
        print([(off,text.strip(),measure(text,widths)) for off,text in inline_titles(new)])
        print(entry.name,len(new),"decoded",len(encode(entry,new)),"on disc")
