"""First mission corrections after the shared assets have been applied."""
import re
from kerning import glyphs
from ui_sheets import Picture

PLACES = [(i,0) for i in (10181,10186,10192,10220,10231,12219,12220,12237,
                           12270,12283,12284,2960)] + [
    (1384,575960),(1389,356576),(1391,356544),
    (11990,143824),(11990,163024),(11990,212304)]


def layout(raw):
    text=raw.decode("cp932")
    for key,old,new in [
        ("sub_kou04","82, 198","135, 198"),
        ("sub_text_17","271, 151","213, 151"),
        ("sub_text_18","271, 318","213, 318"),
        ("arm_text05","271, 271","213, 271"),
        ("arm_num03","217, 247","196, 247")]:
        start=text.index("\t"+key+"\r")
        pos=text.index("\n\tpos\t"+old,start)
        if pos-start>150:
            raise ValueError(key)
        end=text.index("\r",pos)
        if key in ("sub_text_17","sub_text_18","arm_text05"):
            rest=text[end:end+70]
            assert "textsize\t2," in rest
            text=text[:end]+rest.replace("textsize\t2,","textsize\t5,",1)+text[end+len(rest):]
        text=text[:pos]+"\n\tpos\t"+new+text[end:]
    return text.encode("cp932")


def draw(i,off,p,abc):
    def word(s,x,y,w,h,center=False):
        p.clear(x,y,w,h)
        p.write(abc,s,x,y,w,h,center)
    if i==10231:
        word("Will.",0,20,80,20)
    elif i==10192:
        p.clear(0,0,64,48)
        p.write(abc,"Bond",0,0,58,23,True)
    elif i==10220:
        # Keep the oval outline and its dark backing.
        p.clear(4,86,39,16,(0,0,0,128))
        p.write(abc,"Medals",5,86,37,16,True)
    elif i in (10186,12237):
        for n,label,w in [(20,"Side",48),(21,"Depth",62),(22,"Type",72),(23,"Shape",70)]:
            x=(n%5)*92
            p.clear(x,80,92,20)
            p.write(abc,label,x,80,w,20)
    elif i in (10181,12219,12220) or (i==11990 and off!=212304):
        vertical=i==11990
        for y in ([0,24] if i==10181 else [48] if vertical else [0]):
            x=10 if vertical else 76
            grey=off==163024 or i==12220 or y==24
            p.clear(x+1,y+2,35,20,(0,0,0,128))
            p.write(abc,"Aslt",x+1,y+2,35,20,True,True,
                    (110,110,110,128) if grey else (255,255,255,128))
    elif i==11990:
        word("Pay",94,0,40,22)
    elif i==12270:
        p.clear(207,77,20,8)
    elif i in (12283,12284):
        # Cover the original kana including its shadow and light outline.
        p.clear(0,195,246,28,(0,0,0,128))
        p.write(abc,"GUNPARADE ORCHESTRA",1,196,237,25,True,True,(244,45,55,128))
    else:
        p.clear(0,16,72,16)
        p.write(abc,"Enemy",1,16,53,16,False,True)


def apply(assets,widths):
    abc=glyphs(assets[10115],widths)
    for i,offset in PLACES:
        data=bytearray(assets[i])
        p=Picture(data,offset)
        draw(i,offset,p,abc)
        p.save()
        assets[i]=bytes(data)


