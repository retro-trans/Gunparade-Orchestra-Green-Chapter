"""Preview built lines in a copy of a recorded tent message. No game progress."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile
from functools import reduce
from operator import xor
from build import TARGET, DEBUG_ELF, load, debug_elf
from debug import EMU, SERIAL, STATES, Pine
from disc import Disc, ELF
from extract import scan
from vwf import BASE, blank_tab

ORIGIN = "20261215_192909_562780_v010_checked_tent.p2s"
def preview_slot():
    data = DEBUG_ELF.read_bytes()
    crc = reduce(xor,struct.unpack(f"<{len(data)//4}I",data))
    return EMU / "sstates" / f"{SERIAL} ({crc:08X}).08.p2s"

PAGE = "▽\n".encode("cp932")
HELPER = 0x393080
OLD_HELPER = "052084b36a0f25c6516c1429234f637946b46383670e31319b7a7ba58ef454ca"


def sync_helper(mem,elf):
    """Load the current timed text routine into the old offline state only."""
    before=mem[HELPER:HELPER+80]
    if hashlib.sha256(before).hexdigest()!=OLD_HELPER:
        raise ValueError("Unexpected tent renderer")
    after=elf[HELPER-BASE:HELPER-BASE+80]
    if len(after)!=80 or any(a!=b and i//4 not in (2,3,12)
                             for i,(a,b) in enumerate(zip(before,after))):
        raise ValueError("Incompatible renderer change")
    mem[HELPER:HELPER+80]=after
    blank_tab(mem,base=0,expected=elf)
    # Use the same scalar fill and embedded subject records as this build.
    # The old state's menu names live in a different format. Leave its
    # entire menu path alone because this probe uses timed dialogue only.
    lo,hi=0x1a5ea8,0x1a5f10
    if hashlib.sha256(mem[lo:hi]).hexdigest()!="131aecad775d9f8854b14f64d59427cdc9327803c5de5a79950ca5fe74b5664d":
        raise ValueError("Unexpected preview glyph fill")
    mem[lo:hi]=elf[lo-BASE:hi-BASE]


def read_lines(keys):
    # Use the original offset for the ID, and the ordinal for relocation.
    translated = load("scene")
    src, dst = Disc(), Disc(TARGET)
    try:
        if debug_elf(dst.read(ELF)) != DEBUG_ELF.read_bytes():
            raise ValueError("Debug ELF differs")
        found = {}
        for i in {int(key.split(":")[0]) for key in keys}:
            original, rebuilt = src.entries[i],dst.entries[i]
            def rows(d,e):
                return [r for r in scan(e,d.asset(e)) if r["kind"]=="dialogue"]
            a,b = rows(src,original),rows(dst,rebuilt)
            if len(a)!=len(b):
                raise ValueError(i)
            for r,t in zip(a,b):
                if r["id"] in keys:
                    if t["jp"]!=translated[r["id"]] or r["controls"]!=t["controls"]:
                        raise ValueError(r["id"])
                    found[r["id"]]=t["jp"].strip("<>").rstrip("▽")
        return found
    finally:
        src.close()
        dst.close()


def prepare(pages,names,probe=False):
    if not 1<=len(pages)<=2:
        raise ValueError("One or two pages")
    lines = read_lines([k for page in pages for k in page])
    data = bytearray()
    for page in pages:
        if not 1<=len(page)<=3:
            raise ValueError("One to three rows per page")
        for key in page:
            s = re.sub(r"%(\d{3}[A-Z]|A)",lambda m:names[m[1]],lines[key])
            length = len(s.encode("cp932"))
            print(key,length,s)
            # Optional test in the copied state only. Keep both buffers fixed.
            if length>(64 if probe else 46) or any(c in s for c in "<>\0\r\n▽|"):
                raise ValueError("Check expanded text or markup")
            data.extend(s.encode("cp932")+b"\n")
        data[-1:] = PAGE
    state = STATES / ORIGIN
    with zipfile.ZipFile(state) as z:
        mem = bytearray(z.read("eeMemory.bin"))
    sync_helper(mem,DEBUG_ELF.read_bytes())
    base = 0x1ba4f90
    original = mem[base:base+255]
    start = original.index(PAGE)+len(PAGE)
    if start!=73 or original[start:start+13]!=b"If commanders" or len(data)>255-start:
        raise ValueError(("Unexpected message or pages too large",len(data)))
    print("Preview",preview_slot(),"payload",len(data),"available",255-start)
    # Update both parsed strings. Leave the current page and file tables alone.
    for off in (base,0x1ba5230):
        if mem[off:off+255]!=original or mem[off+255]!=0:
            raise ValueError("Wrong reference state")
        mem[off+start:off+255]=data.ljust(255-start,b" ")
    return state,mem


def apply(state,mem,*,dialogue=True):
    SLOT=preview_slot()
    MARK=STATES / (SLOT.name+".sha256")
    client = Pine()
    if client.read(0x2e63c8,4)!=struct.pack("<I",0x3c08002e):
        raise ValueError("Boot the project debug ELF before preview")
    if SLOT.exists() and (not MARK.exists() or MARK.read_text()!=hashlib.sha256(SLOT.read_bytes()).hexdigest()):
        raise FileExistsError("Slot 8 contains a different state")
    temp = SLOT.with_suffix(".preview")
    with zipfile.ZipFile(state) as z, zipfile.ZipFile(temp,"x") as out:
        for key in z.namelist():
            out.writestr(key,mem if key=="eeMemory.bin" else z.read(key))
    temp.replace(SLOT)
    MARK.write_text(hashlib.sha256(SLOT.read_bytes()).hexdigest())
    client.command(b"\x0a\x08")
    if dialogue:
        print("Loaded preview. Use Circle once per page. Reboot after testing.")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--page",action="append",nargs="+",required=True)
    p.add_argument("--cast",action="append",default=[],help="Test name such as 001C=23")
    p.add_argument("--probe",action="store_true",help="Test wrapping at 47-64 bytes in the copied state")
    p.add_argument("--item",action="append",default=[],help="Item label from disc, e.g. 206A=56")
    p.add_argument("--original-names",action="store_true",help="Preview unmodified cast labels")
    p.add_argument("--original-cast",action="append",default=[],help="Original label for a specific key such as 071A=33")
    p.add_argument("--topic",type=int,help="English topic number in topics.json, starting at 1")
    p.add_argument("--stat",type=int,choices=range(1,6),help="Training stat in CS021 order")
    p.add_argument("--meeting",action="store_true",help="CS044 test date with wide digits and rebuilt Wednesday label")
    p.add_argument("--training",action="store_true",help="CS050 test levels 2 to 3 and CS058 Affection label")
    p.add_argument("--gift",type=int,help="CS064 eligible item ID from the rebuilt disc")
    p.add_argument("--wager",help="CS090 item ID for layout only, or 'max' for a synthetic 15-cell string")
    p.add_argument("--answer",choices=["094A","094B","094C"],help="CS094–096 pronoun or widest answer")
    p.add_argument("--yen",action="append",default=[],choices=["198A","199A","092A","093A"],
                   help="Stress a CS101–103 amount with ten full-width digits")
    p.add_argument("--order",choices=["skill","stat"],help="CS105 training result from disc")
    p.add_argument("--gift-name",type=int,help="CS064 target cast ID with gift-specific display rules")
    p.add_argument("--short-cast",action="append",default=[],help="Apply abbreviated labels to names such as 163B=33")
    p.add_argument("--crush-you",action="store_true",help="CS063 listener pronoun")
    p.add_argument("--request",action="store_true",help="Widest CS069 category from the rebuilt menu")
    p.add_argument("--widest",action="store_true",help="Widest English place, timetable, subject, meal and date venue")
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
    names={k:cast[int(v)]["jp" if a.original_names else "en"] for k,v in [item.split("=") for item in a.cast]}
    for item in a.original_cast:
        token,index=item.split("=")
        if token in names:
            p.error(f"Two labels specified for {token}")
        names[token]=cast[int(index)]["jp"]
    for token in a.yen:
        if token in names:
            p.error("Duplicate loan amount")
        names[token]="１２３４５６７８９０"
    if a.order:
        import training_orders as orders
        from vwf import atlas,measure
        if "202A" in names:
            p.error("Duplicate training order")
        game=Disc(TARGET)
        try:
            choices=orders.options(game.asset(game.entries[orders.MEMBER]))
            skills,stats=choices[:len(orders.SKILLS)],choices[len(orders.SKILLS):]
            if not all(v.isascii() for v in stats) or not all(v.rstrip().endswith(" skill") for v in skills):
                p.error("Unexpected training order text")
            widths=atlas(game.asset(game.entries[10115]))[1]
            names["202A"]=skills[0] if a.order=="skill" else max(stats,key=lambda s:measure(s,widths))
        finally:
            game.close()
    if a.answer:
        import answers
        from vwf import atlas,measure
        if a.answer in names:
            p.error("Duplicate answer token")
        game=Disc(TARGET)
        try:
            data=game.asset(game.entries[answers.MEMBER])
            labels=answers.values(data,a.answer)
            if not all(label.isascii() for label in labels):
                p.error("Expected English answers")
            widths=atlas(game.asset(game.entries[10115]))[1]
            names[a.answer]=max(labels,key=lambda s:measure(s,widths))
        finally:
            game.close()
    if a.item or a.gift is not None or a.wager is not None:
        import item_labels
        game=Disc(TARGET)
        try:
            item_table=item_labels.read_labels(game.asset(game.entries[10119]))
        finally:
            game.close()
        for choice in a.item:
            token,number=choice.split("=")
            if token in names or "%"+token not in item_labels.TOKENS or int(number) not in item_table:
                p.error("Choose a unique item token and a defined item ID")
            names[token]=item_table[int(number)]
    if a.wager is not None:
        from gifts import records
        game=Disc(TARGET)
        try:
            rows=records(game.asset(game.entries[11168]))
            if a.wager=="max":
                cells=max(len(row[2]) for row in rows)
                if cells!=15:
                    p.error("Unexpected wager length")
                label="１２３４５６７８９０１２３４５"
            else:
                matches=[r[2] for r in rows if r[0]!=-1 and str(r[1])==a.wager]
                if len(matches)!=1:
                    p.error("Choose a defined item ID or max")
                label=item_table[int(a.wager)]
            for key in ("185K","185L","090C"):
                if key in names:
                    p.error(f"Two labels specified for {key}")
                names[key]=label
        finally:
            game.close()
    if a.gift is not None:
        from gifts import records,eligible
        game=Disc(TARGET)
        try:
            items=records(game.asset(game.entries[11168]))
            selected=[r for r in items if r[1]==a.gift]
            if len(selected)!=1 or not eligible(selected,game.asset(game.entries[11145])):
                p.error("Choose an eligible CS064 item ID")
            if "391B" in names:
                p.error("Two labels specified for 391B")
            names["391B"]=item_table[a.gift]
        finally:
            game.close()
    if a.gift_name is not None or a.crush_you or a.short_cast:
        from substitutions import CRUSH,SHORT_NAME,TOKENS,replacements
        from extract import entries
        rows=replacements(entries())
        if a.gift_name is not None:
            a.short_cast.append(f"391A={a.gift_name}")
        for value in a.short_cast:
            token,index=value.split("=")
            if token in names or TOKENS.get("%"+token)!=SHORT_NAME or not 0<=int(index)<len(cast):
                p.error("Choose a unique short-name token and valid cast ID")
            jp=cast[int(index)]["jp"]
            names[token]={s:t for s,k,t in rows if k==SHORT_NAME}.get(jp,jp)
        if a.crush_you:
            labels=[t for s,k,t in rows if k==CRUSH]
            if "390B" in names or labels!=["you","you"]:
                p.error("Unexpected CS063 pronoun or duplicate 390B")
            names["390B"]=labels[0]
    if a.request:
        import request_menu
        from vwf import atlas,measure
        game=Disc(TARGET)
        try:
            script=game.asset(game.entries[request_menu.MEMBER])
            options=request_menu.unpack(script[request_menu.START:request_menu.END])[2:]
            if options!=request_menu.categories(game.asset(game.entries[11037])) or "375A" in names:
                p.error("Inconsistent request categories or duplicate 375A")
            widths=atlas(game.asset(game.entries[10115]))[1]
            names["375A"]=max(options,key=lambda s:measure(s,widths))
        finally:
            game.close()
    if a.training:
        game=Disc(TARGET)
        try:
            script=game.asset(game.entries[11145])
            skill=script[480218:480222].decode("cp932")
            stat=script[912087:912091].decode("cp932")
            if (skill,stat)!=("車両","愛情"):
                raise ValueError("Unexpected skill or stat in rebuilt script")
            names.update({"326A":skill,"326B":"２","326C":"３","371D":stat})
        finally:
            game.close()
    if a.meeting:
        from meeting_dates import operands,SELECTORS
        src,dst=Disc(),Disc(TARGET)
        try:
            for i in SELECTORS:
                data=dst.asset(dst.entries[i])
                labels=list(operands(i,src.asset(src.entries[i])))
                if any(data[p:p+2]!=v for p,v in labels):
                    raise ValueError("Preview requires a build with translated CS044 weekdays")
            names.update({"003A":"１２","003B":"３１","003C":labels[2][1].decode()})
        finally:
            src.close()
            dst.close()
    if a.topic is not None:
        topics=list(json.loads(Path("work/glossary/topics.json").read_bytes()).values())
        if not 1<=a.topic<=len(topics):
            p.error("Topic number out of range")
        names.update(dict.fromkeys(("008A","008B","009A","009C","170A","903A","905A","908A","914A"),topics[a.topic-1]))
        if a.topic==15:
            for key in ("903A","905A","914A"):
                names[key]=json.loads(Path("work/glossary/terms.json").read_bytes())["terms"]["あれ"]
    if a.widest:
        from substitutions import TOKENS, replacements
        from extract import entries
        from vwf import atlas,measure
        src=entries()
        widths=atlas(src[10115].path.read_bytes())[1]
        rows=replacements(src)
        for token in ("023Z","028A","140B","140E","146A","032A","310A","316A"):
            names[token]=max((en for jp,kind,en in rows if kind==TOKENS["%"+token]),
                             key=lambda s:measure(s,widths))
        names["140D"]="5"
    if a.stat is not None:
        from substitutions import STAT, replacements
        from extract import entries
        values = [en for jp,kind,en in replacements(entries()) if kind==STAT]
        names["157A"] = values[a.stat-1]
    state,mem=prepare(a.page,names,a.probe)
    if a.apply:
        apply(state,mem)
