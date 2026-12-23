"""Use exact English display values only at the script's set_txtchg call."""
import json
from pathlib import Path
import struct

from topics import topic_pairs
from vwf import BASE, NAME_END, emit

SITE = 0x1e8a60
SET_TEXT = 0x1d6e40
START, TABLE, LIMIT = NAME_END+4, 0x393a6c, 0x394a00
INLINE_SLOTS = tuple(0x3930d0+12*i for i in range(4))
# Shorter words can use the existing pointer descriptor during deep copy.
# Retain full aligned inline records where they cost at most two extra bytes.
INLINE_LENGTHS = range(8,11)
TOPIC, ITEM, SUBJECT, OBJECT, STAT, PLACE = 1, 2, 3, 4, 5, 6
LESSON, MORNING, MEAL, DINING = 7, 8, 9, 10
VENUE = 11
CRUSH, SHORT_NAME = 12, 13
TOKENS = {"%008A":TOPIC, "%008B":TOPIC, "%009A":TOPIC, "%009C":TOPIC,
          "%001A":ITEM, "%001D":ITEM, "%071A":SUBJECT, "%071B":OBJECT,
          "%157A":STAT, "%023Z":PLACE, "%170A":TOPIC,
          "%140B":LESSON, "%140E":LESSON, "%028A":MORNING, "%146A":MEAL,
          "%032A":DINING, "%903A":TOPIC, "%905A":TOPIC, "%908A":TOPIC,
          "%310A":VENUE, "%914A":TOPIC, "%316A":VENUE,
          "%390B":CRUSH, "%391A":SHORT_NAME,
          "%163A":SHORT_NAME, "%163B":SHORT_NAME, "%164A":SHORT_NAME, "%164B":SHORT_NAME,
          "%093B":SHORT_NAME}


def awkward_topics(script):
    """Resolve all nonempty conversation labels, including the indirect 'that'."""
    base=259447
    if (script[base+23:base+34]!=b"CS_033_001\0" or
            script[261228:261254]!=b"%903A\0\x16\0\1\0\0\x14\0\1\0\0w\0\0\0wadai\0"):
        raise ValueError("Unexpected awkward conversation key")
    # CS042 repeats both arrays, selection logic and setter operands of
    # CS033 with a different speaker and topic key. Only A is a topic.
    shared=script[259486:261254].replace(b"%903B\0",b"%914B\0").replace(b"%903A\0",b"%914A\0")
    if (script[197646:197657]!=b"CS_042_001\0" or script[197662:199430]!=shared or
            shared.count(b"%914B\0")!=1 or shared.count(b"%914A\0")!=1):
        raise ValueError("Unexpected CS042 conversation bindings")
    return conversation_tables(script,base)


def conversation_tables(script,base):
    p=base+39
    values={}
    for count,name in [(88,b"des_tbl"),(160,b"val_tbl")]:
        if script[p:p+12]!=b"d\0"+struct.pack("<H",count)+name+b"\0":
            raise ValueError("Unexpected topic array")
        p+=12
        for _ in range(count):
            op=script[p:p+4]
            p+=4
            if op==b"Z\1\0\0":
                end=script.index(0,p)
                values[p]=script[p:end].decode("cp932")
                p=end+1
            elif op==b"Z\x81\0\0" and base+struct.unpack_from("<H",script,p)[0] in values:
                p+=2
            else:
                raise ValueError("Unexpected topic value")
    return set(values.values())-{""}


def dining(script,locations):
    """CSNPAQA assigns either the cafeteria literal or store_str to %032A."""
    base=148043
    if (script[base+23:base+34]!=b"CS_032_001\0" or script[158238:158244]!=b"%032A\0"
            or script[157441:157451]!=b"store_str\0"):
        raise ValueError("Unexpected group lunch script")
    for key,ref,offset in [(158238,False,157185),(158433,True,157441),(158513,False,157185)]:
        if key!=158238 and script[key:key+6]!=b"Z\x81\0\0"+struct.pack("<H",158238-base):
            raise ValueError("Unexpected lunch destination key")
        operand=(b"\x14\0\1\0\0w\x80\0\0" if ref else b"Z\x81\0\0")+struct.pack("<H",offset-base)
        if not script.startswith(operand,key+11):
            raise ValueError("Unexpected lunch destination value")
    for p in (157185,157455,157526,157564):
        if script[p-4:p]!=b"Z\1\0\0":
            raise ValueError("Unexpected dining location")
        jp=script[p:script.index(0,p)].decode("cp932")
        yield jp,DINING,locations[jp]


