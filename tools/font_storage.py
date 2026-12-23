"""Lossless GPOFONT1 glyph packing for the retail decoder at 0x1a6730."""
import hashlib
import struct
from functools import lru_cache


FONTS={
    10118:(490276,488128,"6f5804e77beb3a882a277857a8ea94cceefc9260ac2da1b3c6bd82dca3376d02"),
    10119:(702585,695552,"a3a39723b171848e439a1aa8e18d536a99190a1f2f6cf5c6746e2ada43964153"),
}


def streams(data):
    magic,size,base,count,w,h=struct.unpack_from("<8sIIIHH",data)
    if (magic,size,base,count)!=(b"GPOFONT1",len(data),28+4*4064,4064) or w!=h or w not in (18,24):
        raise ValueError("Unexpected font header")
    offsets=struct.unpack_from(f"<{count}I",data,28)
    for off in offsets:
        yield base+off


def decode(data,pos,pitch):
    # Two literal bytes precede a loop with a counter of pitch*height+2.
    # Preserve all four extra output bytes, even beyond the bitmap.
    stop=pitch*pitch*2+4
    out=bytearray(data[pos:pos+2])
    pos+=2
    while len(out)<stop:
        tag=data[pos]
        pos+=1
        if tag>=224:
            n=tag-223
            out.extend(data[pos:pos+n])
            pos+=n
            continue
        if tag>=192:
            dist=(tag&31)+1
            n=data[pos+1]
            pos+=2
        else:
            if tag<64:
                dist=(tag>>3)+1
                mask=7
            else:
                dist=pitch*(tag>>6)+8-((tag>>2)&15)
                mask=3
            n=(tag&mask)+2
            if n==mask+2:
                n=data[pos]
                pos+=1
        if not 1<=dist<=len(out) and n:
            raise ValueError((dist,len(out),pos))
        for _ in range(n):
            out.append(out[-dist])
    return bytes(out[:stop]),pos


def optimal(raw,pitch,tail):
    # Choose the least expensive suffix at each position. Only the longest match matters
    # at each cost. It also offers every shorter length down to two.
    size=len(raw)
    cost=[0]*(size+1)
    summed=list(range(size+1))
    actions=[None]*size
    bands={}
    for band in (2,1):
        for j in range(16):
            bands[pitch*band+8-j]=(band*64+4*j,4)
    for j in range(8):
        bands[1+j]=(8*j,8)
    # A literal may end with the next stream's header bytes. A final
    # repeated byte can also share the next stream's two zero bytes.
    same=set(n for n in range(1,min(len(tail),32)+1) if raw.endswith(tail[:n]))
    for i in range(size-1,1,-1):
        end=min(range(i+1,min(i+32,size)+1),key=summed.__getitem__)
        best=1+summed[end]-i
        cmd=bytes([223+end-i])+raw[i:end]
        limit=min(size-i,255)
        small=large=1
        lo=max(0,i-2*pitch-8)
        pos=i
        while limit>1:
            pos=raw.rfind(raw[i:i+2],lo,pos+1)
            if pos<0:
                break
            base,cap=bands[i-pos]
            n=2
            while n<limit and raw[pos+n]==raw[i+n]:
                n+=1
            m=min(cap,n)
            if m>small:
                small,short=m,base
            if n>large:
                large,long=n,base
            if large==limit and (small==min(8,limit) or i-pos>=8):
                break
        if small>=2:
            j=min(range(i+2,i+small+1),key=cost.__getitem__)
            if cost[j]+1<best:
                best,end,cmd=cost[j]+1,j,bytes([short+j-i-2])
        if large>small:
            j=min(range(i+small+1,i+large+1),key=cost.__getitem__)
            if cost[j]+2<best:
                best,end,cmd=cost[j]+2,j,bytes([long|(7 if long<64 else 3),j-i])
        for n in same:
            if n<=size-i<=32 and 1+size-i-n<best:
                best,end,cmd=1+size-i-n,size,bytes([223+size-i])+raw[i:-n]
        if (size-i in (2,4) and tail.startswith(b"\0\0") and raw[i:]==raw[i-1:i]*(size-i)):
            best,end,cmd=0,size,b""
        actions[i]=(end,cmd)
        cost[i]=best
        summed[i]=best+i
    out=bytearray(raw[:2])
    i=2
    while i<size:
        i,cmd=actions[i]
        out.extend(cmd)
    return bytes(out)


@lru_cache(maxsize=2)
def repack(data):
    pitch=data[20]//2
    source=data+bytes(32)
    glyphs=[decode(source,p,pitch)[0] for p in streams(data)]
    records={}
    offsets={}
    size=0
    tail=b""
    for g in reversed(dict.fromkeys(glyphs)):
        block=optimal(g,pitch,tail)
        records[g]=block
        size+=len(block)
        offsets[g]=size
        tail=(block+tail)[:32]
    out=bytearray(data[:16284]+b"".join(reversed(records.values())))
    struct.pack_into("<4064I",out,28,*(len(out)-16284-offsets[g] for g in glyphs))
    return bytes(out)



def attach(member,data,payload):
    length,start,expected=FONTS[member]
    if len(data)!=length or hashlib.sha256(data).hexdigest()!=expected:
        raise ValueError("Wrong font revision")
    packed=repack(data)
    if len(packed)>start or start+len(payload)>length:
        raise ValueError(("Font overflow",member,len(packed),start,len(payload)))
    result=(packed.ljust(start,b"\0")+payload).ljust(length,b"\0")
    source=data+bytes(32)
    pitch=data[20]//2
    for p,q in zip(streams(data),streams(result)):
        before=decode(source,p,pitch)[0]
        after,end=decode(result,q,pitch)
        if before!=after or end>start:
            raise ValueError(("Glyph mismatch",member,p,q,end))
    return result


def encode(entry,data):
    # Retain the original first block size and encode all subsequent blocks
    # using the retail positive span convention, including its 8-byte header.
    from disc import decode as unpack
    from pack import compress,compact
    size=65536 if entry.id==10118 else 59392
    first=compress(data[:65536])
    if len(first)>size-16:
        first=compact(data[:65536])
    if len(first)>size-16 or len(data)!=entry.size:
        raise ValueError("Unexpected font block size")
    out=bytearray((struct.pack("<iIII",-size,65536,65536,len(first))+first).ljust(size,b"\0"))
    cursor=65536
    for _ in range(entry.blocks-1):
        span=min(65536,entry.stored-len(out))
        block=data[cursor:cursor+span-8]
        if span<=8 or not block:
            raise ValueError("Invalid raw font block")
        out.extend((struct.pack("<iI",span,len(block))+block).ljust(span,b"\0"))
        cursor+=len(block)
    if len(out)!=entry.stored or cursor!=len(data) or unpack(entry,out)!=data:
        raise ValueError("Font archive verification failed")
    return bytes(out)


if __name__=="__main__":
    from extract import entries
    catalog=entries()
    for i,(size,off,_) in FONTS.items():
        e=catalog[i]
        src=e.path.read_bytes()
        out=attach(i,src,b"TEST")
        print(i,"glyphs",len(list(streams(out))),"bytes available",size-off,
              "packed span",len(encode(e,out)),"first stream",out[16284:16294].hex())
