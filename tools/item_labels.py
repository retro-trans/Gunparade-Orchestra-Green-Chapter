"""Item names at display time. All gameplay and save keys remain unchanged."""
import json
import struct
from functools import lru_cache
from pathlib import Path

from font_storage import FONTS,attach
from gifts import records
from substitutions import SITE,SET_TEXT,START
from vwf import BASE,NAME_POOL,NAME_END,atlas,measure,emit

# Item selection, random gifts, wagers, giving, trading and requesting items.
TOKENS=("%205A","%191A","%206A","%206B","%200A","%200B",
        "%405A","%406C","%391B","%090C","%185K","%185L")
MAGIC={10118:b"GPN1",10119:b"GPI1"}
BUCKETS=128


@lru_cache(maxsize=1)
def labels():
    return {int(k):v for k,v in json.loads(Path("work/glossary/item_labels.json").read_bytes()).items()}


def bucket(raw):
    h=0
    for c in raw:
        h=(33*h+c)%BUCKETS
    return h


def read_labels(data):
    """Read a rebuilt 24-pixel font and verify the complete label table."""
    offset=FONTS[10119][1]
    if data[offset:offset+4]!=MAGIC[10119]:
        raise ValueError("No English item table")
    body=data[offset+4:]
    result={}
    for h,pos in enumerate(struct.unpack_from("<128H",body)):
        while body[pos]:
            length=body[pos]>>1
            i=body[pos+1]+256*(body[pos]&1)
            if i in result or body[pos+2+length]:
                raise ValueError("Invalid item label")
            result[i]=body[pos+2:pos+2+length].decode("ascii")
            pos+=length+3
    if result!=labels():
        raise ValueError("Item labels differ from glossary")
    return result


def payload(catalog):
    rows=records(catalog[11168].path.read_bytes())
    widths=atlas(catalog[10115].path.read_bytes())[1]
    names=labels()
    if (set(names)!={i for kind,i,*_ in rows if kind!=-1} or
            len(set(names.values()))!=436 or len({r[2] for r in rows})!=489):
        raise ValueError("Incomplete or ambiguous item names")
    groups=[bytearray() for _ in range(BUCKETS)]
    for index,(kind,i,jp,_,_) in enumerate(rows):
        if index!=i:
            raise ValueError("Item order changed")
        if kind==-1:
            continue
        raw=jp.encode("cp932")
        label=names[i].encode("ascii")
        if (not 1<=len(label)<=31 or not 2<=len(raw)<=30 or
                not names[i].isprintable() or "%" in names[i] or measure(names[i],widths)>166):
            raise ValueError((i,jp,names[i]))
        group=groups[bucket(raw)]
        group.extend(bytes([2*len(label)+(i>>8),i&255])+label+b"\0")
    out=bytearray(2*BUCKETS)
    for h,group in enumerate(groups):
        struct.pack_into("<H",out,2*h,len(out))
        out.extend(group+b"\0")
    return bytes(out)


def jump(addr):
    return 0x08000000|(addr>>2)


