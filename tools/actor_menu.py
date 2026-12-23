"""Localize common event act_select prompts outside the CS090 wager block."""
import json
from pathlib import Path
import re

from event_titles import ARG, REF, sections


CALL=re.compile(rb"i\0[\x01\x03\x05]\0act_select\0"+ARG+rb"Z\x01\0\0")
SCRIPTS={
    11143:{252391:18},
    11145:{170846:91,172205:106,174416:107,229910:90,276134:156,
           740382:164,907825:52,913152:58,914789:59}
}
HOSPITAL=(740217,740249,740273)


def labels():
    return json.loads(Path("work/glossary/terms.json").read_bytes())["actor_menu"]


def edits(member,data):
    found={}
    words=labels()
    for a,b in sections(data):
        block=data[a:b]
        for call in CALL.finditer(block):
            pos=a+call.end()
            scene=SCRIPTS[member][pos]
            found[pos]=scene
            if not block.startswith(f"CS_{scene:03}_001\0".encode(),23):
                raise ValueError("Unexpected act_select caller")
            if scene==90:
                continue  # wager_menu owns this prompt
            refs={a+int.from_bytes(m[1],"little") for m in REF.finditer(block)}
            fields=[pos]
            if scene==164:
                # The title doubles as a location key in two commands.
                if (not data.startswith(b"i\0\4\0select\0",740183) or
                        740203 not in refs or not data.startswith("病院\0".encode("cp932"),740203)):
                    raise ValueError("Unexpected hospital selector")
                fields=[*HOSPITAL,pos]
            for p in fields:
                q=data.index(0,p,b)
                if not data.startswith(ARG+b"Z\1\0\0",p-9) or any(p<=x<=q for x in refs):
                    raise ValueError(f"Shared selector operand at {p}")
                label=words.get(data[p:q].decode("cp932"))
                if label is None:
                    raise ValueError(f"Unknown selector prompt at {p}")
                if not label.isprintable() or "%" in label or not 0<len(label)<=q-p:
                    raise ValueError(f"Invalid selector label at {p}")
                yield p,q,label.encode("ascii").ljust(q-p)
    if found!=SCRIPTS[member] or data.count(b"act_select\0")!=len(found):
        raise ValueError("Changed act_select inventory")


def translated(member,data):
    result=bytearray(data)
    for p,q,value in edits(member,data):
        result[p:q]=value
    return bytes(result)


if __name__=="__main__":
    from extract import entries
    from vwf import atlas,measure
    import wager_menu
    catalog=entries()
    widths=atlas(catalog[10115].path.read_bytes())[1]
    for member in SCRIPTS:
        data=wager_menu.translated(member,catalog[member].path.read_bytes())
        for p,q,value in edits(member,data):
            print(member,p,q,repr(value.decode()),measure(value.decode(),widths))