def meals(script,glossary):
    """Resolve the three five-choice lists in each restaurant and check the result cue."""
    seen = {}
    if script.count(b"%146A\0")!=2:
        raise ValueError("Unexpected number of meal keys")
    for section,base,key in [(29,568542,573026),(30,574011,578728)]:
        ref=base+struct.unpack_from("<H",script,key+20)[0]
        if (script[base+23:base+34]!=f"CS_{section:03}_001\0".encode() or
                script[key:key+20]!=b"%146A\0\x16\0\1\0\0\x14\0\1\0\0w\x80\0\0" or
                script[ref:ref+5]!=b"menu\0" or script[key+37:key+45]!=b"001_013\0"):
            raise ValueError("Unexpected restaurant result")
        p=base+89
        literals={}
        for i in range(1,4):
            if script[p:p+10]!=b"d\0\5\0MENU"+str(i).encode()+b"\0":
                raise ValueError("Unexpected restaurant list")
            p+=10
            for j in range(5):
                code=script[p:p+4]
                p+=4
                if code==b"Z\1\0\0":
                    end=script.index(0,p)
                    name=literals[p]=script[p:end].decode("cp932")
                    p=end+1
                elif code==b"Z\x81\0\0":
                    name=literals[base+struct.unpack_from("<H",script,p)[0]]
                    p+=2
                else:
                    raise ValueError("Unexpected menu value")
                seen[name]=glossary[name]
    if len(seen)!=26 or seen.keys()!=glossary.keys():
        raise ValueError("Meal glossary does not match menus")
    return [(jp,MEAL,en) for jp,en in seen.items()]


def lessons(script,subjects):
    """Read the six day tables, then form morning suffixes through period 4."""
    base = 787480
    if (script[base+23:base+34]!=b"CS_028_001\0" or
            script[790817:790823]!=b"%140D\0" or script[790865:790871]!=b"%140E\0" or
            script[796756:796762]!=b"%140B\0" or script[802345:802351]!=b"%028A\0" or
            script[802248:802255]!=b"Z\x01\0\0\x81\x45\0"):
        raise ValueError("Unexpected lesson operands")
    health = script[790731:790735].decode("cp932")
    p = 787523
    seen = {health}
    blocks = {}
    for day in (b"mon",b"tue",b"wed",b"thu",b"fri",b"sat"):
        if script[p-4:p+10]!=b"d\0\x05\0table_"+day+b"\0":
            raise ValueError("Timetable changed")
        p+=10
        row=[]
        for i in range(5):
            code = script[p:p+4]
            p+=4
            if code==b"Z\x01\0\0":
                q=p
                p=script.index(0,p)+1
            elif code==b"Z\x81\0\0":
                q=base+struct.unpack_from("<H",script,p)[0]
                p+=2
                if script[q-4:q]!=b"Z\x01\0\0" or q>=p:
                    raise ValueError("Timetable reference changed")
            else:
                raise ValueError("Timetable value changed")
            name=script[q:script.index(0,q)].decode("cp932")
            if (day,i)==(b"sat",4) and name=="　　":
                continue
            seen.add(name)
            row.append(name)
        p+=4
        # Odd weeks replace PE with Health. The fifth period is separate.
        for morning in (row[:4],[health if s=="体育" else s for s in row[:4]]):
            for start in range(4):
                chunk=morning[start:]
                full=", ".join(subjects[s][0] for s in chunk)
                compact=", ".join(subjects[s][1] for s in chunk)
                blocks["・".join(chunk)] = full if len(full)<=31 else compact
    if seen!=set(subjects):
        raise ValueError("Class glossary does not match timetable")
    return [(jp,LESSON,en) for jp,(en,_) in subjects.items()]+[
        (jp,MORNING,en) for jp,en in blocks.items()]


