"""CS085 shares all five displayed options with later stat operations."""
import collections
import hashlib
import json
from pathlib import Path
import struct
from event_titles import REF


SCRIPTS={
    11143:(1379,"9c1e8a245f7385286313637217ee7faa718969966000e6302f10e4cb871fb79e"),
    11145:(60599,"ef97c0fb13bbb6c99e1b13fd9b8e63cccf7e64b937e9896448adfeab59558f9e"),
}
LABELS=(0,36,84)
OPTIONS=(124,138,152,168,184)
KEYS=("体力","気力","運動力","器用さ","魅力")


def glossary():
    return json.loads(Path("work/glossary/terms.json").read_bytes())


def stats():
    terms=glossary()["terms"]
    return {key:terms[key] for key in KEYS}


def translated(member,data):
    pos,digest=SCRIPTS[member]
    start,end=struct.unpack_from("<II",data,16)
    block=data[start:end]
    if (hashlib.sha256(block).hexdigest()!=digest or
            not data.startswith(b"i\0\7\0select2\0",pos+63) or
            not data.startswith(b"select\0",pos+208)):
        raise ValueError("Unexpected CS085 selector")
    refs=collections.Counter(start+int.from_bytes(m[1],"little")-pos for m in REF.finditer(block))
    if {k:v for k,v in refs.items() if 0<=k<189}!=dict(zip(OPTIONS,(9,9,1,10,1))):
        raise ValueError("Changed CS085 stat references")
    result=bytearray(data)
    labels=glossary()["training_menu"]
    for delta in LABELS+OPTIONS:
        p=pos+delta
        if data[p-4:p]!=b"Z\1\0\0":
            raise ValueError("Expected training literal")
        q=data.index(0,p)
        key=data[p:q].decode("cp932")
        if delta in OPTIONS:
            if key!=KEYS[OPTIONS.index(delta)]:
                raise ValueError("Unexpected training stat")
            continue
        label=labels[key]
        if len(label)!=q-p or not label.isascii() or not label.isprintable():
            raise ValueError("Invalid training label")
        result[p:q]=label.encode()
    return bytes(result)


if __name__=="__main__":
    import meeting_dates,request_menu,event_titles,study_menu,work_menu
    from extract import entries
    from pack import encode
    from vwf import atlas,measure
    catalog=entries()
    widths=atlas(catalog[10115].path.read_bytes())[1]
    for member,(pos,_) in SCRIPTS.items():
        entry=catalog[member]
        data=meeting_dates.translated(member,entry.path.read_bytes())
        if member==11145:
            data=event_titles.translated(member,request_menu.translated(data))
        data=work_menu.translated(member,study_menu.translated(member,data))
        result=translated(member,data)
        print(member,len(result),len(encode(entry,result)))
        for delta in LABELS+OPTIONS:
            p=pos+delta
            key=result[p:result.index(0,p)].decode("cp932")
            label=stats().get(key,key)
            print(p,repr(label),measure(label,widths))
