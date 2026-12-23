"""Edit only choice arguments in indexed scenario programs, leaving the keys alone."""
import hashlib
import re
import struct
from build import load, apply_edits
from cast_names import glossary
from extract import parts
from inventory import safe
from remaining import CALL, QUOTED, REAL
from vwf import BASE, measure

SCRIPTS = (10287,10306,10308,10325,10375,10377,10429,10432,10448,10449,
           10451,10453,10457,10561,10563,10565,10576,10610,10617,10624,
           10642,10658,10674,10676,10686,10701,10713,10730,10759,10812,
           10852,10855,10868,10885,10887,10902,10904,10909,10917,10919,10921)
DIGEST = "d885e711eab0db5a8c28f1922b6c21a88ae0b9ee83766b297fa4cf4bf0dc2772"
MENU = 10
WIDTHS = (0x20445c,0x204544,0x204cd8,0x20539c,0x205244,0x2052e4)
OVERLAY = "OVL_FREE.BIN"
OFFSETS = (0x9492c,0x94c44,0xaa81c,0xaaa1c,0xae1d8)


def widen(elf,base=BASE):
    """The menu doubles its full-width character count for the byte limit."""
    for addr in WIDTHS:
        # The two overloads receive the same value in different registers.
        op,call = ((0x2406000a,0x0c083e0c) if addr in WIDTHS[:4]
                   else (0x2407000a,0x0c083e34))
        if struct.unpack_from("<II",elf,addr-base)!=(op,call):
            raise ValueError(f"Unexpected menu width call at {addr:#x}")
        elf[addr-base]=17


def free_menu(data):
    """Free-roam scripts call the same menu through the wrapper at 0x204340."""
    if hashlib.sha256(data).hexdigest()!="ecad59737722866f427c6f5c5f90179be036ddd035e67a2ff877dbc1594c1c91":
        raise ValueError("Unexpected free-roam overlay")
    out=bytearray(data)
    for off in OFFSETS:
        if struct.unpack_from("<II",data,off)!=(0x2407000a,0x0c0810d0):
            raise ValueError(f"Unexpected overlay menu call at {off:#x}")
        out[off]=17
    return bytes(out)


def layout(data):
    if hashlib.sha256(data).hexdigest()!="819e052cd4826847f8c784d115cb6988e1fcc8e8e92bcf00d706c9ec8accbe56":
        raise ValueError("Unexpected selection widget")
    return (data.replace(b"size\t234,",b"size\t402,").replace(b"pos\t250,0",b"pos\t418,0")
            .replace(b"textsize 21",b"textsize 35"))


def members(read,widths):
    raw={i:read(i) for i in SCRIPTS}
    if hashlib.sha256(b"".join(raw.values())).hexdigest()!=DIGEST:
        raise ValueError("Unexpected scenario menu inputs")
    en=load("scenario_choices")
    if set(en)!=set(map(str,range(70))):
        raise ValueError("Incomplete scenario menu")
    for n,s in en.items():
        if not safe(s) or len(s)>34 or measure(s,widths)>320:
            raise ValueError(f"Bad scenario choice {n}: {s}")
    result={MENU:layout(read(MENU))}
    ids={}
    count=0
    for i,data in raw.items():
        sections={}
        prompts=0
        for lo,hi in parts(data):
            text=data[lo:hi].decode("cp932")
            clean=re.sub(r"#[^\n]*",lambda m:" "*len(m[0]),text)
            edits=[]
            for m in CALL.finditer(clean):
                for q in QUOTED.finditer(m[2]):
                    if REAL.search(q[1]):
                        n=ids.setdefault(q[1],len(ids))
                        edits.append((m.start(2)+q.start(1),m.start(2)+q.end(1),en[str(n)]))
                        count+=1
            # All four opening scenes introduce the Countess as the teacher.
            # Only the menu heading changes. The script still uses cast2/3.
            for m in re.finditer(r'mess0([01])\s*=\s*(cast[23]\s*\+\s*"[^"]+")',clean):
                label=f'"{glossary()["伯爵"]}"' if m[1]=="0" else '"What\'s your first impression?"'
                edits.append((m.start(2),m.end(2),label))
                prompts+=1
            if edits:
                for a,b,s in sorted(edits,reverse=True):
                    text=text[:a]+s+text[b:]
                sections[lo]=(hi-lo,text.encode("cp932"))
        if not sections or prompts!=(4 if i in (10287,10610) else 0):
            raise ValueError(f"Unexpected prompts in {i}")
        result[i]=apply_edits(data,sections,indexed=True)
    if count!=156 or len(ids)!=70:
        raise ValueError((count,len(ids)))
    print("Scenario choices",count,"in",len(raw),"scripts")
    return result


if __name__=="__main__":
    from extract import entries
    from vwf import atlas
    from build import grow
    catalog=entries()
    result=members(lambda i:catalog[i].path.read_bytes(),atlas(catalog[10115].path.read_bytes())[1])
    for i,data in result.items():
        e=catalog[i]
        blob,_=grow(e,data)
        if len(blob)>e.stored or i in (MENU,10287,10610):
            print(i,e.name,len(data),e.stored,"->",len(blob))