def date_venues(script,locations):
    """Follow CS040's nine select_str cases to the mirrored set_txtchg values."""
    base = 807158
    key = 814603
    if (script[base+23:base+34]!=b"CS_040_001\0" or
            script[base+203:base+214]!=b"set_txtchg\0" or
            script[key:key+6]!=b"%310A\0" or script.count(b"%310A\0")!=1):
        raise ValueError("Date script changed")
    arg=b"\x16\0\1\0\0"
    ref=lambda p: b"Z\x81\0\0"+struct.pack("<H",p-base)
    lookup=script[814572:815650]
    cases=b"/B\2\0\0"
    if lookup.count(cases)!=9:
        raise ValueError("Unexpected date destination count")
    values=[]
    for p in range(812712,813225,64):
        token=b"Z\1\0\0%310A\0" if p==812776 else ref(key)
        call=cases+ref(p)+b"\x08\0\6\0\0i\x80\2\0\xcb\0"+arg+token+arg+ref(p)
        if script[p-4:p]!=b"Z\1\0\0" or lookup.count(call)!=1:
            raise ValueError(("Unexpected date destination binding",p))
        name=script[p:script.index(0,p)].decode("cp932")
        values.append((name,VENUE,locations[name]))
    return values


def outing_venues(script,locations):
    """Check all CS045 and CS117 destination comparisons and display arguments."""
    if script.count(b"%316A\0")!=2:
        raise ValueError("Unexpected outing key count")
    destinations = []
    for base,scene,first,key,stop,setter in [
            (824045,b"CS_045_001",829212,830907,831850,351),
            (883784,b"CS_117_001",891459,893301,894350,2034)]:
        if (script[base+23:base+34]!=scene+b"\0" or
                script[base+setter:base+setter+11]!=b"set_txtchg\0" or
                script[key:key+6]!=b"%316A\0"):
            raise ValueError(scene)
        positions=list(range(first,first+512,64))
        if scene==b"CS_117_001":
            positions.append(894112)
        cases=script[key-31:stop]
        if cases.count(b"/B\2\0\0")!=len(positions):
            raise ValueError("Unexpected outing count")
        ref=lambda p: b"Z\x81\0\0"+struct.pack("<H",p-base)
        names=[]
        for p in positions:
            value=script[p:script.index(0,p)]
            if script[p-4:p]!=b"Z\1\0\0":
                raise ValueError(p)
            operand=b"Z\1\0\0"+value+b"\0" if p==894112 else ref(p)
            token=b"Z\1\0\0%316A\0" if p==first else ref(key)
            arg=b"\x16\0\1\0\0"
            call=(b"/B\2\0\0"+operand+b"\x08\0\6\0\0i\x80\2\0"+
                  struct.pack("<H",setter)+arg+token+arg+ref(p))
            if cases.count(call)!=1:
                raise ValueError(("Unexpected outing destination binding",p))
            name=value.decode("cp932")
            if name not in locations:
                raise ValueError(("Unknown outing location",p))
            names.append((name,VENUE,locations[name]))
        destinations.append(names)
    date=date_venues(script,locations)
    if destinations[0]!=date[1:] or destinations[1]!=date[1:]+date[:1]:
        raise ValueError("Unexpected shared venues")
    return destinations[0]


def meeting_places(script):
    """Check all three outing routines, including both alternative destinations."""
    offsets = [168742,169773,357767]
    if script.count(b"%023Z\0") != len(offsets):
        raise ValueError("Unexpected number of outing keys")
    places = []
    for off in offsets:
        if script[off:off+6]!=b"%023Z\0":
            raise ValueError("Unexpected meeting place key")
        found = []
        for delta in (15,90,130):
            p = off+delta
            if script[p-4:p]!=b"Z\1\0\0":
                raise ValueError("Unexpected meeting place operand")
            found.append(script[p:script.index(0,p)].decode("cp932"))
        if places and found!=places:
            raise ValueError("Outing destinations differ")
        places = found
    return places


def training_stats(script):
    """Read the five stat display operands in the original CS_021_001 script."""
    base = 436824
    key = 442184
    if script[base+23:base+34]!=b"CS_021_001\0" or script[key:key+6]!=b"%157A\0":
        raise ValueError("Unexpected training script")
    reference = b"Z\x81\0\0"
    operand = reference + struct.pack("<H",key-base)
    arg = b"\x16\0\x01\0\0" + reference
    for off in (key,445629,448929,452323,455662):
        if off!=key and script[off:off+6]!=operand:
            raise ValueError("Unexpected training key reference")
        if script[off+6:off+15]!=arg:
            raise ValueError("Unexpected training value")
        p = base + struct.unpack_from("<H",script,off+15)[0]
        yield script[p:script.index(0,p)].decode("cp932")


