"""Compose a local image from reviewed English records and the clean ISO."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
from disc import Disc, ELF, SOURCE
from extract import parts, scan, TOKEN
from pack import encode, compact, sector_span
import disc_layout
from vwf import BASE, patch, emit, measure, names
from substitutions import patch_display

VERSION = "0.8.0"
TARGET = Path("work/output") / f"midori-{VERSION}.iso"
EN = Path("work/translation/en")
ELF_HASH = "d5a386cf7faf6cf6ba49d7ffec9888c6324b938d9e315fc7164d86f6acd7b0b1"
DEBUG_ELF = Path("work/emulator") / f"midori-{VERSION}-debug.elf"


def load(name):
    if name == "scene":
        rows = {}
        for path in sorted(EN.glob("scene*.en.json")):
            updates = json.loads(path.read_bytes())
            if rows.keys() & updates.keys():
                raise ValueError(f"Duplicate script ID in {path}")
            rows.update(updates)
        return rows
    return json.loads((EN/(name+".en.json")).read_bytes())


def patch_ui(elf, widths):
    for key, text in load("ui").items():
        start = int(key,16)-BASE
        end = elf.index(0,start)
        old = elf[start:end].decode("cp932")
        new = text.encode("ascii")
        limit = (end+8)&~7
        if not old or old.isascii() or len(new)>=limit-start or any(elf[end:limit]):
            raise ValueError((key, old, text, "invalid UI slot"))
        if old.count("\n") != text.count("\n") or TOKEN.findall(old)!=TOKEN.findall(text):
            raise ValueError((key,"UI control mismatch"))
        elf[start:limit] = new.ljust(limit-start,b"\0")
        if key in ("3a2908","3a2918"):
            print(key,text,measure(text,widths[24]),"px")


def apply_edits(buf, edits, indexed=False):
    # Rebuild the complete payload, including all offsets in the inner table.
    ranges = parts(buf) if indexed else [(0,len(buf))]
    new = bytearray(buf[:ranges[0][0]])
    pending = dict(edits)
    for section,(lo,hi) in enumerate(ranges):
        if indexed:
            struct.pack_into("<I",new,4+section*4,len(new))
        pos = lo
        for off in sorted(edits):
            if not lo <= off < hi:
                continue
            n, value = pending.pop(off)
            if off < pos or off+n > hi:
                raise ValueError("Overlapping text or edit across section boundary")
            new.extend(buf[pos:off])
            new.extend(value)
            pos = off+n
        new.extend(buf[pos:hi])
    if pending:
        raise ValueError(pending.keys())
    return bytes(new)


def repeated_speaker_comments(buf, rows, asset):
    """Keep the first copy of each speaker label, including its voice ID."""
    expected = {10988:(1919,68),11029:(118,60)}[asset]
    seen = set()
    edits = {}
    for section,(lo,hi) in enumerate(parts(buf)):
        for m in re.finditer(rb'(?m)^/\*([^\r\n]+)\r?\n(?=(\d+),\r?$)',buf[lo:hi]):
            key = m[1],m[2]
            row = rows.get(lo+m.start(),{})
            eligible = (section>=6 if asset==10988 else
                        section==3 and row.get("cue") in ("003:","005:"))
            if eligible and key in seen:
                if row.get("kind")!="comment":
                    raise ValueError("Expected a speaker comment")
                edits[lo+m.start(1)] = (len(m[1]),b"")
            seen.add(key)
    if (len(edits),len(seen))!=expected:
        raise ValueError(f"Unexpected speaker labels in {asset}")
    return edits


# Members whose editor speaker labels are emptied to fit the original sectors.
# 10888 is Sc4_3G. CS111 and CS113 overflowed once translated.
SPEAKER_LABELS = {10888:59, 11079:296, 11081:180}


def scenes(entries, translations=None):
    groups = defaultdict(dict)
    if translations is None:
        translations = load("scene")
    for key, text in translations.items():
        i,off = key.split(":")
        groups[int(i)][int(off,16)] = text
    for i, strings in groups.items():
        e = entries[i]
        buf = e.path.read_bytes()
        rows = {r["offset"]:r for r in scan(e,buf)}
        edits = {}
        if i in SPEAKER_LABELS:
            # Retain the comment marker and line ending before each voice
            # index. Only the editor's speaker label is omitted on disc.
            labels = list(re.finditer(rb'(?m)^/\*([^\r\n]+)\r?\n(?=\d+,\r?$)',buf))
            if len(labels)!=SPEAKER_LABELS[i] or any(rows.get(m.start(),{}).get("kind")!="comment" for m in labels):
                raise ValueError(f"Unexpected speaker comments in {i}")
            edits.update({m.start(1):(len(m[1]),b"") for m in labels})
        for off,text in strings.items():
            r = rows[off]
            old = r["jp"]
            if r["kind"] not in ("dialogue","demo","script_check") or "\n" in text or "\r" in text or "\0" in text:
                raise ValueError(r["id"])
            controls = lambda s: TOKEN.findall(s)+re.findall(r"[|▽Ωω＊♪★\t]",s)
            if controls(old)!=controls(text):
                raise ValueError((r["id"],controls(old),controls(text)))
            edits[off] = (r["bytes"],text.encode("cp932"))
        if i==10988 or (i==11029 and len(buf)+sum(len(v)-n for n,v in edits.values())>65536):
            edits.update(repeated_speaker_comments(buf,rows,i))
        yield i,apply_edits(buf,edits,e.name.endswith("TXT.BIN"))


def title(data):
    t = load("title")
    cast = json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
    story = {"story_01":[None,0,1,2],"story_02":[3,0,1,2],"story_03":[4,3,0,1,2]}
    edits = {}
    # A closing brace can be the second byte of a Japanese character.
    for block in re.finditer(rb"TitleMess\s+(\w+)\s*\{(.*?)^\}",data,re.M|re.S):
        group = block[1].decode()
        for line in re.finditer(rb'([cs])(\d+)\s+(-?\d+)[,\s]+"([^"]*)"\s*,\s*"([^"]*)"',block[2]):
            num = int(line[3])
            if line[1]==b"s":
                fields = t["modes"][story[group][int(line[2])]]
            elif num == -1:
                fields = t["auto"]
            else:
                name = cast[num]
                if name["id"]!=num or name["jp"]!=line[4].decode("cp932").replace("\u3000",""):
                    raise ValueError((num,name["en"]))
                body = t["profiles"][num]
                lead = t["leads"].get(group,{}).get(str(num))
                if lead:
                    body = lead + "\\n" + body.split("\\n",1)[1]
                fields = [None,body]
            for n,s in enumerate(fields,4):
                if n == 4 and line[1] == b"c":
                    # Cast labels also serve as identity keys in 0x18886c.
                    edits[block.start(2)+line.start(n)] = len(line[n]),line[n]
                    continue
                if s.count("\\n")!=line[n].count(b"\\n") or any(c in s for c in '"\r\n\0'):
                    raise ValueError((group,num,s))
                edits[block.start(2)+line.start(n)] = len(line[n]),s.encode("ascii")
    if len(edits)!=286:
        raise ValueError("Incomplete title table")
    # Compact field indentation outside the quotes to stay below 16 KiB.
    rebuilt = apply_edits(data,edits)
    rebuilt = re.sub(rb'^\t([cs]\d+)[ \t]+',rb'\1 ',rebuilt,flags=re.M)
    rebuilt = re.sub(rb'"\s*,[ \t]*"',b'","',rebuilt)
    if len(rebuilt) >= 16384:
        raise ValueError("Review title buffer size")
    return rebuilt


def sequence(e, captions):
    """Rebuild UFF's indexed string pool and relocate its object directory."""
    buf = e.path.read_bytes()
    start, length, types, nt, directory, nd, end = struct.unpack_from("<7Q",buf,16)
    rows = list(scan(e,buf))
    if len(rows)!=len(captions) or end!=len(buf) or directory!=types+nt or end!=directory+nd:
        raise ValueError(e.name)
    edits = {}
    for r,caption in zip(rows,captions):
        if r["controls"]!=TOKEN.findall(caption) or "\0" in caption:
            raise ValueError((e.name,r["slot"],caption))
        edits[r["offset"]] = r["bytes"], caption.encode("cp932")
    head = apply_edits(buf[:types],edits)
    head += bytes((-len(head))%4)
    delta = len(head)-types
    output = bytearray(head+buf[types:])
    struct.pack_into("<7Q",output,16,start,length+delta,types+delta,nt,directory+delta,nd,end+delta)
    n = struct.unpack_from("<I",buf,directory)[0]
    for i in range(n):
        entry = directory + 4 + 20*i
        off,size = struct.unpack_from("<II",buf,entry+8)
        if off<directory+4+20*n or off+size>end:
            raise ValueError((e.name,i,off,size))
        struct.pack_into("<I",output,entry+8+delta,off+delta)
    if [r["jp"] for r in scan(e,output)]!=captions:
        raise ValueError("Caption round trip")
    return bytes(output)


