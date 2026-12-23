"""Keep the CS069 select2 operand span fixed and preserve its ordinal result."""
import hashlib
import json
from pathlib import Path
import re
import struct


MEMBER = 11145
SECTION = 69
DIGEST = "e562d4792cd203184e9dca13bed49eeb71a4c8dcfce97862aaeacda8feba03f3"
PREFIX = b"\x16\0\1\0\0Z\1\0\0"
START, END = 279599, 279881


def labels():
    return json.loads(Path("work/glossary/terms.json").read_bytes())["request_menu"]


def categories(data):
    first,second=struct.unpack_from("<II",data,4)
    _,marker,choices=data[first:second].partition(b"S375A:\r\n")
    rows=[line.strip().decode("cp932") for line in choices.rstrip(b"\0").splitlines() if line.strip()]
    if not marker or len(rows)!=12:
        raise ValueError("Missing CS069 category list")
    return rows


def unpack(blob):
    values = []
    for _ in range(14):
        if not blob.startswith(PREFIX):
            raise ValueError("Missing CS069 select2 operand")
        value,sep,blob = blob[len(PREFIX):].partition(b"\0")
        if not sep or not value:
            raise ValueError("Missing CS069 string")
        values.append(value.decode("cp932"))
    if blob:
        raise ValueError("Unexpected data after CS069 labels")
    return values


def translated(data):
    start,end = struct.unpack_from("<II",data,SECTION*4)
    section = data[start:end]
    if (start!=279435 or end!=280585 or hashlib.sha256(section).hexdigest()!=DIGEST
            or not data.startswith(b"i\0\x0e\0select2\0",START-12)):
        raise ValueError("Unexpected CS069 selector")
    # The local named index receives select_str. It feeds the message setter.
    # CS069_002 records the numeric select, separately from the displayed value.
    for off,word in ((460,b"index"),(475,b"select_str"),(490,b"set_txtchg"),
                     (510,b"%375A"),(526,b"w\x80\0\0\xcc\x01"),(690,b"select")):
        if not section.startswith(word+(b"" if off==526 else b"\0"),off):
            raise ValueError("Unexpected CS069 binding")
    # Compressed operands can refer to earlier strings by section offset.
    # Reject a reference anywhere into the strings or the separators we move.
    for m in re.finditer(rb"[\x5c\x5a\x62\x66\x69\x77\x79][\x80-\x83].\0(..)",section,re.S):
        if START <= start+int.from_bytes(m[1],"little") < END:
            raise ValueError("Shared CS069 operand")
    menu=labels()
    source=unpack(data[START:END])
    if len(menu)!=14 or set(source)!=menu.keys():
        raise ValueError("CS069 glossary mismatch")
    values=[menu[jp] for jp in source]
    if len(set(values))!=14 or any(not s.isascii() or not s.isprintable() or
            s.strip()!=s or not s or len(s)>limit for s,limit in zip(values,[12,28]+[18]*12)):
        raise ValueError("Unexpected CS069 menu label")
    block=b"".join(PREFIX+v.encode("ascii")+b"\0" for v in values)
    if len(block)!=END-START or unpack(block)!=values:
        raise ValueError("CS069 operand span changed")
    return data[:START]+block+data[END:]


if __name__=="__main__":
    import meeting_dates
    from extract import entries
    from pack import encode
    from vwf import atlas,measure
    catalog=entries()
    entry=catalog[MEMBER]
    data=meeting_dates.translated(MEMBER,entry.path.read_bytes())
    patched=translated(data)
    widths=atlas(catalog[10115].path.read_bytes())[1]
    print([(v,measure(v,widths)) for v in unpack(patched[START:END])])
    print("Decoded",len(patched),"on disc",len(encode(entry,patched)))
