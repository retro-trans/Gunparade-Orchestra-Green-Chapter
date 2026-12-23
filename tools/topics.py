"""Inspect CS001 topic substitutions and speaker widths on the unmodified disc."""
import json
import re
import struct
from functools import lru_cache
from pathlib import Path

from extract import entries, scan


def topic_pairs(data):
    base, end = struct.unpack_from("<II",data)
    if (base,end)!=(624,28421) or data[647:658]!=b"CS_001_001\0":
        raise ValueError("Unexpected CSPCAQA section")
    def strings(lo,hi):
        for m in re.compile(rb"Z[\x01\x81]\0\0").finditer(data,lo,hi):
            pos=m.end()
            if data[m.start()+1]==0x81:
                pos=base+struct.unpack_from("<H",data,pos)[0]
                if pos>=m.start() or data[pos-4:pos]!=b"Z\x01\0\0":
                    raise ValueError("Invalid topic reference")
            yield data[pos:data.index(0,pos,end)].decode("cp932")
    # Two condition lists. The second has an unconditional final fallback.
    normal=list(strings(2854,4421))
    change=list(strings(17572,19008))
    if (len(normal),len(change))!=(60,59):
        raise ValueError("Unexpected number of CS001 topics")
    change.insert(57,normal[57])
    for i in range(0,60,3):
        key,tok,value=normal[i:i+3]
        other,tok2,value2=change[i:i+3]
        if key!=other or tok!="%008B" or tok2!="%009A":
            raise ValueError("Topic bindings changed")
        yield key,value,value2


@lru_cache(maxsize=1)
def widths(english=False):
    catalog=entries()
    pairs=list(topic_pairs(catalog[11145].path.read_bytes()))
    # All topic labels in these two tables are full-width.
    if any(len(s.encode("cp932"))!=2*len(s) for row in pairs for s in row):
        raise ValueError("Recalculate mixed topic widths")
    noun,opening,change=(24*max(map(len,col)) for col in zip(*pairs))
    tokens={"%008A":noun,"%008B":opening,"%009A":change,"%009C":noun}
    if english:
        from vwf import atlas, measure
        from substitutions import labels, TOPIC
        advances=atlas(catalog[10115].path.read_bytes())[1]
        mapping=labels(catalog)
        if any(mapping[term][0]!=TOPIC for group in pairs for term in group):
            raise ValueError("Missing translated topic")
        widest=max(measure(en,advances) for kind,en in mapping.values() if kind==TOPIC)
        tokens=dict.fromkeys(tokens,widest)
    speakers={}
    src=catalog[10969]
    for r in scan(src,src.path.read_bytes()):
        if r["kind"]!="dialogue" or not any(t in r["controls"] for t in ("%008C","%009B")):
            continue
        voice=int(r["voice"].strip(","))
        # Named voice numbering restarts at 101, 201 and 301 per chapter.
        actor=None
        for first,limit,offset in ((101,122,0),(201,222,22),(301,325,44)):
            if first<=voice<=limit:
                actor=voice-first+offset
        if voice in (13,14):
            actor={13:25,14:17}[voice]
        speakers[r["id"]]=actor
    return tokens,speakers


if __name__=="__main__":
    glossary=json.loads(Path("work/glossary/topics.json").read_bytes())
    pairs=list(topic_pairs(entries()[11145].path.read_bytes()))
    if list(glossary)!=[r[0] for r in pairs]:
        raise ValueError("Unexpected glossary order or key")
    for key,a,b in pairs:
        print(glossary[key],len(key)*24,len(a)*24,len(b)*24)
    tokens,actors=widths()
    print(tokens,len(actors),"speaker rows",sum(a is None for a in actors.values()),"generic")
    print("English display widths",widths(True)[0])
