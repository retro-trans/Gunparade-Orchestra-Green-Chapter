"""Localize the CS090 picker and its follow-up prompts in place."""
import hashlib
import json
from pathlib import Path
from event_titles import ARG, REF, sections


SCRIPTS = {
    11143: (118762, "733a68d93d001d0e8d9efb3cd8cba790f6486d729754fce722f3b2ed8d62cb13", (121028,)),
    11145: (229097, "bed24e5f4ac5f88bce23b7598a2aebf5e51579196e46f3168ae016e74cf4d5c5",
            (229612,229910)),
}
FIRST, END = 229330, 229405
SEP = b"\0"+ARG+b"Z\1\0\0"


def labels():
    return json.loads(Path("work/glossary/terms.json").read_bytes())["wager_menu"]


def edits(member,data):
    start,digest,prompts=SCRIPTS[member]
    block=data[start:dict(sections(data))[start]]
    if hashlib.sha256(block).hexdigest()!=digest:
        raise ValueError("Unexpected CS090 script")
    refs={start+int.from_bytes(m[1],"little") for m in REF.finditer(block)}
    words=labels()
    def label(raw):
        text=words[raw.decode("cp932")]
        if not text or not text.isprintable() or "%" in text:
            raise ValueError("Invalid wager label")
        return text.encode("ascii")
    # The NPC script compares literals directly. Only the player menu
    # branches on numeric indexes and permits translating its choices.
    if member==11145:
        fields=data[FIRST:END-1].split(SEP)
        if (len(fields)!=4 or data[END-1]!=0 or
                not data.startswith(b"i\0\4\0select2\0"+SEP[1:],229309) or
                any(FIRST<=p<END for p in refs)):
            raise ValueError("Unexpected wager options")
        packed=SEP.join(map(label,fields))+b"\0"
        if len(packed)!=END-FIRST:
            raise ValueError("Changed wager selector size")
        yield FIRST,END,packed
    for p in prompts:
        q=data.index(0,p)
        if data[p-4:p]!=b"Z\1\0\0" or any(p<=r<=q for r in refs):
            raise ValueError("Shared wager prompt")
        raw=label(data[p:q])
        if len(raw)>q-p:
            raise ValueError("Wager prompt too long")
        yield p,q,raw.ljust(q-p)


def translated(member,data):
    result=bytearray(data)
    for p,q,value in edits(member,data):
        result[p:q]=value
    return bytes(result)


if __name__=="__main__":
    from disc import Disc
    from pack import encode
    from vwf import atlas,measure
    disc=Disc()
    widths=atlas(disc.asset(disc.entries[10115]))[1]
    for member in SCRIPTS:
        entry=disc.entries[member]
        data=disc.asset(entry)
        result=translated(member,data)
        print(member,len(result),len(encode(entry,result)))
        for p,q,v in edits(member,data):
            for raw in v.rstrip(b"\0").split(SEP):
                print(p,q,repr(raw.decode()),measure(raw.decode(),widths))
    disc.close()
