"""CS105 uses the selected skill text as a key and a separate caption suffix."""
import hashlib

from event_titles import REF, sections
from training_menu import glossary,stats

MEMBER=11145
START,END=56427,59313
SHA="f02b89a1c08441ad5923b4a6f79ad874f286356b7255bcbbee984ab1bf15f7f4"
PROMPTS=(56666,56686,56726,56744)
SKILLS=tuple(range(56854,57093,14))
STATS=(57515,57529,57543,57559,57573,57589,57607,57625,57647)
RESULTS=(57772,57890,58008,58128,58246,58366,58488,58610,58699)


def field(data,p):
    if not data.startswith(b"Z\1\0\0",p-4):
        raise ValueError(f"Expected CS105 literal at {p}")
    return data[p:data.index(0,p,END)].decode("cp932")


def edits(data):
    block=data[START:END]
    if (START,END) not in sections(data) or hashlib.sha256(block).hexdigest()!=SHA:
        raise ValueError("Unexpected CS105 section")
    refs=[(START+m.start(),START+int.from_bytes(m[1],"little")) for m in REF.finditer(block)]
    words=glossary()
    labels=words["training_orders"]
    terms={**stats(),**words["study_menu"]}
    values={p:labels[field(data,p)] for p in PROMPTS}
    suffix=labels[field(data,57203)+field(data,57212)]
    if not 4<len(suffix)<=10:
        raise ValueError("Expected a two-part training suffix")
    values.update({57203:suffix[:4],57212:suffix[4:]})
    for key,p in zip(STATS,RESULTS):
        stat=field(data,key)
        if not field(data,p).startswith(stat):
            raise ValueError("Unexpected CS105 result")
        values[p]=terms[stat]
    shared={56666:[56828,57489],56686:[56839,57500]}
    for p,s in values.items():
        q=data.index(0,p,END)
        if ([(src,dst) for src,dst in refs if p<=dst<=q]!=[(src,p) for src in shared.get(p,[])]
                or not s.isprintable() or "%" in s or not 0<len(s)<=q-p):
            raise ValueError(f"Invalid CS105 label at {p}")
        yield p,q,s.encode("ascii").ljust(q-p)


def translated(data):
    result=bytearray(data)
    for p,q,value in edits(data):
        result[p:q]=value
    return bytes(result)


def options(data):
    suffix=field(data,57203)+field(data,57212)
    return [field(data,p)+suffix for p in SKILLS]+[field(data,p) for p in RESULTS]


if __name__=="__main__":
    from extract import entries
    from vwf import atlas,measure
    catalog=entries()
    raw=catalog[MEMBER].path.read_bytes()
    widths=atlas(catalog[10115].path.read_bytes())[1]
    result=translated(raw)
    for p,q,value in edits(raw):
        print(p,field(raw,p),repr(field(result,p)),measure(field(result,p),widths))
    print("Skill example",repr(options(result)[0]))
