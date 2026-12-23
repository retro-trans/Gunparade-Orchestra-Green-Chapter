"""Translate CS084 jobsite labels and result messages, keeping shared operands."""
import hashlib
import json
from pathlib import Path
import struct


SCRIPTS = {
    11143: ("1a1c3e4380875bd2bce05e3176e0979dea8d5cea4a4f6c857b49de80a99b639e",
            (1730,1946,2146,4285,4480,4669)),
    11145: ("1fd1d4d4a575a9832cba8ef44cd174ece77011b600cccda686decc6afcaa02a4",
            (1980,2196,2396,4535,4730,4919)),
}
LABELS = (512,601,625)
GAINS = ((4,4),(3,3),(2,2),(4,2),(3,1),(2,0))


def edits(member,data):
    words=json.loads(Path("work/glossary/terms.json").read_bytes())["work_menu"]
    start,end=struct.unpack_from("<II",data,24)
    digest,offsets=SCRIPTS[member]
    if hashlib.sha256(data[start:end]).hexdigest()!=digest:
        raise ValueError("Unexpected CS084 script")
    for off,gain in zip(LABELS+offsets,(None,None,None)+GAINS):
        p=start+off
        if data[p-4:p]!=b"Z\1\0\0":
            raise ValueError("Expected literal operand")
        q=data.index(0,p)
        source=data[p:q].decode("cp932")
        if gain is None:
            text=words[source]
        else:
            d,m=gain
            if tuple(int(c) for c in source if c.isdecimal())!=gain or "％" not in source:
                raise ValueError("Unexpected work result")
            unit="point" if m==1 else "points"
            text=f"All {words['耐久力']} +{d}％ or all {words['補正値']} +{m} {unit}"
        encoded=text.encode("cp932").ljust(q-p)
        if len(encoded)!=q-p or not text.isprintable() or "%" in text:
            raise ValueError("Invalid CS084 message")
        yield p,q,encoded


def translated(member,data):
    result=bytearray(data)
    for p,q,value in edits(member,data):
        result[p:q]=value
    return bytes(result)


if __name__=="__main__":
    import meeting_dates,request_menu,event_titles,study_menu
    from extract import entries
    from pack import encode
    from vwf import atlas,measure
    catalog=entries()
    widths=atlas(catalog[10115].path.read_bytes())[1]
    for member in SCRIPTS:
        entry=catalog[member]
        data=meeting_dates.translated(member,entry.path.read_bytes())
        if member==11145:
            data=event_titles.translated(member,request_menu.translated(data))
        data=study_menu.translated(member,data)
        result=translated(member,data)
        print(member,len(result),len(encode(entry,result)))
        for p,q,v in edits(member,data):
            label=v.decode("cp932")
            print(p,q-p,repr(label),measure(label.replace("％",""),widths)+24*label.count("％"))
