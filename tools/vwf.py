"""Midori's two 4-bit ASCII sheets and EE glyph advances."""
import struct
import json
import hashlib
import re
from pathlib import Path
from disc import SOURCE
import kerning

BASE = 0xfff00
FONT_IDS = (10114,10115)

# The stock fallback fills the glyph with zero for 8 and stripes otherwise.
# Treat 9 as the same blank. Keep the original cache key, advance, error
# handler for all other missing glyphs, fill loop and register footprint.
TAB_PATCH = {
    0x1a5ca8: ((0x54400075,), (0x54400074,)),  # enter at 1a5e7c
    0x1a5e7c: ((0x24020008,0x14a20003,0x641300f0,0x10000004,0x0000982d),
               (0x24a2fff8,     # addiu v0,a1,-8
                0x2c420002,     # sltiu v0,v0,2
                0x54400005,     # bnezl v0,1a5e9c
                0x0000982d,     # daddu s3,zero,zero (taken only)
                0x641300f0)),   # daddiu s3,zero,0xf0
}


def blank_tab(data,base=BASE,expected=None):
    for addr,(old,new) in TAB_PATCH.items():
        p=addr-base
        packed=struct.pack(f"<{len(new)}I",*new)
        if (len(old)!=len(new) or struct.unpack_from(f"<{len(old)}I",data,p)!=old
                or expected is not None and expected[addr-BASE:addr-BASE+len(packed)]!=packed):
            raise ValueError(f"Unexpected glyph fallback at {addr:#x}")
        data[p:p+len(packed)]=packed


def straight_quote(height, count):
    """Upright ' and " marks from White Chapter. The stock marks lean one way."""
    stem = [[2,4,2]]+[[9,15,9]]*4+[[3,6,3]] if height==18 else [[3,6,3]]+[[12,15,12]]*5+[[4,8,4]]
    gap = [0]*(1 if height==18 else 2)
    return [r+gap+r if count==2 else r for r in stem]