def hud(elf):
    """Add a third exact-match pass after the font and subject tables."""
    import struct
    from vwf import BASE, emit
    from name_display import Asm
    start, pool = 0x393600, 0x393640
    records = bytearray()
    for jp, en in [("牧原","Maki."),("芝村","Shib."),("源","Gen"),("竜造寺","Ryujo.")]:
        raw = jp.encode("cp932")
        records.extend(bytes([len(raw),len(en)])+raw+en.encode()+b"\0")
    end = pool+len(records)
    if any(elf[start-BASE:end+1-BASE]):
        raise ValueError("HUD space in use")
    jump = lambda a: 0x08000000 | (a >> 2)
    if struct.unpack_from("<II",elf,0x393078-BASE)!=(jump(0x21766c),0x00095542):
        raise ValueError("Unexpected name scan")
    s = Asm()
    s.lui("t3",0x39)
    s.addiu("t3","t3",end)
    s.beq("t1","t3","items")
    s.beq("t2","zero","hud")
    s.code += [jump(0x21766c),0]
    s.label("hud")
    s.lui("t1",0x39)
    s.code += [jump(0x393014),0x25290000 | (pool & 65535)]
    s.label("items")
    s.code += [jump(0x21767c),0]
    code = s.bytes()
    assert start+len(code)<=pool
    elf[start-BASE:start-BASE+len(code)] = code
    elf[pool-BASE:end-BASE] = records
    emit(elf,0x393078,jump(start))


    # Full Map uses a timed text window. Translate its copy before it
    # measures the string. Only match whole squad labels on this window.
    from name_display import TAG_HOOK, PICK_RECORD, words
    pick = (words(elf,TAG_HOOK)&0x3ffffff)<<2
    site = 0x2436b0
    entry = 0x393700
    if words(elf,site)!=0x0c000000|(0x13b250>>2):
        raise ValueError("Unexpected map text setter")
    s = Asm()
    s.lw("t0",0x50,"s1")
    s.lui("t1",0x3d)
    s.addiu("t1","t1",0x5d50)
    s.bne("t0","t1","original")
    s.addiu("sp","sp",-64)
    s.sd("ra",48,"sp")
    s.sd("s1",40,"sp")
    s.sd("a1",32,"sp")
    s.lw("t0",0,"a1")
    s.andi("t0","t0",1)
    s.beq("t0","zero","short")
    s.lw("a1",8,"a1")
    s.b("ready")
    s.label("short")
    s.addiu("a1","a1",1)
    s.label("ready")
    s.move("s1","a1")
    s.lui("t6",0x39)
    s.addiu("t6","t6",pool)
    s.jal(pick+PICK_RECORD)
    s.beq("s1","a1","miss")
    s.move("a1","s1")
    s.jal(0x1074c0)
    s.b("done")
    s.label("miss")
    s.ld("a1",32,"sp")
    s.jal(0x13b250)
    s.label("done")
    s.ld("s1",40,"sp")
    s.ld("ra",48,"sp")
    s.addiu("sp","sp",64)
    s.jr_ra()
    s.label("original")
    s.code += [jump(0x13b250),0]
    code=s.bytes()
    assert entry+len(code)<=0x3938a8 and not any(elf[entry-BASE:entry-BASE+len(code)])
    elf[entry-BASE:entry-BASE+len(code)]=code
    emit(elf,site,0x0c000000|(entry>>2))


def reports(elf):
    """Reuse the exact-value matcher for callsigns, radio tags and reports."""
    from vwf import BASE, emit
    from name_display import TAG_HOOK, words, pick
    site = (words(elf,TAG_HOOK)&0x3ffffff)<<2
    head = ((words(elf,site+12)&65535)<<16) + (words(elf,site+16)&65535)
    if head & 0x8000:
        head -= 65536
    if elf[site-BASE:site-BASE+len(pick(head))]!=pick(head):
        raise ValueError("Unexpected tag lookup")
    def link(at):
        return b"\xff"+at.to_bytes(3,"little")
    def put(at,limit,raw):
        if at+len(raw)>limit or any(elf[at-BASE:at+len(raw)-BASE]):
            raise ValueError(("Report space",len(raw)))
        elf[at-BASE:at+len(raw)-BASE]=raw
    def record(key,label):
        jp=key.encode("cp932")
        en=label.encode("cp932")
        return bytes([len(jp),len(en)])+jp+en+b"\0"
    data=bytearray()
    for jp,en in [("キメラ","Chimera"),("ゴブリンリーダー","Goblin Leader"),
                  ("大勝利","  Major"),("攻勢","Attack"),("難易度","Level"),
                  ("攻撃型作戦大勝利","Major Victory")]:
        data.extend(record(jp,en))
    for i in range(1,9):
        data.extend(record("難易度"+str(i),"Lv. "+str(i)))
    # Preserve the two separate menu and map terminators.
    def score(jp,en):
        return record(jp+"：　　　％",en+"　"*5+"％")
    # Both rows are cached before the mission ends. Retain the original
    # 18-byte allocation, including the fixed-width percent glyph.
    for addr,key,en in [(0x3c02c0,"全体戦果","Enemy "),(0x3c02e0,"全体被害","Losses")]:
        pos=addr-BASE
        if elf[pos:pos+18]!=(key+"：　　　％").encode("cp932"):
            raise ValueError("Unexpected battle summary")
        elf[pos:pos+18]=(en+"　"*5+"％").encode("cp932")
    put(0x3937a0,0x3938a8,data+link(head))
    elf[site-BASE:site-BASE+len(pick(head))]=pick(0x3937a0)
    cards=bytes(elf[0x393640-BASE:0x39366f-BASE])
    put(0x393680,0x393700,cards+score("目標撃破","Target ")+link(0x3937a0))
    needle=bytes.fromhex("4036ce25")
    at=elf.index(needle,0x393700-BASE,0x393798-BASE)
    emit(elf,at+BASE,0x25ce3680)