def program():
    # A small non-calling routine in the former menu string pool. Source
    # strings are borrowed until the original setter copies the chosen bytes.
    words=[]
    marks={}
    branches=[]
    def mark(key):
        marks[key]=NAME_POOL+len(words)*4
    def put(*instructions):
        words.extend(instructions)
    def branch(op,key,delay=0):
        branches.append((len(words),key))
        put(op,delay)
    def ptr(member,fail):
        # gp-77b0 -> main, +1a0/+1a4 -> font instance, +10 -> font data.
        # Result in t1. Keep t0 (original menu string) intact on any miss.
        size,offset,_=FONTS[member]
        magic=int.from_bytes(MAGIC[member],"little")
        put(0x8f898850)
        branch(0x11200000,fail)
        put(0x8d2901a0 if member==10119 else 0x8d2901a4)
        branch(0x11200000,fail)
        put(0x8d290010)
        branch(0x11200000,fail)
        put(0x8d2a0008,0x3c0b0000|(size>>16),0x356b0000|(size&65535))
        branch(0x154b0000,fail)
        put(0x3c0b0000|(offset>>16),0x356b0000|(offset&65535),0x012b4821,
            0x8d2a0000,0x3c0b0000|(magic>>16),0x356b0000|(magic&65535))
        branch(0x154b0000,fail,0x25290004)
    mark("names")
    ptr(10118,"subjects")
    put(jump(0x393014),0)
    mark("subjects")
    put(jump(0x21766c),0x240a0001)
    mark("menu")
    # t0 is the string pointer, a2 its length, a3 where to go on: with t0
    # and s6 = the English and its length on a hit, both unchanged on a miss.
    put(0x34e73070)                           # ori a3,a3,0x3070 after the hook's lui
    branch(0x10000000,"lookup",0x02c03021)    # move a2,s6
    mark("dialogue")
    # Match the complete five-byte substitution code, including its length.
    put(0x8c880000,0x94890004)
    for token in TOKENS:
        head,tail=struct.unpack("<IH",bytes([10])+token.encode())
        put(0x3c0a0000|(head>>16),0x354a0000|(head&65535),0x010a5026,
            0x392b0000|tail,0x014b5025)
        branch(0x11400000,"matched")
    mark("old")
    put(jump(START),0)
    mark("matched")
    put(0x24070000,0x90a60000,0x30ca0001)    # a3 = 0: a string object in a1
    branch(0x15400000,"external",0x24a80001)
    branch(0x10000000,"lookup",0x00063042)
    mark("external")
    put(0x8ca60004,0x8ca80008)
    mark("lookup")
    put(0x24c9fffe,0x2d29001d)               # 2..30 bytes
    branch(0x11200000,"miss")
    ptr(10119,"miss")
    # Hash all bytes. Keys may have odd lengths or start with ASCII.
    put(0x00005021,0x00005821)              # t2 = h, t3 = i
    mark("hash")
    put(0x010b6021,0x918c0000,0x000a6940,0x014d5021,0x014c5021,0x256b0001)
    branch(0x1566_0000,"hash",0x314a007f)
    put(0x000a5040,0x012a5021,0x954a0000,0x012a4821)
    # gp-77c8 -> data manager, +618 -> vector of item pointers.
    put(0x8f8a8838)
    branch(0x11400000,"miss")
    put(0x8d4a0618)
    branch(0x11400000,"miss")
    put(0x8d4b0004,0x240c01e9)
    branch(0x156c0000,"miss",0x8d4a0008)
    branch(0x11400000,"miss")
    mark("entry")
    # t1 = record, t2 = item array, t3 = label size, t4 = item pointer.
    put(0x912b0000)
    branch(0x11600000,"miss")
    put(0x316c0001,0x000c6200,0x912d0001,0x018d6025,0x2d8d01e9)
    branch(0x11a00000,"miss",0x000b5842)
    put(0x000c6080,0x014c6021,0x8d8c0000)
    branch(0x11800000,"miss")
    put(0x918d0008,0x31ae0001)
    branch(0x15c00000,"long",0x258f0009)
    branch(0x10000000,"check",0x000d6842)
    mark("long")
    put(0x8d8d000c,0x8d8f0010)
    mark("check")
    branch(0x15a60000,"next",0x00006821)
    branch(0x11e00000,"miss")
    mark("byte")
    put(0x010d6021,0x01ed7021,0x918c0000,0x91ce0000)
    branch(0x158e0000,"next",0x25ad0001)
    branch(0x15a60000,"byte")
    branch(0x14e00000,"show",0x25280002)     # t0 = English bytes
    # Reuse dead temporary at sp+20 as in substitutions.patch_display.
    put(0x27a50020,0x24090021,0xaca90000,0xacab0004,jump(SET_TEXT),0xaca80008)
    mark("show")
    put(0x00e00008,0x0160b021)                # jr a3 / move s6,t3
    mark("next")
    put(0x012b4821)
    branch(0x10000000,"entry",0x25290003)
    mark("miss")
    branch(0x10e00000,"old")
    put(0x00e00008,0)                         # jr a3
    for pos,key in branches:
        words[pos]|=((marks[key]-NAME_POOL)//4-pos-1)&65535
    if NAME_POOL+len(words)*4>=NAME_END:
        raise ValueError("Item code overflow")
    return words,marks


def patch(elf,catalog):
    if (struct.unpack_from("<I",elf,SITE-BASE)[0]!=jump(START)|0x04000000 or
            struct.unpack_from("<II",elf,0x39300c-BASE)!=(0x3c090039,0x35293100) or
            struct.unpack_from("<II",elf,0x21767c-BASE)!=(jump(0x393070),0)):
        raise ValueError("Expected the original menu and substitution patches")
    names=bytes(elf[NAME_POOL-BASE:NAME_END-BASE])
    if not names[0] or names[-1]:
        raise ValueError("Missing menu data")
    assets={i:attach(i,catalog[i].path.read_bytes(),MAGIC[i]+body)
            for i,body in ((10118,names),(10119,payload(catalog)))}
    words,marks=program()
    elf[NAME_POOL-BASE:NAME_END-BASE]=bytes(len(names))
    emit(elf,NAME_POOL,*words)
    emit(elf,0x39300c,jump(marks["names"]),0)
    emit(elf,0x21767c,jump(marks["menu"]),0x3c070039)    # lui a3,0x39
    emit(elf,SITE,jump(marks["dialogue"])|0x04000000)
    return assets


if __name__=="__main__":
    from extract import entries
    catalog=entries()
    body=payload(catalog)
    words,marks=program()
    print("Program",len(words)*4,"bytes",marks)
    print("Item table",len(body),"bytes",len(labels()),"entries")
    for kind,i,jp,_,_ in records(catalog[11168].path.read_bytes()):
        if i in (0,7,178,287,417,488):
            print(i,jp,labels().get(i))
