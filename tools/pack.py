"""GPOPACK1 block writer. Retain the original sector allocation."""
import collections
import struct
from disc import decode


def compress(raw):
    cache = collections.defaultdict(lambda: collections.deque(maxlen=64))
    result = bytearray()
    i = 0
    while i < len(raw):
        flag = len(result)
        result.append(0)
        for bit in range(8):
            if i == len(raw):
                break
            best, position = 3, None
            for pos in reversed(cache[raw[i:i+4]]):
                length = 4
                limit = min(259,len(raw)-i)
                while length < limit and raw[pos+length] == raw[i+length]:
                    length += 1
                if length > best:
                    best, position = length, pos
                if length == limit:
                    break
            if position is None or i+4 > len(raw):
                best = 1
                result[flag] |= 1<<bit
                result.append(raw[i])
            else:
                result.extend(struct.pack("<HB",(position-259)&65535,best-4))
            for j in range(i,i+best):
                cache[raw[j:j+4]].append(j)
            i += best
    return result


def compact(raw):
    """Pick the shortest valid sequence of literal and copy tokens for a block.

    A literal costs 9 bits including its flag and a reference costs 25.
    The total rounds up to a byte only once at the end of the flag stream.
    All lengths from 4 through the longest match are valid at a position.
    """
    if len(raw)>65536:
        raise ValueError("Only one GPOPACK block at a time")
    matches = {}
    prev = [-1]*len(raw)
    for i in range(len(raw)-3):
        key = raw[i:i+4]
        prev[i] = matches.get(key,-1)
        matches[key] = i
    cost = [0]*(len(raw)+1)
    steps = [None]*len(raw)
    for i in range(len(raw)-1,-1,-1):
        pos = prev[i]
        maximum = min(259,len(raw)-i)
        longest = 3
        ref = None
        probes = 0
        while pos>=0:
            if raw[pos+longest]==raw[i+longest] and raw[pos:pos+longest]==raw[i:i+longest]:
                longest += 1
                ref = pos
                while longest<maximum and raw[pos+longest]==raw[i+longest]:
                    longest += 1
                if longest==maximum:
                    break
            probes += 1
            if probes >= 16:
                # Skip older matches that cannot beat the best length.
                # The end bound allows copies overlapping the current token.
                pos = raw.rfind(raw[i:i+longest+1], 0, pos+longest)
            else:
                pos = prev[pos]
        cost[i] = 9+cost[i+1]
        if ref is not None:
            end = min(range(i+4,i+longest+1),key=cost.__getitem__)
            if 25+cost[end]<cost[i]:
                steps[i] = (ref,end)
                cost[i] = 25+cost[end]
    result = bytearray()
    i = 0
    while i<len(raw):
        flag = len(result)
        result.append(0)
        for bit in range(8):
            if i==len(raw):
                break
            if steps[i] is None:
                result[flag] |= 1<<bit
                result.append(raw[i])
                i += 1
            else:
                pos,end = steps[i]
                result.extend(struct.pack("<HB",(pos-259)&65535,end-i-4))
                i = end
    if len(result)!=(cost[0]+7)//8:
        raise ValueError("Flag size mismatch")
    return result


def sector_span(payload):
    return (len(payload)+16+2047)//2048*2048


def pack_blocks(e, data):
    """Preserve the normal encoding when it fits. Revisit earlier blocks on overflow."""
    if (len(data)+65535)//65536 != e.blocks:
        raise ValueError("Block count changed")
    blocks = [data[i:i+65536] for i in range(0,len(data),65536)]
    payloads = []
    spans = []
    retry = []
    remaining = e.stored
    for i,raw in enumerate(blocks):
        payload = compress(raw)
        budget = remaining-2048*(e.blocks-i-1)
        if sector_span(payload)>min(65536,budget):
            payload = compact(raw)
        elif sector_span(payload)>2048:
            retry.append(i)
        span = sector_span(payload)
        if span>65536:
            raise ValueError((e.name,i,span))
        # A small saving on a previous block can free a whole sector.
        while span>budget and retry:
            j = retry.pop()
            smaller = compact(blocks[j])
            saved = spans[j]-sector_span(smaller)
            if saved>0:
                remaining += saved
                budget += saved
                spans[j] -= saved
                payloads[j] = smaller
        if i==e.blocks-1:
            span = remaining
        if span>65536 or span<sector_span(payload) or span>remaining:
            raise ValueError((e.name,span,len(payload)+16))
        payloads.append(payload)
        spans.append(span)
        remaining -= span
    buf = bytearray()
    for raw,payload,span in zip(blocks,payloads,spans):
        head = struct.pack("<iIII",-span,len(raw),len(raw),len(payload))
        buf.extend((head+payload).ljust(span,b"\0"))
    return bytes(buf)


def encode(e, data):
    if not e.blocks:
        if len(data) > e.stored:
            raise ValueError(f"No room in {e.name}")
        buf = data.ljust(e.stored,b"\0")
    else:
        buf = pack_blocks(e,data)
    if len(buf)!=e.stored or decode(e._replace(size=len(data)),buf) != data:
        raise ValueError("Archive round-trip failed")
    return buf
