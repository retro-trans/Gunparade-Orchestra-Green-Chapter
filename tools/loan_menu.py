"""Patch the two CS101 loan selectors, preserving the shared question."""
import hashlib
import json
from pathlib import Path

from event_titles import ARG, REF, sections


SCRIPTS={
    11143:(117187,118762,"9b4eaa74621368084e4cd181ba40ed455dfd03d6c44c65e9483df73b20c51a05",
           (117790,117822,117842,117882,117930)),
    11145:(175612,176860,"0defd2efa14a5e992eda092decc847a7d7e711915392846e0a94890192bab65c",
           (175750,))
}


def labels():
    return json.loads(Path("work/glossary/terms.json").read_bytes())["loan_menu"]


def edits(member,data):
    a,b,digest,positions=SCRIPTS[member]
    block=data[a:b]
    if (a,b) not in sections(data) or hashlib.sha256(block).hexdigest()!=digest:
        raise ValueError("Unexpected CS101 script")
    refs=[(a+m.start(),a+int.from_bytes(m[1],"little")) for m in REF.finditer(block)]
    words=labels()
    for p in positions:
        q=data.index(0,p,b)
        expected=[117904,117942] if p==117842 else []
        if ([src for src,dst in refs if p<=dst<=q]!=expected or
                any(dst!=p for src,dst in refs if src in expected) or
                not data.startswith(ARG+b"Z\1\0\0",p-9)):
            raise ValueError(f"Unexpected loan operand at {p}")
        en=words[data[p:q].decode("cp932")]
        if not en.isprintable() or "%" in en or not 0<len(en)<=q-p:
            raise ValueError(f"Invalid loan label at {p}")
        yield p,q,en.encode("ascii").ljust(q-p)


def translated(member,data):
    result=bytearray(data)
    for p,q,value in edits(member,data):
        result[p:q]=value
    return bytes(result)


if __name__=="__main__":
    from extract import entries
    from vwf import atlas,measure
    catalog=entries()
    widths=atlas(catalog[10115].path.read_bytes())[1]
    for member in SCRIPTS:
        raw=catalog[member].path.read_bytes()
        for p,q,value in edits(member,raw):
            print(member,p,q,raw[p:q].decode("cp932"),repr(value.decode()),measure(value.decode(),widths))