def atlas(src):
    data = bytearray(src)
    w,h = struct.unpack_from("<HH",src,36)
    if src[:4] != b"TIM2" or (w,h) not in [(160,108),(192,144)]:
        raise ValueError("Unexpected atlas")
    cell, height = w//16,h//6
    widths = []
    for i in range(96):
        offsets = [64+((i//16*height+y)*w+i%16*cell)//2 for y in range(height)]
        rows = [[(src[p+x//2] >> ((x%2)*4)) & 15 for x in range(cell)] for p in offsets]
        ink = [x for x in range(cell) if any(r[x] for r in rows)]
        left = min(ink) if ink else 0
        width = min(cell, (max(ink)-left+3) & ~1) if ink else (4 if height == 18 else 6)
        widths.append(width)
        if chr(i+32) in "'\"":
            marks = straight_quote(height, 2 if i==2 else 1)
            rows = [r+[0]*(cell-len(r)) for r in marks]+[[0]*cell]*(height-len(marks))
            left = 0
        for p,r in zip(offsets, rows):
            shifted = r[left:] + [0]*left
            if any(shifted[width:]):
                raise ValueError("Clipping glyph")
            for x in range(0,cell,2):
                data[p+x//2] = shifted[x] | shifted[x+1]<<4
    return bytes(data), widths


def emit(elf, addr, *words):
    struct.pack_into(f"<{len(words)}I",elf,addr-BASE,*words)


def branch(pc, dest):
    return 0x10000000 | ((dest-pc-4)//4 & 0xffff)


def patch(elf, entries):
    blank_tab(elf)
    sheets = {}
    metrics = {}
    for i,size in zip(FONT_IDS,(18,24)):
        sheets[i], metrics[size] = atlas(entries[i].path.read_bytes())
    # The original copy unroll only pays off for >=9 bytes per row.
    # Both ASCII atlases have <=6. Keep the scalar loop and native row stride.
    emit(elf,0x1a5d44,branch(0x1a5d44,0x1a5dd8),0x00003021)  # a2=0
    elf[0x1a5d50-BASE:0x1a5db0-BASE] = bytes(a | b<<4 for a,b in zip(metrics[18],metrics[24]))
    emit(elf,0x1a5e74,branch(0x1a5e74,0x1a5db0),0)
    emit(elf,0x1a5db0,
         0x8e020194,  # lw v0,0x194(s0)  cached ASCII code
         0x3c03001a,  # lui v1,0x1a
         0x00621021,  # addu v0,v1,v0
         0x90525d30,  # lbu s2,table-32(v0)
         0x2a220018,  # slti v0,s1,24  (s1 = glyph height)
         0x3243000f,  # andi v1,s2,15
         0x00129102,  # srl s2,s2,4
         0x0062900b,  # movn s2,v1,v0
         branch(0x1a5dd0,0x1a5f38),0)  # original header stores
    # 217280 already advances by the header. The second sprite path
    # originally advanced by the atlas pitch. v0 still points to the glyph.
    emit(elf,0x267914,0x90480000)  # lbu t0,0(v0)
    emit(elf,0x267934,0xa7b200c0,0xa7a800c8)  # save s2 and variable width
    emit(elf,0x267958,0x87a300c8)  # reload after vector push
    # The menu renderer keeps a separate screen cursor in s4. Advance it
    # by the last sprite's stored width, then kern the pair (tools/kerning.py).
    # As in White Chapter, English ignores the extra tracking at +0x24 and a
    # space is a quarter of the cell, the same 4 or 6 pixels the font measures.
    if struct.unpack_from("<6I",elf,0x2176e8-BASE)!=(0x04610003,0x00032843,0x24630001,0x00032843,0x8ea40024,0x04810003):
        raise ValueError("Unexpected menu spacing code")
    emit(elf,0x2176e8,0x00031883,branch(0x2176ec,0x2178d8),0x0283a021)  # sra v1,2; s4 += v1
    emit(elf,0x217820,0x8ea30014,0x8ea50018,0x00031900,0x00a32821,0x84a5fff8,
         0x08000000|(kerning.HOOK>>2),0x0285a021)  # j kerning; addu s4,s4,a1
    return sheets,metrics


NAME_POOL = 0x393100
NAME_END = 0x3938a8
SUBJECT_POOL = 0x1a5eb0
SUBJECT_END = 0x1a5f10


def names(elf, title):
    """Substitute exact cast, stat and study labels in the menu drawing loop."""
    from study_menu import subjects
    from training_menu import stats
    cast = json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
    table = {b"-1":"Auto"}
    table.update({str(c["id"]).encode():c["en"] for c in cast})
    labels = {jp:table[num] for num,jp in re.findall(rb'c\d+\s+(-?\d+)[,\s]+"([^"]+)"',title)}
    for key,eng in (("3a2c70","Hard-Boiled Penguin"),("3a2ca0","Scipio Numa Bufricola")):
        p = int(key,16)-BASE
        labels[bytes(elf[p:elf.index(0,p)])] = eng
    origin, pool = 0x393000,NAME_POOL
    if any(elf[origin-BASE:0x394a00-BASE]) or len(labels)!=72:
        raise ValueError("Unexpected name pool area")
    for jp,en in stats().items():
        raw=jp.encode("cp932")
        if raw in labels or not en.isascii() or not en.isprintable():
            raise ValueError("Invalid training label")
        labels[raw]=en
    # Byte loads only. The comparison uses the key length, and only the
    # displayed label needs a trailing zero for the renderer's lookahead.
    for jp,eng in labels.items():
        en = eng.encode("ascii")
        if not 0<len(jp)<=29 or not 0<len(en)<24:
            raise ValueError(eng)
        record = bytes((len(jp),len(en)))+jp+en+b"\0"
        if pool+len(record)>=NAME_END:
            raise ValueError("Name pool overflow")
        elf[pool-BASE:pool-BASE+len(record)] = record
        pool+=len(record)
    # The local string uses either inline bytes or a heap pointer. Resolve
    # once, then keep the display pointer in the unused upper half of the
    # return-address slot. No object mutation, allocation or nested calls.
    jump = lambda address: 0x08000000 | (address>>2)
    if hashlib.sha256(elf[0x217668-BASE:0x217690-BASE]).hexdigest()!="dc3e7fcdf80e8419f4ee010924ea9437a7b8def27b63c6d0e810f6e8ebe6b1b4":
        raise ValueError("Unexpected menu pointer setup")
    emit(elf,0x217650,jump(origin),0x00009021)
    emit(elf,0x21765c,0x8fa30078,0x00723021,jump(0x217690),0x90c60000)
    emit(elf,origin,
         0x14800002,0x26a80059,0x8ea80060, # t0 = a0 ? s5+59 : *(s5+60)
         0x3c090039,0x35293100,             # t1 = pool
         0x912a0000,                        # 05  length
         0x11400017,0,                      # 06  sentinel -> 30
         0x1556000e,0x00005821,             # 08  size mismatch -> 23
         0x010b6021,0x012b6821,             # 10  compare bytes
         0x918c0000,0x91ad0002,
         0x158d0008,0x256b0001,             # 14  mismatch -> 23
         0x1576fff9,0,                      # 16  more -> 10
         0x012a4021,0x25080002,0x91360001,  # 18  display pointer, length
         0x10000006,0,                      # 21  matched -> 28
         0x912b0001,0x012a4821,0x012b4821,  # 23  add both lengths
         0x1000ffea,0x25290003,             # 26  next entry -> 05
         jump(0x21765c),0xafa80078,          # 28  save display pointer
         jump(0x21766c),0x00095542)          # 30  srl t2,t1,21 (1 cast, 0 subjects)
    # 217664 jumps past the old pointer setup. Use the skipped instructions
    # after its delay slot to switch tables once. A miss keeps t0 and s6.
    emit(elf,0x21766c,0x11400003,0x3c09001a,  # beqz t2,21767c
         jump(0x393014),0x35295eb0,           # t1 = subject records
         jump(0x393070),0)
    # The blank/error glyph fill has a scalar tail that handles any length.
    # Skip the unrolled loop and keep its full bounds and original stride.
    if hashlib.sha256(elf[0x1a5ea8-BASE:SUBJECT_END-BASE]).hexdigest()!="131aecad775d9f8854b14f64d59427cdc9327803c5de5a79950ca5fe74b5664d":
        raise ValueError("Unexpected blank glyph fill")
    emit(elf,0x1a5ea8,branch(0x1a5ea8,SUBJECT_END),0)
    records=bytearray()
    for jp,en in subjects().items():
        raw=jp.encode("cp932")
        if raw in labels or not 0<len(en)<=len(raw) or not en.isascii() or not en.isprintable():
            raise ValueError("Bad subject label")
        records.extend(bytes((len(raw),len(en)))+raw+en.encode()+b"\0")
    if SUBJECT_POOL+len(records)>=SUBJECT_END:
        raise ValueError("No space for subject sentinel")
    elf[SUBJECT_POOL-BASE:SUBJECT_END-BASE]=records.ljust(SUBJECT_END-SUBJECT_POOL,b"\0")
    # Timed dialogue passes destination X in half cells. Reuse the last
    # sprite's right edge for adjacent glyphs on the same line. Leave the
    # script cursor and timing alone, including original line/page limits.
    for site in (0x1b62c8,0x1b6338,0x1b65ac,0x1b6710,0x242a54,0x242aa0,0x242d70,0x242f38):
        emit(elf,site,0x0c000000 | (0x393080>>2))
    # 243220 registers text effects after pushing a glyph. Its left-aligned
    # branch sets X a second time from the fixed cell count. Keep the X
    # already supplied by 242d70/242f38. Leave the centering branch alone.
    if struct.unpack_from("<I",elf,0x243318-BASE)[0] != 0x0c0864f4:
        raise ValueError("Unexpected dialogue position setter")
    emit(elf,0x243318,0)
    emit(elf,0x393080,
         0x8c840060,                  # 00 a0 = sprite object
         0x10a00010,0,                # 01 X=0 -> 18
         0,0x8c890014,                # 03 full-width names also follow the cursor
         0x1120000c,0x8c8a0018,       # 05 no previous glyph -> 18
         0x00094900,0x01495021,       # 07 end = begin + count * 16
         0x854bfff6,                  # 09 previous Y
         0x15660007,0x954bfff8,       # 10 different row -> 18
         0x2d690019,                  # 12 previous width <=24
         0x11200004,0x8549fff4,       # 13 skip larger sprites
         0x012b4821,0x0125502a,       # 15 previous right < X
         0x012a280b,                  # 17 movn a1,t1,t2
         jump(0x217280),0)


def measure(text, widths):
    return sum(widths[ord(c)-32] for c in text)


if __name__ == "__main__":
    from extract import entries
    from disc import ELF
    _,tables = patch(bytearray((SOURCE/ELF).read_bytes()),entries())
    for size,metrics in tables.items():
        print(size,[(s,measure(s,metrics)) for s in ("ill","WWW","New Game","Continue","Battle Record")])
