"""CS083 uses the selected subject as a parameter name. Only draw it in English."""
import hashlib
import json
from pathlib import Path
import struct
from event_titles import REF


SCRIPTS = {
    11143: (12498,"07297f53c36779e5153998bed981354c99acb185e621358bae616f92697975a0"),
    11145: (72313,"6e4c6f4fac96f06285c716b59f7120cfe3be6ea81ba51fb6c43f84fa3d0e6dfa"),
}
OFFSETS = (0,36,84,124,142,160,182)
CHOICES = ("軍事知識","世界知識","ゴシップ知識","歴史知識")


def labels():
    return json.loads(Path("work/glossary/terms.json").read_bytes())["study_menu"]


def subjects():
    words=labels()
    return {key:words[key] for key in CHOICES}


def translated(member,data):
    pos,digest=SCRIPTS[member]
    start,end=struct.unpack_from("<II",data,20)
    block=data[start:end]
    if (hashlib.sha256(block).hexdigest()!=digest or
            not data.startswith(b"i\0\6\0select2\0",pos+63) or
            not data.startswith(b"param_name\0",pos+205) or
            not data.startswith(b"select_str\0",pos+225)):
        raise ValueError("Unexpected CS083 study selector")
    for match in REF.finditer(block):
        if pos<=start+int.from_bytes(match[1],"little")<pos+99:
            raise ValueError("Shared operand in study prompt")
    words=labels()
    result=bytearray(data)
    for i,delta in enumerate(OFFSETS):
        p=pos+delta
        if data[p-4:p]!=b"Z\1\0\0":
            raise ValueError("Expected a literal")
        q=data.index(0,p)
        jp=data[p:q].decode("cp932")
        if i>=3:
            if jp!=CHOICES[i-3]:
                raise ValueError("Changed study parameter")
            continue
        text=words[jp]
        if len(text)!=q-p or not text.isprintable() or not text.isascii():
            raise ValueError("Study prompt extent changed")
        result[p:q]=text.encode()
    return bytes(result)


if __name__=="__main__":
    import meeting_dates,request_menu,event_titles
    from extract import entries
    from pack import encode
    from vwf import atlas,measure
    catalog=entries()
    metrics=atlas(catalog[10115].path.read_bytes())[1]
    for member,(p,_) in SCRIPTS.items():
        entry=catalog[member]
        script=meeting_dates.translated(member,entry.path.read_bytes())
        if member==11145:
            script=event_titles.translated(member,request_menu.translated(script))
        patched=translated(member,script)
        print(member,len(patched),len(encode(entry,patched)))
        for delta in OFFSETS:
            word=patched[p+delta:patched.index(0,p+delta)].decode("cp932")
            label=subjects().get(word,word)
            print(p+delta,label,measure(label,metrics))