def debug_elf(elf):
    # Debug-only variant. Same pad edge detection, shorter byte-copy loop.
    from debug import PAD, MASK, TICK, STICK
    result = bytearray(elf)
    emit(result,PAD+24,
         0x3c08002e,0x95090000|(MASK&65535),0x00c93025,0xa4860000,
         0x8d090000|(TICK&65535),0x25290001,0xad090000|(TICK&65535),
         0x00aa4821,0x91270004,0x008a4021,0x254a0001,
         0x29460010,0x14c0fffa,0xa1070002,
           # Zero leaves the physical stick alone. Otherwise override LX, LY.
           0x3c08002e,0x95070000|(STICK&65535),0x10e00002,0,0xa4870004,
         0x08000000|(0x2e6430>>2),0)
    if any(result[MASK-BASE:STICK-BASE+2]):
        raise ValueError("Pad data slot occupied")
    return result


def plan(d):
    elf = bytearray(d.read(ELF))
    if hashlib.sha256(elf).hexdigest()!=ELF_HASH:
        raise ValueError("Wrong game revision")
    assets,widths = patch(elf,d.entries)
    names(elf,d.entries[12275].path.read_bytes())
    patch_display(elf,d.entries)
    import item_labels
    import font_storage
    assets.update(item_labels.patch(elf,d.entries))
    patch_ui(elf,widths)
    dialogue = load("scene")
    assets.update(scenes(d.entries,dialogue))
    if "11012:001873" in dialogue:
        from meeting_dates import SELECTORS,translated
        for i in SELECTORS:
            assets[i]=translated(i,d.entries[i].path.read_bytes())
    if "11037:001ce6" in dialogue:
        import request_menu
        i=request_menu.MEMBER
        patched=request_menu.translated(assets.get(i,d.entries[i].path.read_bytes()))
        categories=request_menu.unpack(patched[request_menu.START:request_menu.END])[2:]
        if request_menu.categories(assets[11037])!=categories:
            raise ValueError("CS069 request labels differ between script and dialogue")
        assets[i]=patched
    if "11045:000091" in dialogue:
        import event_titles
        for i in event_titles.DIGEST:
            data=assets[i] if i in assets else d.entries[i].path.read_bytes()
            assets[i]=event_titles.translated(i,data)
    if "11051:0004f1" in dialogue:
        import study_menu
        for i in study_menu.SCRIPTS:
            assets[i]=study_menu.translated(i,assets[i])
    if "11052:001460" in dialogue:
        import work_menu
        for i in work_menu.SCRIPTS:
            assets[i]=work_menu.translated(i,assets[i])
    if "11053:0004dd" in dialogue:
        import training_menu
        for i in training_menu.SCRIPTS:
            assets[i]=training_menu.translated(i,assets[i])
    if "11058:000d34" in dialogue:
        import wager_menu
        for i in wager_menu.SCRIPTS:
            assets[i]=wager_menu.translated(i,assets[i])
    if "11059:000cfc" in dialogue:
        import actor_menu
        for i in actor_menu.SCRIPTS:
            assets[i]=actor_menu.translated(i,assets[i])
    if "11061:00149d" in dialogue:
        import answers
        assets[answers.MEMBER]=answers.translated(assets[answers.MEMBER])
    if "11069:002edb" in dialogue:
        import loan_menu
        for i in loan_menu.SCRIPTS:
            assets[i]=loan_menu.translated(i,assets[i])
    if "11073:000c9a" in dialogue:
        import training_orders
        assets[training_orders.MEMBER]=training_orders.translated(assets[training_orders.MEMBER])
    if "11077:00110a" in dialogue:
        import item_menu
        assets[item_menu.MEMBER]=item_menu.translated(assets[item_menu.MEMBER])
    for key,captions in load("prologue").items():
        assets[int(key)] = sequence(d.entries[int(key)],captions)
    assets[12275] = title(d.entries[12275].path.read_bytes())
    import battle_trial
    import inventory
    import event_choices
    import scenario_choices
    # Compile the former trial files against the original disc. Cutscene
    # assets include the opening lines previously patched individually.
    assets.update(battle_trial.compile_assets(d,elf,widths[24]))
    assets.update(inventory.members(lambda i: d.asset(d.entries[i]),widths[24],d.entries))
    assets.update(event_choices.members(lambda i: d.asset(d.entries[i]),widths[24]))
    assets.update(scenario_choices.members(lambda i: d.asset(d.entries[i]),widths[24]))
    scenario_choices.widen(elf)
    import kerning
    import ui_labels
    kerning.install(elf,assets[10115],widths[24])
    assets.update(ui_labels.members(lambda i: d.asset(d.entries[i]),assets[10115],widths[24]))
    # Menus, pictures and tables shared with White Chapter, then this game's own.
    import battle_names
    import result_labels
    import shared_files
    import ui_files
    import ui_images
    import ui_scripts
    import ui_strings
    source = lambda i: d.asset(d.entries[i])
    for module in (ui_images,battle_names,ui_files,shared_files):
        new = module.members(source)
        if assets.keys() & new.keys():
            raise ValueError(f"{module.__name__} overlaps {sorted(assets.keys() & new.keys())}")
        assets.update(new)
    import ui_sheets
    ui_sheets.apply(assets,source,assets[10115],widths[24])
    import stage_ui
    stage_ui.hud(elf)
    stage_ui.reports(elf)
    stage_ui.apply(assets,widths[24])
    assets[10174] = stage_ui.layout(assets[10174])
    import opening_logo
    assets[opening_logo.MEMBER] = opening_logo.translated(source(opening_logo.MEMBER),assets[10115],widths[24])
    assets[inventory.ITEM] = ui_files.prerequisites(assets[inventory.ITEM])
    for i in ui_scripts.MEMBERS:
        assets[i] = ui_scripts.translated(i,assets.get(i) or source(i))
    import date_line
    free = scenario_choices.OVERLAY
    overlays = {free:bytearray(date_line.patch(scenario_choices.free_menu(d.read(free)))),
                "OVL_BTL.BIN":bytearray(d.read("OVL_BTL.BIN"))}
    originals = [d.read(name) for name in overlays]
    ui_strings.patch("ee",elf,originals)
    ui_strings.patch("free",overlays[free],[elf])
    import name_display
    name_display.patch_overlay(overlays[free])
    ui_strings.patch("battle",overlays["OVL_BTL.BIN"],[elf])
    result_labels.install(elf,d.read(ELF),lambda text: measure(text,widths[24]))
    table = bytearray(d.table)
    writes = {}
    if d.loc("GPOFILES.BIN")[1]!=disc_layout.BIN_LENGTH:
        raise ValueError("Expected the original GPOFILES.BIN length")
    blobs = {}
    grown = {}
    for i,data in sorted(assets.items()):
        e = d.entries[i]
        if d.asset(e)!=e.path.read_bytes():
            raise ValueError(f"Local source differs from disc: {i}")
        if i in font_storage.FONTS:
            blob = font_storage.encode(e,data)
        elif i in (*shared_files.CARDS,opening_logo.MEMBER):
            d.f.seek(d.base+e.offset)
            blob = shared_files.encode_cards(e,d.f.read(e.stored),data)
        else:
            try:
                blob = encode(e,data)
            except ValueError:
                # Too large for its original sectors. The members after it
                # move up, into the space GPOFILES.BIN gains from the spare
                # DEMO2.GPO copy (tools/disc_layout.py).
                blob,e = grow(e,data)
                grown[i] = e
        blobs[i] = blob
        struct.pack_into("<I",table,d.index+20*i+12,len(data))
        print(i,e.name,e.size,"->",len(data),"bytes in",len(blob)//2048,"sectors","(grown)" if i in grown else "")
    if not grown:
        for i,blob in blobs.items():
            writes[d.base+d.entries[i].offset] = blob
    else:
        writes.update(shift_tail(d,table,blobs,grown))
        writes.update(disc_layout.plan(d.f))
    writes[d.loc(ELF)[0]] = elf
    for name,data in overlays.items():
        writes[d.loc(name)[0]] = bytes(data)
    writes[d.loc("GPOFILES.TBL")[0]] = table
    return assets,elf,writes


def shift_tail(d,table,blobs,grown):
    """Grow members in place and move every later member up by the growth.

    The title loads neighbouring members together, so members keep their
    order and stay contiguous. Moving one member to the end of the archive
    left a gap and the game failed at the title (docs/analysis.md).
    """
    order = sorted(d.entries,key=lambda e:e.offset)
    first = min(d.entries[i].offset for i in grown)
    if any(e.offset<first<e.offset+e.stored for e in order):
        raise ValueError("Overlapping members")
    tail = bytearray()
    shift = 0
    for e in order:
        if e.offset<first:
            continue
        if e.offset+shift!=first+len(tail):
            raise ValueError(f"Gap before {e.id}")
        if e.id in grown:
            g = grown[e.id]
            struct.pack_into("<HH",table,d.index+20*e.id+4,g.link,g.blocks)
            struct.pack_into("<I",table,d.index+20*e.id+16,g.stored)
            shift += g.stored-e.stored
        struct.pack_into("<I",table,d.index+20*e.id+8,first+len(tail))
        if e.id in blobs:
            data = blobs[e.id]
        else:
            d.f.seek(d.base+e.offset)
            data = d.f.read(e.stored)
        tail.extend(data)
    if first+len(tail)>disc_layout.GROWN_LENGTH:
        raise ValueError("Grown archive is full")
    writes = {d.base+d.entries[i].offset:b for i,b in blobs.items() if d.entries[i].offset<first}
    writes[d.base+first] = bytes(tail)
    print("Shifted members after",first,"by",shift,"bytes; archive ends at",first+len(tail))
    return writes


def grow(e,data):
    """Pack a member at its natural compressed size, ignoring its old span."""
    blocks = (len(data)+65535)//65536
    stored = sum(sector_span(compact(data[p:p+65536])) for p in range(0,len(data),65536))
    e = e._replace(blocks=blocks,stored=stored,size=len(data))
    return encode(e,data),e


def verify(path,assets,elf,writes):
    d = Disc(path)
    try:
        if d.read(ELF)!=elf:
            raise ValueError("ELF mismatch")
        for off,blob in writes.items():
            d.f.seek(off)
            if d.f.read(len(blob))!=blob:
                raise ValueError(f"Image mismatch at {off}")
        for i,expected in assets.items():
            if d.asset(d.entries[i])!=expected:
                raise ValueError(f"Re-extraction failed for {i}")
        # Members moved up behind a grown member must still decode unchanged.
        source = Disc()
        try:
            for e in d.entries:
                if e.id not in assets and e.offset!=source.entries[e.id].offset:
                    if d.asset(e)!=e.path.read_bytes():
                        raise ValueError(f"Moved member differs: {e.id}")
        finally:
            source.close()
    finally:
        d.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--write",action="store_true")
    p.add_argument("--verify",action="store_true")
    p.add_argument("--debug-elf",action="store_true")
    a = p.parse_args()
    d = Disc()
    assets,elf,writes = plan(d)
    print("Output",TARGET,"UI",len(load("ui")),"script",len(load("scene")))
    if a.debug_elf:
        debug = debug_elf(elf)
        print("Debug only",DEBUG_ELF)
    if a.verify:
        verify(TARGET,assets,elf,writes)
        print("Re-extraction passed")
    if a.write:
        TARGET.parent.mkdir(parents=True, exist_ok=True)
        tmp = TARGET.with_suffix(".partial")
        if tmp.exists():
            raise FileExistsError(tmp)
        shutil.copyfile(d.path,tmp)
        with tmp.open("r+b") as f:
            for off,blob in writes.items():
                f.seek(off)
                f.write(blob)
        verify(tmp,assets,elf,writes)
        tmp.replace(TARGET)
        print("Wrote and verified",TARGET)
        if a.debug_elf:
            DEBUG_ELF.parent.mkdir(exist_ok=True)
            DEBUG_ELF.write_bytes(debug)
    d.close()
