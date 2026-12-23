"""Inspect resident PS2 text sprite lists in a PCSX2 savestate without writes."""
import argparse
import re
import struct
from debug import ram

SPRITE = struct.Struct("<6hf")


def find_lists(mem):
    # Candidate text objects have count, vector, dimensions, and font
    # stride fields. Random data can match individual fields, so check all.
    for m in re.finditer(rb"(?:\x12|\x18)\0\0\0(?:\x0a|\x0c)\0\0\0(?:\x12|\x18)\0\0\0", mem):
        p = m.start()-0x40
        if p<0 or p%4:
            continue
        capacity,n,address,width,height = struct.unpack_from("<5I",mem,p+0x10)
        if not (1 <= n <= capacity <= 8192 and 4 <= width <= 2048 and 4 <= height <= 2048):
            continue
        if not (0x100000<=address<=len(mem)-n*16 and address%4==0):
            continue
        glyphs = list(SPRITE.iter_unpack(mem[address:address+n*16]))
        if not all(0 < g[4] <= 32 and abs(g[2]) < 4096 and abs(g[3]) < 4096 for g in glyphs):
            continue
        yield p,address,width,height,glyphs


def lines(glyphs):
    # Screen destination coordinates, distinct from texture UVs in fields 0,1.
    line = []
    for g in glyphs:
        if line and (g[3] != line[-1][3] or g[2]<line[-1][2]):
            yield line
            line=[]
        line.append(g)
    if line:
        yield line


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("state")
    parser.add_argument("--object",type=lambda x:int(x,0))
    args = parser.parse_args()
    for obj,addr,w,h,glyphs in find_lists(ram(args.state)):
        if args.object is not None and obj!=args.object:
            continue
        print(f"object {obj:#x} sprites {addr:#x} size {w}x{h} count {len(glyphs)}")
        for line in lines(glyphs):
            gaps = [b[2]-a[2]-a[4] for a,b in zip(line,line[1:])]
            print(f"  y={line[0][3]} x={line[0][2]}..{max(g[2]+g[4] for g in line)}",
                  f"glyphs={len(line)} gap_sum={sum(gaps)} overlaps={sum(x<0 for x in gaps)}")