def labels(catalog):
    folder = Path("work/glossary")
    topics = json.loads((folder/"topics.json").read_bytes())
    items = json.loads((folder/"terms.json").read_bytes())["items"]
    result = {}
    for key,opening,change in topic_pairs(catalog[11145].path.read_bytes()):
        for value in (key,opening,change):
            new = TOPIC,topics[key]
            if result.setdefault(value,new)!=new:
                raise ValueError("Ambiguous topic")
    for key,label in items.items():
        if key in result:
            raise ValueError("Overlapping display values")
        result[key] = ITEM,label
    return result


def replacements(catalog):
    values = [(jp,kind,en) for jp,(kind,en) in labels(catalog).items()]
    terms = json.loads(Path("work/glossary/terms.json").read_bytes())
    others=awkward_topics(catalog[11145].path.read_bytes())-{jp for jp,k,en in values if k==TOPIC}
    if others!={"あれ"}:
        raise ValueError("Unexpected alternative topic")
    values.extend((jp,TOPIC,terms["terms"][jp]) for jp in others)
    for jp,forms in terms["pronouns"].items():
        for token,en in forms.items():
            values.append((jp,TOKENS[token],en))
    values.extend((jp,SHORT_NAME,en) for jp,en in terms["short_dialogue_names"].items())
    for jp in training_stats(catalog[11145].path.read_bytes()):
        values.append((jp,STAT,terms["terms"][jp]))
    for jp in meeting_places(catalog[11145].path.read_bytes()):
        values.append((jp,PLACE,terms["locations"][jp]))
    values.extend(lessons(catalog[11145].path.read_bytes(),terms["subjects"]))
    values.extend(meals(catalog[11145].path.read_bytes(),terms["meals"]))
    values.extend(dining(catalog[11143].path.read_bytes(),terms["locations"]))
    values.extend(date_venues(catalog[11145].path.read_bytes(),terms["locations"]))
    outing_venues(catalog[11145].path.read_bytes(),terms["locations"])
    return values


def pool(mapping,slots=()):
    # Keys have even lengths. Offsets are signed halfwords relative to TABLE.
    # The copy routine uses the source's size and pointer, never its capacity.
    records = bytearray()
    raw = [(k.encode("cp932"),kind,en.encode("ascii")) for k,kind,en in mapping]
    if len({(key,kind) for key,kind,en in raw})!=len(raw):
        raise ValueError("Duplicate encoded key")
    entries = dict.fromkeys(en for key,kind,en in raw)
    start = (sum(len(key)+4 for key,kind,en in raw)+4+3)&~3
    body = bytearray()
    inline = {}
    for en in entries:
        if not en or not en.decode("ascii").isprintable() or len(en)>31:
            raise ValueError(en)
        if len(en) in INLINE_LENGTHS:
            record = (bytes([2*len(en)])+en).ljust(12,b"\0")
            if len(inline)<len(slots):
                address=slots[len(inline)]
                entries[en]=address-TABLE
                inline[address]=record
            else:
                entries[en] = start+len(records)
                records.extend(record)
    for en in entries:
        if len(en) in INLINE_LENGTHS:
            continue
        entries[en] = start+len(records)+len(body)
        body.append(2*len(en)+1)
        body.extend(en+b"\0")
    head = bytearray()
    for key,kind,en in raw:
        if not key or len(key)%2 or len(key)>254:
            raise ValueError(key)
        head.extend(struct.pack("<BBh",len(key),kind,entries[en]))
        head.extend(key)
    return bytes(head).ljust(start,b"\0")+records+body,inline


