"""Exercise the retail call site and original deep-copy argument setup offline."""
import struct
import unittest
from unicorn import Uc, UC_ARCH_MIPS, UC_MODE_MIPS64, UC_MODE_LITTLE_ENDIAN
from unicorn.mips_const import UC_MIPS_REG_A0 as A0, UC_MIPS_REG_A1 as A1, UC_MIPS_REG_A3 as A3
from unicorn.mips_const import UC_MIPS_REG_T0 as T0, UC_MIPS_REG_RA as RA, UC_MIPS_REG_SP as SP
from unicorn.mips_const import UC_MIPS_REG_PC as PC
from unicorn.mips_const import UC_MIPS_REG_GP as GP, UC_MIPS_REG_A2 as A2, UC_MIPS_REG_V1 as V1
import item_labels
from font_storage import FONTS,streams,encode
from gifts import records
from disc import SOURCE, ELF
from extract import entries
from substitutions import replacements, TOKENS, SITE, SET_TEXT, patch_display, STAT
from unicorn.mips_const import UC_MIPS_REG_S5 as S5, UC_MIPS_REG_S6 as S6
from vwf import BASE, names, NAME_POOL, NAME_END, blank_tab


def short(value):
    assert len(value)<=10
    return (bytes([2*len(value)])+value).ljust(12,b"\0")


class SubstitutionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog=entries()
        image=bytearray((SOURCE/ELF).read_bytes())
        blank_tab(image)
        names(image,catalog[12275].path.read_bytes())
        patch_display(image,catalog)
        cls.fonts=item_labels.patch(image,catalog)
        cls.vm=Uc(UC_ARCH_MIPS,UC_MODE_MIPS64|UC_MODE_LITTLE_ENDIAN)
        cls.vm.mem_map(0x100000,0x300000)
        cls.vm.mem_write(0x100000,bytes(image[0x100000-BASE:0x400000-BASE]))
        cls.vm.mem_map(0x800000,0x10000)
        cls.entries=replacements(catalog)
        vm=cls.vm
        vm.mem_map(0x400000,0x400000)
        vm.reg_write(GP,0x43e770)
        def word(address,value):
            vm.mem_write(address,struct.pack("<I",value))
        word(0x436fc0,0x500000)
        word(0x436fa8,0x501000)
        word(0x501618,0x502000)
        word(0x502004,489)
        word(0x502008,0x503000)
        cls.items=records(catalog[11168].path.read_bytes())
        for _,i,jp,_,_ in cls.items:
            p=0x510000+i*128
            word(0x503000+4*i,p)
            raw=jp.encode("cp932")
            if len(raw)<=10:
                vm.mem_write(p+8,short(raw))
            else:
                vm.mem_write(p+8,struct.pack("<III",33,len(raw),p+64))
                vm.mem_write(p+64,raw+b"\0")
        for i,slot,ptr,base in [(10118,0x5001a4,0x504000,0x600000),(10119,0x5001a0,0x505000,0x700000)]:
            word(slot,ptr)
            word(ptr+16,base)
            vm.mem_write(base,cls.fonts[i])

    def probe(self,token,source,expected,external):
        vm=self.vm
        sp=0x808000
        key=short(token.encode())
        value=struct.pack("<III",65,len(source),sp+512) if external else short(source)
        vm.mem_write(sp,b"\xa5"*80)
        vm.mem_write(sp+512,source+b"\0")
        vm.mem_write(sp+256,key)
        vm.mem_write(sp+64,value)
        vm.reg_write(SP,sp)
        vm.reg_write(A0,sp+256)
        vm.reg_write(A1,0)
        vm.emu_start(SITE,SET_TEXT,count=4096)
        self.assertEqual(vm.reg_read(PC),SET_TEXT)
        self.assertEqual(vm.reg_read(RA),SITE+8)
        self.assertEqual(vm.reg_read(SP),sp)
        self.assertEqual(vm.reg_read(A0),sp+256)
        self.assertEqual(vm.mem_read(sp+256,12),key)
        self.assertEqual(vm.mem_read(sp+64,12),value)
        self.assertEqual(vm.mem_read(sp+512,len(source)),source)
        src=vm.reg_read(A1)
        inline=expected and 8<=len(expected)<=10 and token not in item_labels.TOKENS
        if expected and not inline:
            self.assertEqual(src,sp+32)
            self.assertEqual(vm.mem_read(sp+32,8),struct.pack("<II",33,len(expected)))
            self.assertEqual(vm.mem_read(sp,32),b"\xa5"*32)
            self.assertEqual(vm.mem_read(sp+44,20),b"\xa5"*20)
        else:
            self.assertEqual(vm.mem_read(sp,64),b"\xa5"*64)
        self.assertEqual(vm.mem_read(sp+76,4),b"\xa5"*4)
        if expected is None:
            self.assertEqual(src,sp+64)
            return
        self.assertNotEqual(src,sp+64)
        # The original setter finds the destination by key. Exercise its
        # inline copy to return or stop at the allocator-backed range replace.
        vm.reg_write(A0,sp+768)
        vm.mem_write(sp+768,short(b""))
        vm.reg_write(RA,0x1d6e70)
        if inline:
            vm.emu_start(0x13b250,0x1d6e70,count=64)
            self.assertEqual(vm.reg_read(PC),0x1d6e70)
            self.assertEqual(vm.mem_read(sp+768,12),short(expected.encode("ascii")))
            return
        vm.emu_start(0x13b250,0x107570,count=64)
        self.assertEqual(vm.reg_read(PC),0x107570)
        lo,hi=vm.reg_read(A3),vm.reg_read(T0)
        self.assertEqual(hi-lo,len(expected))
        self.assertEqual(vm.mem_read(lo,hi-lo+1),expected.encode("ascii")+b"\0")

    def test_glyph_fallback(self):
        from unicorn.mips_const import UC_MIPS_REG_S3 as S3
        vm=self.vm
        # Check the control-code branch, plus every byte on a missing atlas.
        for start,values in ((0x1a5ca4,range(32)),(0x1a5e7c,range(256))):
            for code in values:
                blank=code in (8,9)
                vm.reg_write(A1,code)
                vm.reg_write(S3,1)
                stop=0x1a5e9c if blank else 0x133418
                vm.emu_start(start,stop,count=16)
                self.assertEqual(vm.reg_read(PC),stop,code)
                self.assertEqual(vm.reg_read(S3),0 if blank else 240,code)
                self.assertEqual(vm.reg_read(A1),code)
        for code in range(32,128):
            vm.reg_write(A1,code)
            vm.emu_start(0x1a5ca4,0x1a5cbc,count=8)
            self.assertEqual(vm.reg_read(PC),0x1a5cbc,code)

    def test_table(self):
        self.assertEqual(len(self.entries),154)
        self.assertEqual([v for _,kind,v in self.entries if kind==STAT],
                         ["Stamina","Willpower","Agility","Charm","Dexterity"])
        table={(term,kind):en for term,kind,en in self.entries}
        for term,kind,en in self.entries:
            raw=term.encode("cp932")
            for token,group in TOKENS.items():
                for external in ([False,True] if len(raw)<=10 else [True]):
                    self.probe(token,raw,table.get((term,group)),external)
            for token in ("%008C","%009B","%001B","%108B","%000A","%071C","%078A","%070B","%157B","%151A","%007A","%023A","%022Z","%140D","%140C","%028B","%170B","%146B","%145A",""):
                self.probe(token,raw,None,True)
            token=next(k for k,g in TOKENS.items() if g==kind)
            self.probe(token,raw+b"!",None,True)
            self.probe(token,raw[:-1]+b"!",None,True)

    def test_restaurants(self):
        self.probe("%032A","食堂".encode("cp932"),"the cafeteria",False)
        self.probe("%032B","食堂".encode("cp932"),None,False)
        self.probe("%146A","水".encode("cp932"),"Water",False)
        self.probe("%146A","スマイル".encode("cp932"),"Smile",True)
        self.probe("%146A","ネギタコお好み焼き".encode("cp932"),"Scallion & Octopus Okonomiyaki",True)
        self.probe("%146A","体育".encode("cp932"),None,False)

    def test_lesson_selection(self):
        for token in ("%140B","%140E"):
            self.probe(token,"家庭".encode("cp932"),"Home Economics",False)
            self.probe(token,"体育".encode("cp932"),"PE",True)
            self.probe(token,"物理・情報".encode("cp932"),None,False)
        self.probe("%028A","物理・情報".encode("cp932"),"Physics, Computing",False)
        self.probe("%028A","音楽・保健・国語・英語".encode("cp932"),"Music, Health, Jpn., Eng.",True)
        self.probe("%028A","音楽・体育・国語・英語".encode("cp932"),"Music, PE, Japanese, English",True)

    def test_pronouns(self):
        for word in ("あなた","君"):
            self.probe("%390B",word.encode("cp932"),"you",False)
            self.probe("%390A",word.encode("cp932"),None,False)
        self.probe("%071B","君".encode("cp932"),None,False)
        for name,short_name in (("紅・エステル・ヴァラ","Estelle"),("飛子室アズサ","Azusa")):
            for tok in ("%391A","%163A","%163B","%164A","%164B","%093B"):
                self.probe(tok,name.encode("cp932"),short_name,True)
                self.probe(tok,"スキピオ".encode("cp932"),None,False)
            self.probe("%164C",name.encode("cp932"),None,True)
            self.probe("%391B",name.encode("cp932"),None,True)
        self.probe("%903A","あれ".encode("cp932"),"that",False)
        self.probe("%903A","将来の夢".encode("cp932"),"hopes and dreams",True)
        self.probe("%903B","あれ".encode("cp932"),None,False)
        for token,en in (("%071A","You"),("%071B","you")):
            for external in (False,True):
                self.probe(token,"あなた".encode("cp932"),en,external)
                self.probe(token,"桜子".encode("cp932"),None,external)
                self.probe(token,b"Player",None,external)

    def test_menu_names(self):
        from study_menu import subjects
        from training_menu import stats
        vm = self.vm
        sp = 0x808000
        entries = []
        addr=0x600000+FONTS[10118][1]+4
        end=addr+NAME_END-NAME_POOL
        while addr<end and vm.mem_read(addr,1)[0]:
            jp,en = vm.mem_read(addr,2)
            self.assertTrue(0<jp<30 and 0<en<24)
            entries.append((vm.mem_read(addr+2,jp),vm.mem_read(addr+2+jp,en)))
            addr+=3+jp+en
            self.assertEqual(vm.mem_read(addr-1,1),b"\0")
        self.assertLessEqual(addr,end)
        self.assertEqual(vm.mem_read(addr,1),b"\0")
        self.assertEqual(len(entries),77)
        for jp,en in {**subjects(),**stats()}.items():
            key=jp.encode("cp932")
            entries.extend(((key,en.encode()),(key+b"!",key+b"!"),(key[:-1],key[:-1])))
        for kind,i,jp,_,_ in self.items:
            raw=jp.encode("cp932")
            en=item_labels.labels()[i].encode() if kind!=-1 else raw
            entries.extend(((raw,en),(raw+b"!",raw+b"!")))
        for raw,expected in entries+[(b"Unknown",b"Unknown")]:
            for inline in ([0,1] if len(raw)<=10 else [0]):
                vm.reg_write(SP,sp)
                vm.reg_write(S5,sp+256)
                vm.reg_write(S6,len(raw))
                vm.reg_write(A0,inline)
                vm.mem_write(sp+256+0x60,struct.pack("<I",sp+512))
                vm.mem_write(sp+256+0x59 if inline else sp+512,bytes(raw)+b"\0")
                vm.emu_start(0x217650,0x21765c,count=8192)
                self.assertEqual(vm.reg_read(PC),0x21765c)
                self.assertEqual(vm.mem_read(sp+256+0x59 if inline else sp+512,len(raw)+1),bytes(raw)+b"\0")
                p = struct.unpack("<I",vm.mem_read(sp+0x78,4))[0]
                self.assertEqual(vm.reg_read(S6),len(expected))
                self.assertEqual(vm.mem_read(p,len(expected)+1),bytes(expected)+b"\0")

    def test_item_names(self):
        for kind,i,jp,_,_ in self.items:
            raw=jp.encode("cp932")
            expected=item_labels.labels().get(i)
            for token in item_labels.TOKENS:
                self.probe(token,raw,expected,True)
                if len(raw)<=10:
                    self.probe(token,raw,expected,False)
            self.probe("%206A",raw[:-1]+b"!",None,True)
            self.probe("%206C",raw,None,True)
            self.probe("%205",raw,None,True)

    def test_missing_items(self):
        raw=self.items[0][2].encode("cp932")
        for addr in (0x436fa8,0x436fc0,0x5001a0,0x505010,0x700008,
                     0x700000+FONTS[10119][1],0x501618,0x502004,0x502008,0x503000):
            saved=bytes(self.vm.mem_read(addr,4))
            try:
                self.vm.mem_write(addr,bytes(4))
                self.probe("%205A",raw,None,True)
            finally:
                self.vm.mem_write(addr,saved)

    def test_font_streams(self):
        # Standard MIPS64 lacks R5900 mult v1,a2,a3. Supply the product
        # directly, executing the rest of the retail loop unmodified.
        vm=self.vm
        self.assertEqual(vm.mem_read(0x1a6734,4),bytes.fromhex("1818c700"))
        vm.mem_write(0x1a6734,bytes(4))
        def native(data,pitch):
            vm.mem_write(0x700000,data+bytes(32))
            for pos in streams(data):
                for reg,val in [(A0,0x700000+pos),(A1,0x805000),(A2,pitch),(A3,pitch*2),
                                (V1,pitch*pitch*2),(RA,0x100000)]:
                    vm.reg_write(reg,val)
                vm.mem_write(0x805000,b"\xcc"*310)
                vm.emu_start(0x1a6730,0x100000,count=9000)
                self.assertEqual(vm.reg_read(PC),0x100000)
                yield bytes(vm.mem_read(0x805000,310))
        try:
            for i,pitch in [(10118,9),(10119,12)]:
                entry=entries()[i]
                self.assertEqual(len(encode(entry,self.fonts[i])),entry.stored)
                original=list(native(entry.path.read_bytes(),pitch))
                self.assertEqual(len(original),4064)
                self.assertEqual(original,list(native(self.fonts[i],pitch)))
        finally:
            vm.mem_write(0x700000,self.fonts[10119])
            vm.mem_write(0x1a6734,bytes.fromhex("1818c700"))

    def test_blank_fill(self):
        from unicorn.mips_const import UC_MIPS_REG_S0 as S0, UC_MIPS_REG_S3 as S3, UC_MIPS_REG_A2 as A2
        vm=self.vm
        for count in (1,7,8,9,180,288):
            for value in (0,240):
                vm.reg_write(S0,0x800000)
                vm.reg_write(S3,value)
                vm.reg_write(A1,count)
                vm.reg_write(A2,0)
                vm.mem_write(0x800055,b"\x77"*(count+2))
                vm.emu_start(0x1a5ea8,0x1a5f38,count=4096)
                self.assertEqual(vm.reg_read(PC),0x1a5f38)
                self.assertEqual(vm.mem_read(0x800055,count+2),b"\x77"+bytes([value])*count+b"\x77")

    def test_new_topics(self):
        from review_batch import conversation_labels
        for token in ("%905A","%908A","%914A"):
            labels=conversation_labels(token)
            self.assertEqual("あれ" in labels,token!="%908A")
            for jp,en in labels.items():
                raw=jp.encode("cp932")
                self.probe(token,raw,en,True)
                for other in (token[:-1]+"B",token[:-1]+"C",token+"0",token[:-1]):
                    self.probe(other,raw,None,True)

    def test_cs042_binding(self):
        from substitutions import awkward_topics
        script=entries()[11145].path.read_bytes()
        self.assertEqual(len(awkward_topics(script)),20)
        for p in (197662,199355,199404,199424):
            with self.assertRaises(ValueError):
                awkward_topics(script[:p]+b"!"+script[p+1:])

    def test_outings(self):
        import json
        from pathlib import Path
        from substitutions import date_venues,outing_venues
        labels=json.loads(Path("work/glossary/terms.json").read_bytes())["locations"]
        script=entries()[11145].path.read_bytes()
        self.assertEqual(len(outing_venues(script,labels)),8)
        for jp,_,en in date_venues(script,labels):
            for external in (True,False):
                self.probe("%316A",jp.encode("cp932"),en,external)
                for token in ("%316B","%316C","%316","%316A0"):
                    self.probe(token,jp.encode("cp932"),None,external)
        for p in (829212,830907,831033,893301,894112,894150):
            with self.assertRaises(ValueError):
                outing_venues(script[:p]+b"!"+script[p+1:],labels)

    def test_venues(self):
        import json
        from pathlib import Path
        from substitutions import date_venues
        labels=json.loads(Path("work/glossary/terms.json").read_bytes())["locations"]
        script=entries()[11145].path.read_bytes()
        venues=date_venues(script,labels)
        self.assertEqual(len(venues),9)
        for jp,_,en in venues:
            raw=jp.encode("cp932")
            for external in (False,True):
                self.probe("%310A",raw,en,external)
                for token in ("%310B","%310C","%310D","%310","%310AX"):
                    self.probe(token,raw,None,external)
        with self.assertRaises(ValueError):
            date_venues(script[:815568]+b"!!"+script[815570:],labels)


if __name__=="__main__":
    unittest.main()
