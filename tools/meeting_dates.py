"""Inspect the two CS044 weekday selectors and translate only display operands."""
import hashlib
import json
from pathlib import Path
import struct


SELECTORS = {
    11143:(3611,"f34a2c189d4bad55fccb681ec1491aac3fcd53428bc564c666e613ecc2b81ceb"),
    11145:(3688,"759252652cbbe56ff3a301f94d1e95a922f327908a5dc48575100a33deabd312"),
}
DATE = ["%003A","%003B","%003C"]


def operands(member, data):
    start,end = struct.unpack_from("<II",data,76*4)
    section = data[start:end]
    week,digest = SELECTORS[member]
    if hashlib.sha256(section).hexdigest()!=digest:
        raise ValueError("Unexpected CS044 selector")
    setter = section.index(b"set_txtchg\0")
    for key,variable in zip(DATE, (b"mon", b"day", b"week_day")):
        pos = section.index(key.encode()+b"\0")
        if (struct.unpack_from("<H",section,pos-11)[0]!=setter or
                section[pos+16:pos+20]!=b"w\x80\0\0" or
                struct.unpack_from("<H",section,pos+20)[0]!=section.index(variable+b"\0")):
            raise ValueError(key)
    labels = json.loads(Path("work/glossary/terms.json").read_bytes())["weekdays_short"]
    for delta,day in zip((13,73,133,193,253,313,341),"月火水木金土日"):
        off = week+delta
        code = labels[day].encode("ascii")
        if (len(code)!=2 or not code.isalpha() or
                section[off-4:off+3]!=b"Z\1\0\0"+day.encode("cp932")+b"\0" or
                struct.pack("<H",off) in section):
            raise ValueError("Expected unshared two-byte weekday operand")
        yield start+off,code


def translated(member, data):
    out = bytearray(data)
    for off,label in operands(member,data):
        out[off:off+2]=label
    return bytes(out)


if __name__=="__main__":
    from extract import entries
    from pack import encode
    src=entries()
    for index in SELECTORS:
        e=src[index]
        data=e.path.read_bytes()
        print(e.name,list(operands(index,data)),flush=True)
        print("On disc",len(encode(e,translated(index,data))))