def patch_display(elf, catalog):
    if elf[SITE-BASE-16:SITE-BASE+40]!=bytes.fromhex(
            "2000a4273820040cffff05240800048e905b070c4000a5274000a427"
            "3820040cffff05241000bfdf2d1000000000b07b0800e0035000bd27"):
        raise ValueError("Unexpected substitution caller frame")
    if any(elf[NAME_END-1-BASE:LIMIT-BASE]):
        raise ValueError("Occupied EE display region or missing menu sentinel")
    data,inline = pool(replacements(catalog),INLINE_SLOTS)
    if len(inline)!=len(INLINE_SLOTS):
        raise ValueError("Missing inline label")
    for addr in inline:
        if addr%4 or any(elf[addr-BASE:addr-BASE+12]):
            raise ValueError("Occupied or unaligned inline label")
    if TABLE+len(data)>LIMIT:
        raise ValueError(("Display table overflow",len(data)))
    # a0 = key, a1 = value. Only change the source of the map's deep copy.
    # Tail jump retains the original return address. Short records stay inline.
    words = []
    marks = {}
    branches = []
    def mark(name):
        marks[name]=len(words)
    def branch(op,label,delay=0):
        branches.append((len(words),label))
        words.extend((op,delay))
    dispatch=b""
    for token,kind in TOKENS.items():
        if len(token)!=5:
            raise ValueError(token)
        dispatch+=struct.pack("<B5sBx",10,token.encode("ascii"),kind)
    # The sentinel is read only by lw. Both the table and every key stay
    # word-aligned, including when the sentinel occupies just four bytes.
    dispatch+=bytes(4)
    address=TABLE-len(dispatch)
    # t0/t1 = header and last two key bytes.
    words.extend((0x8c880000,0x94890004,0x3c0a0000|(address>>16),0x354a0000|(address&0xffff)))
    mark("token")
    words.append(0x8d4b0000)                   # lw t3,0(t2)
    # Step over the key in the delay slot. Both mismatches can now loop
    # directly. The sentinel exits before any read beyond the last key.
    branch(0x11600000,"copy",0x254a0008)    # addiu t2,t2,8
    branch(0x150b0000,"token",0x954bfffc)   # lhu t3,-4(t2)
    branch(0x152b0000,"token",0x9146fffe)   # lbu a2,-2(t2)
    words.extend((0x90a80000,0x31090001))           # low bit selects external buffer
    branch(0x15200000,"long",0x24aa0001)           # t2 = inline pointer
    branch(0x10000000,"lookup",0x00084042)         # t0 = inline size
    mark("long")
    words.extend((0x8ca80004,0x8caa0008))
    mark("lookup")
    words.extend((0x3c070000|(TABLE>>16),0x34e70000|(TABLE&0xffff),0x00e05821))
    mark("entry")
    words.append(0x916c0000)
    branch(0x11800000,"copy",0x916d0001)            # sentinel
    branch(0x15880000,"next")
    branch(0x15a60000,"next",0x00006821)            # t5 = index
    mark("byte")
    words.extend((0x014d7021,0x016d7821,0x91ce0000,0x91ef0004))
    branch(0x15cf0000,"next",0x25ad0001)
    # t3 points to a non-sentinel record throughout the byte comparison.
    branch(0x15a8_0000,"byte",0x85690002)           # lh t1,2(t3)
    words.append(0x00e92821)                        # a1 = English record
    words.extend((0x90a80000,0x31090001))
    branch(0x11200000,"copy",0x24aa0001)
    # Packed labels borrow the dead sp+0x20 temporary (destroyed at 1e8a54).
    # Construct a read-only source descriptor for the synchronous deep copy.
    words.extend((0x00084042,0x27a50020,0x24090021,0xaca90000,0xaca80004,0xacaa0008))
    mark("copy")
    words.extend((0x08000000|(SET_TEXT>>2),0))
    mark("next")
    words.append(0x016c5821)
    branch(0x10000000,"entry",0x256b0004)
    for i,label in branches:
        words[i]|=(marks[label]-i-1)&0xffff
    if START+4*len(words)>address:
        raise ValueError(("Display routine overflow",len(words)))
    emit(elf,START,*words)
    for addr,record in inline.items():
        elf[addr-BASE:addr-BASE+12]=record
    elf[address-BASE:TABLE-BASE]=dispatch
    elf[TABLE-BASE:TABLE-BASE+len(data)]=data
    emit(elf,SITE,0x0c000000|(START>>2))
    return len(words),len(data)


if __name__=="__main__":
    from extract import entries
    from disc import ELF,SOURCE
    from vwf import names
    catalog = entries()
    image = bytearray((SOURCE/ELF).read_bytes())
    names(image,catalog[12275].path.read_bytes())
    size,data=patch_display(image,catalog)
    key_bytes=8*len(TOKENS)+4
    print("Code words",size,"key bytes",key_bytes,"table bytes",data,
          "free before keys",TABLE-START-size*4-key_bytes)
    print(len(replacements(catalog)),"replacements",replacements(catalog)[-2:])
