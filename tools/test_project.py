"""Tests require the original disc and locally extracted files. No writes."""
import json
import random
import re
import struct
import unittest

from build import Disc, ELF, apply_edits, debug_elf, load, plan, sequence
from debug import MASK, PAD
from disc import decompress
from extract import parts, scan
from pack import compress, compact
from strip_jp import validate
from vwf import BASE, atlas, measure


class ProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.disc = Disc()
        # The menu tests check the banks as they were before ui_scripts, the last step.
        import ui_scripts
        from unittest.mock import patch
        cls.before,last = {},ui_scripts.translated
        def record(member,bank):
            cls.before[member] = bank
            return last(member,bank)
        with patch("ui_scripts.translated",record):
            cls.assets,cls.elf,cls.writes = plan(cls.disc)

    @classmethod
    def tearDownClass(cls):
        cls.disc.close()

    def test_codec(self):
        rng = random.Random(19)
        for b in [b"",b"A"*65536,bytes(range(256))*256,
                  bytes(rng.getrandbits(8) for _ in range(8193))]:
            self.assertEqual(decompress(compress(b)),b)

    def test_compact(self):
        rng = random.Random(29)
        for b in [b"", b"A", b"ABCDABCD", b"A"*520, bytes(range(256))*4,
                  b"ABCDwide"+b"ABCDnarrow"*20+b"ABCDwide",
                  bytes(rng.randrange(4) for _ in range(4096)), self.assets[10298]]:
            encoded = compact(b)
            self.assertEqual(decompress(encoded),b)
            self.assertLessEqual(len(encoded),len(compress(b)))
        self.assertLessEqual(len(compact(self.assets[10298]))+16,self.disc.entries[10298].stored)

    def test_multiblock_budget(self):
        from pack import encode,sector_span
        from disc import decode
        original = self.disc.entries[10988]
        middle = self.disc.asset(original)[65536:131072]
        self.assertEqual(sector_span(compress(middle)),10240)
        rng = random.Random(48)
        raw = middle + bytes(rng.randrange(256) for _ in range(3000))
        entry = original._replace(blocks=2,size=len(raw),stored=12288)
        packed = encode(entry,raw)
        self.assertEqual(struct.unpack_from("<i",packed)[0],-8192)
        self.assertEqual(struct.unpack_from("<i",packed,8192)[0],-4096)
        self.assertEqual(decode(entry,packed),raw)
        with self.assertRaises(ValueError):
            encode(entry._replace(stored=10240),raw)

    def test_relocation(self):
        raw = struct.pack("<3I",2,12,14)+b"A\0B\0"
        buf = apply_edits(raw,{12:(1,b"expanded")},True)
        self.assertEqual(parts(buf),[(12,21),(21,23)])
        self.assertEqual(buf[21:],b"B\0")
        with self.assertRaises(ValueError):
            apply_edits(raw,{12:(3,b"x")},True)

    def test_debug_separation(self):
        debug = debug_elf(self.elf)
        diff = {i+BASE for i,(x,y) in enumerate(zip(debug,self.elf)) if x!=y}
        self.assertTrue(diff)
        self.assertTrue(all(PAD+24<=i<PAD+108 for i in diff))
        self.assertEqual(debug[MASK-BASE:MASK-BASE+8],b"\0"*8)

    def test_dialogue_positions(self):
        word = lambda va: struct.unpack_from("<I",self.elf,va-BASE)[0]
        self.assertEqual(word(0x243318),0)
        self.assertEqual(word(0x2432f0),0x0c0864f4)
        for site in (0x242d70,0x242f38,0x1b65ac):
            self.assertEqual(word(site),0x0c000000 | (0x393080>>2))
        from glyphs import lines
        data = [(0,0,0,0,4),(4,0,4,0,12),(16,0,0,26,10)]
        self.assertEqual(list(lines(data)),[data[:2],data[2:]])

    def test_mixed_dialogue(self):
        word = lambda i: struct.unpack_from("<I",self.elf,0x393080-BASE+4*i)[0]
        self.assertEqual([word(i) for i in (1,2,3,10,12,17)],
                         [0x10a00010,0,0,0x15660007,0x2d690019,0x012a280b])
        # The longest original cast label fills the remaining 240 px exactly.
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        text=load("scene")["10544:0002ed"]
        self.assertEqual(measure(text.replace("%001A",""),widths)+240,552)

    def test_short_substitutions(self):
        from extract import TOKEN
        from review_batch import line_width
        tokens = ["%A", "%M", "%E001", "%E002", "%QUES", "%001A"]
        self.assertEqual(TOKEN.findall(" ".join(tokens)), tokens)
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        cast = [{"en":"A","jp":"x"*10}]
        self.assertEqual(line_width("10990:0002b2","<%A!>",widths,cast),240+measure("!",widths))

    def test_cue_bindings(self):
        from cue_roles import trace
        def cues(source):
            return {key:tokens for key,_,_,_,tokens in trace(self.disc.entries,source)}
        roles=cues(10637)
        self.assertEqual(roles[1,10]["%001C"],"heroine")
        for cue in (20,30,31):
            self.assertEqual(roles[1,cue]["%001A"],"heroine")
        roles=cues(10649)
        self.assertEqual(roles[1,3]["%001A"],"heroine")
        self.assertEqual(roles[1,10]["%001B"],"heroine")
        self.assertEqual(roles[1,11],{"%001A":"lead","%042A":"?"})
        self.assertEqual(roles[1,21]["%001A"],"heroine")
        self.assertEqual(cues(10673)[1,21],
                         {"%001D":"friend","%001E":"ally0","%001F":"ally1"})
        self.assertEqual(cues(10696)[1,3],{"%001B":"grudge-holder","%001A":"lead"})
        roles=cues(10712)
        self.assertEqual(roles[1,2],{"%001B":"MP","%001A":"heroine"})
        self.assertEqual(roles[1,10],{"%001A":"MP","%001B":"heroine"})

    def test_objective_bindings(self):
        from cue_roles import trace
        for source, cue, item, minutes in ((10801,3,"sunshine doll",360),
                                          (10803,3,"carpenter's kit",360),
                                          (10805,3,"lumber",360),(10807,4,"Hell Cookie",120)):
            objectives = [tokens for key,_,_,speaker,tokens in trace(self.disc.entries,source)
                          if key==(1,cue) and speaker=="objective"]
            self.assertEqual(objectives,[{"%001A":"item:"+item,"%001T":str(minutes)+"min"}])

    def test_search_bindings(self):
        from cue_roles import trace
        def binding(source, cue):
            result, = [(speaker, tokens) for key,_,_,speaker,tokens in trace(self.disc.entries,source)
                       if key == (1,cue)]
            return result
        self.assertEqual(binding(10882,2),("friend",{"%001A":"search-target","%001B":"mechanic3"}))
        self.assertEqual(binding(10886,11),("friend",{"%001C":"search-target","%001D":"comrade"}))
        self.assertEqual(binding(10898,2),("heroine",{"%001A":"search-target","%001B":"comrade"}))
        self.assertEqual(binding(10892,1),("-",{"%001B":"location"}))
        for source,item in ((10903,"special bento"),(10905,"secret yakisoba roll"),
                            (10918,"special bento"),(10920,"secret yakisoba roll"),(10922,"raw meat")):
            self.assertEqual(binding(source,3),("-",{"%001B":"helper","%001D":"item:"+item}))
            self.assertEqual(binding(source,4),("objective",{"%001B":"helper","%001T":"180min"}))
            self.assertEqual(binding(source,11),("helper",{"%001C":"search-target"}))

        self.assertEqual(binding(10943,5),("-",{"%001D":"item:exam luck charm"}))
        self.assertEqual(binding(10943,6),("objective",{"%001T":"60min"}))
        self.assertEqual(binding(10943,11),("troublemaker",{"%001C":"search-target"}))
        self.assertEqual(binding(10945,2),("mother",{"%001B":"given-name"}))

    def test_topics(self):
        from topics import topic_pairs, widths
        from pathlib import Path
        pairs=list(topic_pairs(self.disc.asset(self.disc.entries[11145])))
        self.assertEqual([k for k,a,b in pairs],list(json.loads(Path("work/glossary/topics.json").read_bytes())))
        tokens,speakers=widths()
        self.assertEqual(tokens,{"%008A":168,"%008B":240,"%009A":264,"%009C":168})
        self.assertEqual(len(speakers),166)
        self.assertEqual({k for k,v in speakers.items() if v==33},{"10969:0011e6","10969:004005"})
        self.assertEqual(speakers["10969:000575"],17)
        self.assertEqual(speakers["10969:003cd3"],25)
        self.assertEqual(set(widths(True)[0].values()),{176})
        from substitutions import SITE, START, LIMIT, patch_display
        from vwf import names
        expected=bytearray(self.disc.read(ELF))
        names(expected,self.disc.entries[12275].path.read_bytes())
        patch_display(expected,self.disc.entries)
        import item_labels
        from vwf import NAME_POOL
        # The item hook now precedes START and must leave the topic routine intact.
        before=bytes(expected[START-BASE:LIMIT-BASE])
        fonts=item_labels.patch(expected,self.disc.entries)
        self.assertEqual(before,expected[START-BASE:LIMIT-BASE])
        for i,data in fonts.items():
            self.assertEqual(self.assets[i],data)
        # Full-name substitution now runs before the item/topic chain.
        # Check the complete forwarding routine and its original destination.
        import cutscenes as c
        import name_display as n
        fates = c.fates(expected,atlas(self.disc.asset(self.disc.entries[10115]))[1])
        avoid = [(a,a+len(b)) for a,b in fates]+[(a,a+0x50) for a in c.LOG_SPACE]
        for at,data in n.patch(expected,avoid):
            expected[at-BASE:at-BASE+len(data)] = data
        import stage_ui
        stage_ui.hud(expected)
        stage_ui.reports(expected)
        target = (n.words(expected,SITE)&0x03ffffff)<<2
        size = len(n.chosen(0,0,0))
        self.assertEqual(self.elf[target-BASE:target-BASE+size],expected[target-BASE:target-BASE+size])
        for lo,hi in ((SITE,SITE+8),(NAME_POOL,LIMIT),(0x39300c,0x393014),(0x21767c,0x217684)):
            self.assertEqual(self.elf[lo-BASE:hi-BASE],expected[lo-BASE:hi-BASE])

    def test_search_comments(self):
        e = self.disc.entries[10888]
        original = self.disc.asset(e)
        rebuilt = self.assets[e.id]
        self.assertEqual(len(parts(rebuilt)),1)
        self.assertLessEqual(len(rebuilt),len(original))
        self.assertEqual(len(re.findall(rb'(?m)^/\*\r?\n(?=\d+,\r?$)',rebuilt)),59)
        def structure(data):
            return [s for s in data[8:].splitlines() if not s.startswith((b"\t",b"/*"))]
        self.assertEqual(structure(original),structure(rebuilt))
        self.assertEqual(len(original.splitlines()),len(rebuilt.splitlines()))

    def test_meeting(self):
        entry = self.disc.entries[10988]
        old,new = self.disc.asset(entry),self.assets[10988]
        self.assertLessEqual(len(new),len(old))
        self.assertEqual(len(parts(new)),26)
        labels = rb'(?m)^/\*([^\r\n]+)\r?\n(?=(\d+),\r?$)'
        self.assertEqual(set(re.findall(labels,new)),set(re.findall(labels,old)))
        self.assertEqual(len(re.findall(labels,old))-len(re.findall(labels,new)),1919)
        def cues(buf):
            return [(r["section"],r["cue"],r["voice"],r["controls"])
                    for r in scan(entry,buf) if r["kind"]=="dialogue"]
        self.assertEqual(cues(old),cues(new))
        self.assertEqual(len(cues(new)),3852)
        # A battle member grows before this script. Use the rebuilt table and
        # locate the containing write, which may now span many members.
        table = self.writes[self.disc.loc("GPOFILES.TBL")[0]]
        offset = struct.unpack_from("<I",table,self.disc.index+20*entry.id+8)[0]
        pos = self.disc.base+offset
        start, = [a for a,data in self.writes.items() if a<=pos< a+len(data)]
        packed = self.writes[start][pos-start:pos-start+entry.stored]
        for i,size in ((0,16384),(16384,8192),(24576,6144)):
            self.assertEqual(struct.unpack_from("<i",packed,i)[0],-size)

    def test_expansions(self):
        from pathlib import Path
        cast = json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        from review_batch import fit_limits, line_width
        self.assertEqual(line_width("10673:000823","%001D, %001E, %001F",widths,cast),528)
        self.assertEqual(line_width("10975:00117c","%044B griped about %044A.",widths,cast),528)
        self.assertEqual(line_width("10975:00117c","%044B griped about %044B.",widths,cast),624)
        self.assertEqual(line_width("10977:000869","%048A startled %048B",widths,cast),534)
        self.assertEqual(line_width("10977:000869","%048A startled %048A",widths,cast),572)
        self.assertGreater(line_width("10673:000823","%001D, %001D, %001F",widths,cast),552)
        self.assertLessEqual(line_width("10696:001116","%001B smeared %001A.",widths,cast),552)
        self.assertGreater(line_width("10696:001116","%001B smeared %001B.",widths,cast),552)
        self.assertEqual(line_width("10394:00096c","%001B ran to %001A.",widths,cast),520)
        self.assertEqual(line_width("10394:00096c","%001B ran to %001B.",widths,cast),558)
        self.assertEqual(line_width("10643:000272","%023B elbowed %023A.",widths,cast),536)
        self.assertEqual(line_width("10643:000272","%023A elbowed %023A.",widths,cast),574)
        for key in ("10436:000e6c","10440:00214e","10447:000464"):
            self.assertLessEqual(line_width(key,"%090A threatened %090B.",widths,cast),552)
            self.assertGreater(line_width(key,"%090B threatened %090B.",widths,cast),552)
        for key,value in load("scene").items():
            if int(key.split(":")[0]) >= 11990:
                continue
            self.assertLessEqual(line_width(key,value,widths,cast),fit_limits(key)[0],key)

    def test_battle_messages(self):
        from battle_trial import translated
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        source = ("{\n\tmsgno\t7\n\tstate\t%s\n#\ttext\told\n\ttext\t<name>\\nb▽c\n}\n")
        def run(text, state="6"):
            return translated((source % state).encode("cp932"),{"7":text},widths).decode("cp932")
        self.assertEqual(run("<name> here.\\nTwo▽Three"),
                         (source % "6").replace("<name>\\nb▽c","<name> here.\\nTwo▽Three"))
        run("<name>\\na\\nb▽c")
        for text,state in (("<name>\\na\\nb▽c","2"),("<name>","6"),("a▽b","6"),
                           ("<name> "+"w"*60+"▽b","6"),("<name>é▽b","6"),("<name> 40% d▽b","6")):
            with self.assertRaises(ValueError):
                run(text,state)
        with self.assertRaises(ValueError):
            translated((source % "6").encode("cp932"),{"8":"x"},widths)

    def test_battle_line_compiler(self):
        from battle_lines import compile_member, wrap
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        self.assertEqual(wrap("One.|Two.▽Three.",widths),"One.\\nTwo.▽Three.")
        self.assertEqual(wrap("w"*8+" "+"w"*30,widths).count("\\n"),1)
        rows = [("1","2","A<name>"),("2","2","B"),("3","6","A<name>")]
        out,bad = compile_member(rows,{"1":"Hi, <name>."},{"B":"Shared."},widths)
        self.assertEqual((out,bad),({"1":"Hi, <name>.","2":"Shared.","3":"Hi, <name>."},[]))
        for english in ({},{"1":"No tag."},{"1":"<name>▽x"},{"1":"<name> 5%"},
                        {"1":"<name>","3":"Not a first use."},{"1":"<name>"+" wwwwwwww"*12}):
            self.assertTrue(compile_member(rows,english,{"B":"Shared."},widths)[1],english)

    def test_several_texts_in_one_message(self):
        from battle_lines import messages
        from battle_trial import BRIEFING, NOTICES, fits, translated
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        source = b"{\n\tmsgno\t7\n\tstate\t0\n\ttext\ta\n\tvoice\t2\n\ttext\tb\n}\n"
        self.assertEqual(messages(source),[("7.0","0","a"),("7.1","0","b")])
        self.assertEqual(translated(source,{"7.0":"One.","7.1":"Two."},widths),
                         source.replace(b"\ta\n",b"\tOne.\n").replace(b"\tb\n",b"\tTwo.\n"))
        with self.assertRaises(ValueError):
            translated(source,{"7":"One."},widths)
        line = "n"*35
        fits("7","0",line,widths,BRIEFING)
        with self.assertRaises(ValueError):
            fits("7","0",line,widths)
        fits("7","2","i"*34,widths,NOTICES)
        for text in ("i"*35,"a\\nb"):
            with self.assertRaises(ValueError):
                fits("7","2",text,widths,NOTICES)

    def test_squad_files(self):
        """The squad, shared, briefing and notice files are complete and fit their windows."""
        from battle_lines import messages
        from battle_trial import EN, ready, translated
        from build import grow
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        self.assertEqual(ready(),list(range(5038,5115)))
        for member in ready():
            with self.subTest(member=member):
                entry = self.disc.entries[member]
                source = self.disc.asset(entry)
                rows = json.loads((EN/f"battle_{member}.en.json").read_bytes())
                self.assertEqual(set(rows),{n for n,_,_ in messages(source)})
                data = translated(source,rows,widths,member)
                # A second text in a message must not stay in Japanese.
                self.assertTrue(all(t.replace("▽","").isascii() for _,_,t in messages(data)))
                self.assertEqual([r[:2] for r in messages(data)],[r[:2] for r in messages(source)])
                if member==5074:
                    blob,grown = grow(entry,data)
                    self.assertGreater(grown.stored,entry.stored)
                    self.assertEqual((grown.size,len(blob),grown.stored%2048),(len(data),grown.stored,0))

    def test_cutscenes(self):
        """Every cutscene is complete, fits its window and keeps its commands."""
        import cutscenes as c
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        self.assertEqual(len(c.ready()),19)
        exports = {m:json.loads(c.path(m).read_bytes()) for m in c.ready()}
        for member, lines in exports.items():
            self.assertTrue(lines, member)
            c.check(member, lines, widths)
        if any(c.SOURCES.glob("*.txt")):
            self.assertEqual(exports, c.sources())
        for member in c.ready():
            with self.subTest(member=member):
                entry = self.disc.entries[member]
                data = c.asset(entry,widths)
                if member==c.SEQUENCE:
                    self.assertFalse(any(re.search("[\u3041-\u30fa\u4e00-\u9fff]",r["jp"]) for r in scan(entry,data)))
                    continue
                commands = lambda b: [l for l in b.split(b"\r\n") if l and not l.startswith((b"\t","【".encode("cp932")))]
                self.assertEqual(commands(data),commands(self.disc.asset(entry)))
                for line in data.decode("cp932").split("\r\n"):
                    if line.startswith("\t"):
                        self.assertTrue(c.FILLED.sub("",line).replace("\u3000","").isascii(),line)
        trial = c.asset(self.disc.entries[12096],widths).decode("cp932").split("\r\n")
        court = next(i for i,l in enumerate(trial) if "frontline court" in l)
        self.assertEqual(trial[court-1],"【Officer】")  # a second page keeps its speaker
        with self.assertRaises(ValueError):
            c.check(12086,["a\nb\nc\nd"],widths)
        with self.assertRaises(ValueError):
            c.check(12063,["wait for me"],widths)

    def test_fates(self):
        """All 14 fates are English, whole and read by the code that chose the originals."""
        import cutscenes as c
        from disc import ELF
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        elf = bytearray(self.disc.read(ELF))
        old = bytes(elf)
        for at,data in c.fates(old,widths):
            elf[at-c.ELF_BASE:at-c.ELF_BASE+len(data)] = data
        shown = []
        for a in c.FATE_CODE:
            p = a-c.ELF_BASE
            if elf[p:p+4]!=old[p:p+4]:
                at = 0x3b0000+struct.unpack_from("<H",elf,p)[0]-c.ELF_BASE
                shown.append(elf[at:elf.index(0,at)].decode("ascii"))
        rows = json.loads(c.FATES.read_bytes())
        self.assertEqual(sorted(shown),sorted(rows.values()))
        # The keys the code compares with sit between the fates and must not move.
        for key in ("魅力","所持金","幻視","同調","軍事知識","世界知識","不利","劣勢","統率","参謀","器用さ","性別"):
            raw = key.encode("cp932")+b"\0"
            at = old.index(raw,0x3b2880-c.ELF_BASE)
            self.assertEqual(elf[at:at+len(raw)],raw)

    def test_cast_names(self):
        """The character tables get English names and keep every other byte."""
        import cast_names as n
        names = n.glossary()
        shorts = set()
        for m in n.MEMBERS:
            old = self.disc.asset(self.disc.entries[m])
            new, records = n.convert(old, names)
            self.assertEqual(n.LINE.sub(b"", new), n.LINE.sub(b"", old))
            # The full name is a key in scripts, battle data and the program, so it stays.
            values = {(x.group(2), x.group(3)) for x in n.LINE.finditer(new)}
            self.assertEqual({v for k, v in values if k == b"name"}, {x.group(3) for x in n.LINE.finditer(old) if x.group(2) == b"name"})
            self.assertFalse(re.search(rb"[\x81-\x9f\xe0-\xfc]", b"".join(v for k, v in values if k != b"name")))
            # IDs and code names are what scripts and saves refer to.
            for key in (rb"globalId\t+\d+", rb"charaId\t+\d+", rb"codeName\t+\w+"):
                self.assertEqual(re.findall(key, new), re.findall(key, old))
            shorts.update(r["shortName"] for r in records)
        self.assertEqual(len(shorts) > 50, True)
        self.assertIn("Estelle", shorts)

    def test_name_display(self):
        """Cutscene lines get English names; reused log space and the fates don't overlap."""
        import cutscenes as c
        import name_display as n
        from disc import ELF
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        old = self.disc.read(ELF)
        fates = c.fates(old, widths)
        used = [(at, at + len(d)) for at, d in fates] + [(a, a + 0x50) for a in c.LOG_SPACE]
        edits = n.patch(old, used)
        elf = bytearray(old)
        # The fates blank their space and then write into it. Only the new edits
        # must stay clear of the fates and of each other.
        spans = list(used)
        for at, data in fates:
            elf[at - n.ELF_BASE:at - n.ELF_BASE + len(data)] = data
        for at, data in edits:
            for a, b in spans:
                self.assertFalse(a < at + len(data) and at < b, hex(at))
            spans.append((at, at + len(data)))
            elf[at - n.ELF_BASE:at - n.ELF_BASE + len(data)] = data
        # Every reused log message now prints an empty string.
        for at, data in edits:
            if len(data) == 4 and at < 0x380000 and at not in n.hooks():
                w = struct.unpack("<I", data)[0]
                for j in range(1, 10):
                    v = struct.unpack_from("<I", elf, at - n.ELF_BASE - 4 * j)[0]
                    if v >> 26 == 15 and (v >> 16) & 31 == (w >> 21) & 31:
                        lo = w & 0xffff
                        target = ((v & 0xffff) << 16) + (lo - 0x10000 if lo & 0x8000 else lo)
                        self.assertEqual(elf[target - n.ELF_BASE], 0, hex(at))
                        break
        for site in n.HOOKS:
            self.assertEqual(struct.unpack_from("<I", old, site - n.ELF_BASE)[0], 0x0c000000 | (n.COPY >> 2))
        self.assertEqual(struct.unpack_from("<I", old, n.TAG_HOOK - n.ELF_BASE)[0], n.TAG_WORD)
        try:
            from unicorn import Uc, UC_ARCH_MIPS, UC_MODE_MIPS32, UC_MODE_LITTLE_ENDIAN
            from unicorn.mips_const import UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3, UC_MIPS_REG_RA, UC_MIPS_REG_SP, UC_MIPS_REG_V0, UC_MIPS_REG_S1
        except ImportError:
            self.skipTest("unicorn is not installed")
        from unicorn.mips_const import UC_MIPS_REG_T3
        scan_at = n.log_runs(old, used)[0][0] + 8
        table_at = (scan_at + len(n.scan()) + 3) & ~3
        cpu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 + UC_MODE_LITTLE_ENDIAN)
        cpu.mem_map(0, 0x2000000)
        cpu.mem_write(n.ELF_BASE, bytes(elf))
        cases = {"the seeker 金城\u3000美姫": b"the seeker Miki Kinjo",
                 "スキピオ・ヌマ・ブフリコラと小島\u3000空、小島\u3000航": b"Scipio Numa Bufricola\x82\xc6Sora Kojima\x81\x41Ko Kojima",
                 "空を見上げた": None}
        for text, want in cases.items():
            raw = text.encode("cp932")
            cpu.mem_write(0x1000000, raw + b"\0")
            for reg, value in ((UC_MIPS_REG_A0, 0x1000000), (UC_MIPS_REG_A1, 0x1000000 + len(raw)),
                               (UC_MIPS_REG_A2, 0x1100000), (UC_MIPS_REG_A3, 0x1100000 + 960),
                               (UC_MIPS_REG_T3, table_at),
                               (UC_MIPS_REG_RA, 0x1fff000), (UC_MIPS_REG_SP, 0x1f00000)):
                cpu.reg_write(reg, value)
            cpu.emu_start(scan_at, 0x1fff000, count=500000)
            end = cpu.reg_read(UC_MIPS_REG_V0)
            if want is None:
                self.assertEqual(end, 0)
            else:
                self.assertEqual(bytes(cpu.mem_read(0x1100000, end - 0x1100000)), want)
        # Battle tags accept exact display labels as well as full names.
        hooked = {at: (struct.unpack("<I", d)[0] & 0x3ffffff) << 2 for at, d in edits if at in n.hooks()}
        pick_at = hooked[n.TAG_HOOK]
        cases = {"源": b"Gen", "金城\u3000美姫": b"Miki Kinjo", "小島\u3000航": b"Ko Kojima",
                 "小島\u3000航空": None, "小島": None, "": None}
        for text, want in cases.items():
            raw = text.encode("cp932")
            cpu.mem_write(0x1000000, raw + b"\0")
            for reg, value in ((UC_MIPS_REG_A0, 0x11), (UC_MIPS_REG_A1, 0x1000000), (UC_MIPS_REG_A2, 0x22),
                               (UC_MIPS_REG_A3, 0x33), (UC_MIPS_REG_RA, 0x1fff000), (UC_MIPS_REG_S1, 0)):
                cpu.reg_write(reg, value)
            cpu.emu_start(pick_at, 0x1fff000, count=100000)
            got = cpu.reg_read(UC_MIPS_REG_S1)
            self.assertEqual([cpu.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3)],
                             [0x11, 0x1000000, 0x22, 0x33])
            if want is None:
                self.assertEqual(got, 0x1000000)
            else:
                self.assertEqual(bytes(cpu.mem_read(got, len(want) + 1)), want + b"\0")
        # Scenario tokens: set_txtchg's value object becomes an English descriptor,
        # then the substitution routine runs with ra and a0 unchanged.
        then = (struct.unpack_from("<I", old, n.SITE - n.ELF_BASE)[0] & 0x3ffffff) << 2
        self.assertEqual(struct.unpack_from("<I", old, n.SITE - n.ELF_BASE)[0] >> 26, 3)
        cases = {"竜造寺\u3000紫苑": b"Shion Ryuzoji", "小島\u3000航": b"Ko Kojima",
                 "小島\u3000航空": None, "小島": None, "": None}
        for long in (True, False):
            for text, want in cases.items():
                raw = text.encode("cp932")
                if not long and len(raw) > 10:
                    continue
                obj, sp = 0x1200000, 0x1300000
                cpu.mem_write(sp + n.TEMP, bytes(12))
                if long:
                    cpu.mem_write(0x1000000, raw + b"\0")
                    cpu.mem_write(obj, struct.pack("<III", 0x41, len(raw), 0x1000000))
                else:
                    cpu.mem_write(obj, bytes((len(raw) << 1,)) + raw + bytes(11 - len(raw)))
                for reg, value in ((UC_MIPS_REG_A0, 0x11), (UC_MIPS_REG_A1, obj),
                                   (UC_MIPS_REG_RA, 0x1fff000), (UC_MIPS_REG_SP, sp)):
                    cpu.reg_write(reg, value)
                cpu.emu_start(hooked[n.SITE], then, count=100000)
                self.assertEqual([cpu.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_RA, UC_MIPS_REG_SP)],
                                 [0x11, 0x1fff000, sp])
                a1 = cpu.reg_read(UC_MIPS_REG_A1)
                if want is None:
                    self.assertEqual(a1, obj, text)
                else:
                    self.assertEqual(a1, sp + n.TEMP)
                    head, size, at = struct.unpack("<III", cpu.mem_read(a1, 12))
                    self.assertEqual((head, bytes(cpu.mem_read(at, size))), (0x21, want))
        # Window elements: whole labels and full names only, and s1, sp and ra survive.
        from unicorn import UC_MODE_MIPS64
        cpu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS64 + UC_MODE_LITTLE_ENDIAN)
        cpu.mem_map(0, 0x2000000)
        cpu.mem_write(n.ELF_BASE, bytes(elf))
        seen = {}
        def taken(cpu, address, size, _):
            a1 = cpu.reg_read(UC_MIPS_REG_A1)
            head, size, at = struct.unpack("<III", cpu.mem_read(a1, 12))
            seen["object"] = a1
            seen["text"] = bytes(cpu.mem_read(at, size) if head & 1 else cpu.mem_read(a1 + 1, (head & 0xff) >> 1))
        from unicorn import UC_HOOK_CODE
        cpu.hook_add(UC_HOOK_CODE, taken, begin=n.SET_TEXT, end=n.SET_TEXT)
        cpu.mem_write(n.SET_TEXT, struct.pack("<II", 0x03e00008, 0))
        cases = {jp.decode("cp932"): en for jp, en in n.labels() + n.table()}
        whole = dict(cases)
        # Text joined from a known name and something else, as in the map title.
        cases.update({"女子": None, "空を見る": None, "Classroom": None, "": None, "59": None,
                      "通信室 Map": b"Comms Room Map", "Time up: 金城　美姫": b"Time up: Miki Kinjo",
                      "竜造寺　紫苑 arrived": b"Shion Ryuzoji arrived",
                      "竜造寺　紫苑 - 女 - 教室": "Shion Ryuzoji - 女 - Classroom".encode("cp932"),
                      "金城　美姫" * 120: None})       # too long for the buffer: left alone
        for text, want in cases.items():
            raw = text.encode("cp932")
            for long in (True, False):
                if not long and len(raw) > 10:
                    continue
                obj, sp = 0x1200000, 0x1300000
                if long:
                    cpu.mem_write(0x1000000, raw + b"\0")
                    cpu.mem_write(obj, struct.pack("<III", 0x41, len(raw), 0x1000000))
                else:
                    cpu.mem_write(obj, bytes((len(raw) << 1,)) + raw + bytes(11 - len(raw)))
                for reg, value in ((UC_MIPS_REG_A0, 0x11), (UC_MIPS_REG_A1, obj), (UC_MIPS_REG_A2, 7),
                                   (UC_MIPS_REG_RA, 0x1fff000), (UC_MIPS_REG_SP, sp), (UC_MIPS_REG_S1, 0x55)):
                    cpu.reg_write(reg, value)
                seen.clear()
                cpu.emu_start(hooked[n.LABEL_HOOK], 0x1fff000, count=5000000)
                self.assertEqual(seen.get("text"), want or raw, text[:30])
                if want is None:
                    self.assertEqual(seen["object"], obj)
                self.assertEqual([cpu.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A2, UC_MIPS_REG_RA,
                                 UC_MIPS_REG_SP, UC_MIPS_REG_S1)], [0x11, 7, 0x1fff000, sp, 0x55])
        # Unit Setup boxes: the item lookup is stubbed here (test_substitutions.py runs it).
        import item_labels
        from unicorn.mips_const import UC_MIPS_REG_S6, UC_MIPS_REG_T0
        lookup, item = item_labels.program()[1]["lookup"], "彼方Ｓ型".encode("cp932")
        cpu.mem_write(lookup, struct.pack("<II", 0x00e00008, 0))     # jr a3: a miss
        cpu.mem_write(0x1100000, b"Kanata S\0")
        def found(cpu, *_):
            text = bytes(cpu.mem_read(cpu.reg_read(UC_MIPS_REG_T0), cpu.reg_read(UC_MIPS_REG_A2)))
            if text == item:
                cpu.reg_write(UC_MIPS_REG_T0, 0x1100000)
                cpu.reg_write(UC_MIPS_REG_S6, 8)
        cpu.hook_add(UC_HOOK_CODE, found, begin=lookup, end=lookup)
        for setter in (n.HANGAR_TEXT, n.JOIN_TEXT):
            cpu.hook_add(UC_HOOK_CODE, taken, begin=setter, end=setter)
        cpu.mem_write(n.SET_TEXT, struct.pack("<I", 0x0000000d))     # break: the wrong setter
        # The overlay's joined messages use the same routine with another setter.
        for entry, setter, other in ((hooked[n.HANGAR_HOOK], n.HANGAR_TEXT, n.JOIN_TEXT),
                                     (n.joined_at(), n.JOIN_TEXT, n.HANGAR_TEXT)):
            cpu.mem_write(setter, struct.pack("<II", 0x03e00008, 0))
            cpu.mem_write(other, struct.pack("<I", 0x0000000d))      # break: the wrong setter
            for text, want in {"彼方Ｓ型": b"Kanata S", "源　健司": whole["源　健司"], "Assault": None, "": None,
                               "女子": None, "百翼長": whole["百翼長"], "なし": whole["なし"]}.items():
                raw, obj, sp = text.encode("cp932"), 0x1200000, 0x1300000
                cpu.mem_write(obj, bytes((len(raw) << 1,)) + raw + bytes(11 - len(raw)))
                keep = {UC_MIPS_REG_A0: 0x11, UC_MIPS_REG_A2: 7, UC_MIPS_REG_RA: 0x1fff000, UC_MIPS_REG_SP: sp,
                        UC_MIPS_REG_S1: 0x55, UC_MIPS_REG_S6: 0x66}
                for reg, value in {**keep, UC_MIPS_REG_A1: obj}.items():
                    cpu.reg_write(reg, value)
                seen.clear()
                cpu.emu_start(entry, 0x1fff000, count=5000000)
                self.assertEqual(seen.get("text"), want or raw, text)
                keep.pop(UC_MIPS_REG_A0), keep.pop(UC_MIPS_REG_A2)
                self.assertEqual({r: cpu.reg_read(r) for r in keep}, keep)
        # The room name's cells must hold the English, and nothing else changes.
        from unicorn.mips_const import UC_MIPS_REG_S0
        cpu.mem_write(n.MAKE_STRING, struct.pack("<II", 0x03e00008, 0))
        for text, want in {**whole, "女子": None, "教室の": None}.items():
            raw, obj, hud = text.encode("cp932"), 0x1200000, 0x1250000
            cpu.mem_write(0x1000000, raw + b"\0")
            cpu.mem_write(obj, struct.pack("<III", 0x41, len(raw), 0x1000000))
            cpu.mem_write(hud + 0x3c, struct.pack("<I", len(raw) // 2))
            for reg, value in ((UC_MIPS_REG_A0, 0x11), (UC_MIPS_REG_A1, 0x22), (UC_MIPS_REG_S0, obj),
                               (UC_MIPS_REG_S1, hud), (UC_MIPS_REG_RA, 0x1fff000), (UC_MIPS_REG_SP, 0x1300000)):
                cpu.reg_write(reg, value)
            cpu.emu_start(hooked[n.ROOM_HOOK], 0x1fff000, count=200000)
            got = struct.unpack("<I", cpu.mem_read(hud + 0x3c, 4))[0]
            self.assertEqual([cpu.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_S0,
                             UC_MIPS_REG_S1, UC_MIPS_REG_RA)], [0x11, 0x22, obj, hud, 0x1fff000])
            self.assertEqual(got, n.cells(len(want)) if want else len(raw) // 2, text)

    def test_gaze_and_items(self):
        from pathlib import Path
        from review_batch import line_width
        cast = json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        data = self.disc.asset(self.disc.entries[11168])
        items = re.findall(rb'^\s*i\d+\s+[^"\n]*"([^"]*)"',data,re.M)
        self.assertEqual((len(items),max(map(len,items))),(489,30))
        self.assertEqual(line_width("10983:00013d","%075A",widths,cast),360)
        for i in (10981,10984,11004,11010,11011):
            entry = self.disc.entries[i]
            rows = [r for r in scan(entry,entry.path.read_bytes())
                    if r["kind"]=="dialogue" and r["controls"]==["<","%037A","%037B",">"]]
            self.assertEqual(len(rows),177 if i==11011 else 59)
            for r in rows:
                self.assertEqual(line_width(r["id"],"%037A avoided %037B's gaze.",widths,cast),552)
                self.assertGreater(line_width(r["id"],"%037A avoided %037A's gaze.",widths,cast),552)
        for key in ("10984:000057","10984:000c3c"):
            self.assertEqual(line_width(key,"%071A looked at %071B.",widths,cast),552)
            self.assertGreater(line_width(key,"%071A looked at %071A.",widths,cast),552)

    def test_cs042_pairs(self):
        from pathlib import Path
        from review_batch import line_width
        cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        widths=atlas(self.disc.asset(self.disc.entries[10115]))[1]
        script=self.disc.asset(self.disc.entries[11145])
        base=197623
        for off,name in ((0x66e,b"chr"),(0x676,b"act"),(0x67e,b"name"),(0x14b3,b"pas")):
            self.assertEqual(script[base+off:base+off+len(name)+1],name+b"\0")
        for p,num,key in [(202847,"037",None),(203690,"915","11010:0057a0"),
                          (204553,"105","11010:0076e3"),(205218,"106","11010:008a9e")]:
            a,b="%"+num+"A","%"+num+"B"
            self.assertEqual(script[p:p+6],a.encode()+b"\0")
            self.assertEqual(script[p+49:p+55],b.encode()+b"\0")
            self.assertEqual(script[p+20:p+34],bytes.fromhex("6e065c8100007606798000007e06"))
            if not key:
                self.assertEqual(script[p+69:p+85],bytes.fromhex("6e065c01000070617300798000007e06"))
                continue
            self.assertEqual(script[p+69:p+83],bytes.fromhex("6e065c810000b314798000007e06"))
            self.assertLessEqual(line_width(key,a+" and "+b+" split up.",widths,cast),552)
            self.assertGreater(line_width(key,a+" and "+a+" split up.",widths,cast),552)

    def test_cs100_pairs(self):
        from pathlib import Path
        from review_batch import line_width
        cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        widths=atlas(self.disc.asset(self.disc.entries[10115]))[1]
        script=self.disc.asset(self.disc.entries[11145])
        base=207365
        for off,name in ((105,b"chr"),(113,b"act"),(121,b"name"),(433,b"pas")):
            self.assertEqual(script[base+off:base+off+len(name)+1],name+b"\0")
        for p,num,key in [(207723,"915","11068:003852"),(208193,"105","11068:0057bf"),
                          (208474,"106","11068:006b78")]:
            a,b="%"+num+"A","%"+num+"B"
            self.assertEqual(script[p:p+6],a.encode()+b"\0")
            self.assertEqual(script[p+49:p+55],b.encode()+b"\0")
            self.assertEqual(script[p+20:p+34],bytes.fromhex("69005c8100007100798000007900"))
            suffix="69005c01000070617300798000007900" if num=="915" else "69005c810000b101798000007900"
            self.assertEqual(script[p+69:p+69+len(suffix)//2],bytes.fromhex(suffix))
            self.assertLessEqual(line_width(key,a+" and "+b+" split up.",widths,cast),552)
            self.assertGreater(line_width(key,a+" and "+a+" split up.",widths,cast),552)

    def test_meeting_dates(self):
        from meeting_dates import DATE,SELECTORS,operands,translated
        from review_batch import line_width
        from pathlib import Path
        widths=atlas(self.disc.asset(self.disc.entries[10115]))[1]
        cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        entry=self.disc.entries[11012]
        rows=[r for r in scan(entry,entry.path.read_bytes()) if r["controls"][:3]==DATE]
        self.assertEqual(len(rows),53)
        for r in rows:
            self.assertEqual(line_width(r["id"],"".join(DATE),widths,cast),120)
        for i in SELECTORS:
            data=self.disc.asset(self.disc.entries[i])
            result=translated(i,data)
            self.assertEqual(len(result),len(data))
            self.assertEqual([label.decode() for _,label in operands(i,data)],
                             "Mo Tu We Th Fr Sa Su".split())
            self.assertEqual({j for j,(a,b) in enumerate(zip(data,result)) if a!=b},
                             {off+j for off,_ in operands(i,data) for j in range(2)})
            with self.assertRaises(ValueError):
                translated(i,result)

    def check_actor_pairs(self,base,bindings):
        script=self.disc.asset(self.disc.entries[11145])
        for off,name in ((195,b"chr"),(203,b"act"),(211,b"name"),(611,b"pas")):
            self.assertEqual(script[base+off:base+off+len(name)+1],name+b"\0")
        for p,num,refs in bindings:
            act=bytes.fromhex("c3005c810000cb0079800000d300")
            pas=bytes.fromhex("c3005c810000630279800000d300")
            self.assertEqual(script[p:p+6],("%"+num+"A").encode()+b"\0")
            self.assertEqual(script[p+49:p+55],("%"+num+"B").encode()+b"\0")
            self.assertEqual(script[p+20:p+34],act)
            if num=="912":
                self.assertEqual(script[p+69:p+85],bytes.fromhex("c3005c0100007061730079800000d300"))
            else:
                self.assertEqual(script[p+69:p+83],pas)
            for ref in refs:
                for off,tgt,sym in [(ref,p,act),(ref+45,p+49,pas)]:
                    self.assertEqual(base+int.from_bytes(script[off:off+2],"little"),tgt)
                    self.assertEqual(script[off+16:off+30],sym)
    def test_cs056_pairs(self):
        self.check_actor_pairs(211285,[
            (211821,"912",[213899]),(212048,"913",[214116]),
            (212274,"035",[214322]),(212801,"038",[214787]),
            (213175,"039",[215153]),(213468,"037",[215438,215666])])
        data=self.disc.asset(self.disc.entries[11145])
        for pos,token,variable in [(914168,"371B","name"),(914205,"371D","pName"),
                                   (915750,"372B","name"),(915787,"372C","pName")]:
            self.assertEqual(data[pos:pos+6],("%"+token).encode()+b"\0")
            base = 911679 if token.startswith("371") else 914296
            ref = base+int.from_bytes(data[pos+20:pos+22],"little")
            self.assertEqual(data[ref:ref+len(variable)+1],variable.encode()+b"\0")

    def test_cs043_pairs(self):
        from pathlib import Path
        from review_batch import line_width
        cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        widths=atlas(self.disc.asset(self.disc.entries[10115]))[1]
        self.check_actor_pairs(209089,[(209625,"912",[210469]),(209852,"913",[210686]),
                                       (210066,"037",[210892,211131])])
        for suffix in ("003c5f","005897","003ce4","00591c"):
            key="11011:"+suffix
            msg=("%912A eyed %912B gravely." if suffix in ("003c5f","005897")
                 else "%913A met %913B's gaze.")
            self.assertLessEqual(line_width(key,msg,widths,cast),552)
            self.assertGreater(line_width(key,msg.replace("B","A"),widths,cast),552)

    def test_group_conversation(self):
        from substitutions import labels, TOPIC, TOKENS
        data = self.disc.asset(self.disc.entries[11145])
        words = [m[1].decode("cp932") for m in
                 re.finditer(rb"Z\x01\0\0([^\0]+)\0",data[752196:753700])]
        self.assertEqual(words[0],"%170A")
        self.assertEqual(TOKENS[words[0]],TOPIC)
        mapping = labels(self.disc.entries)
        with open("work/glossary/topics.json","rb") as f:
            glossary = json.load(f)
        self.assertEqual([mapping[k] for k in words[1:]],[(TOPIC,s) for s in glossary.values()])

    def test_event_titles(self):
        import event_titles as titles
        import meeting_dates, request_menu
        found=set()
        glossary=titles.labels()
        for member in titles.DIGEST:
            data=self.disc.asset(self.disc.entries[member])
            if member==11145:
                data=request_menu.translated(meeting_dates.translated(member,data))
            out=titles.translated(member,data)
            self.assertEqual(len(data),len(out))
            self.assertEqual(list(titles.sections(data)),list(titles.sections(out)))
            before=dict(titles.inline_titles(data))
            after=dict(titles.inline_titles(out))
            self.assertEqual(before.keys(),after.keys())
            cursor=0
            for pos,jp in before.items():
                self.assertEqual(data[cursor:pos],out[cursor:pos])
                self.assertEqual(after[pos].strip(),glossary[jp])
                found.add(jp)
                cursor=pos+len(jp.encode("cp932"))
                self.assertEqual(out[cursor],0)
            self.assertEqual(data[cursor:],out[cursor:])
            if "11045:000091" in load("scene"):
                if member==11145 and "11051:0004f1" in load("scene"):
                    import study_menu
                    out=study_menu.translated(member,out)
                if member==11145 and "11052:001460" in load("scene"):
                    import work_menu
                    out=work_menu.translated(member,out)
                if member==11145 and "11053:0004dd" in load("scene"):
                    import training_menu
                    out=training_menu.translated(member,out)
                if member==11145 and "11058:000d34" in load("scene"):
                    import wager_menu
                    out=wager_menu.translated(member,out)
                if member==11145 and "11059:000cfc" in load("scene"):
                    import actor_menu
                    out=actor_menu.translated(member,out)
                if member==11145 and "11061:00149d" in load("scene"):
                    import answers
                    out=answers.translated(out)
                if member==11145 and "11069:002edb" in load("scene"):
                    import loan_menu
                    out=loan_menu.translated(member,out)
                if member==11145 and "11073:000c9a" in load("scene"):
                    import training_orders
                    out=training_orders.translated(out)
                if member==11145 and "11077:00110a" in load("scene"):
                    import item_menu
                    out=item_menu.translated(out)
                self.assertEqual(self.before.get(member,self.assets[member]),out)
        self.assertEqual(found,glossary.keys())
        self.assertEqual(len(found),52)

    def test_study_selector(self):
        import study_menu as menu
        for member,(pos,_) in menu.SCRIPTS.items():
            raw=self.disc.asset(self.disc.entries[member])
            result=menu.translated(member,raw)
            self.assertEqual(len(raw),len(result))
            cursor=0
            for delta in menu.OFFSETS[:3]:
                p=pos+delta
                self.assertEqual(raw[cursor:p],result[cursor:p])
                cursor=raw.index(0,p)
                self.assertEqual(result[p:cursor].decode(),menu.labels()[raw[p:cursor].decode("cp932")])
            self.assertEqual(raw[cursor:],result[cursor:])
            if "11051:0004f1" in load("scene"):
                self.assertEqual(self.before[member][pos:pos+240],result[pos:pos+240])

    def test_work_selector(self):
        import work_menu as menu
        from event_titles import REF
        for member in menu.SCRIPTS:
            raw=self.disc.asset(self.disc.entries[member])
            start,end=struct.unpack_from("<II",raw,24)
            result=menu.translated(member,raw)
            self.assertEqual(len(raw),len(result))
            fields=list(menu.edits(member,raw))
            self.assertEqual(len(fields),9)
            refs=[start+int.from_bytes(m[1],"little") for m in REF.finditer(result[start:end])]
            cursor=0
            for i,(p,q,v) in enumerate(fields):
                self.assertEqual(raw[cursor:p],result[cursor:p])
                self.assertEqual(result[q],0)
                self.assertEqual(result[p:q],v)
                self.assertEqual(refs.count(p),int(i in (0,3,4,5)))
                if i>=3:
                    text=v.decode("cp932").rstrip()
                    self.assertEqual(tuple(map(int,re.findall(r"\d",text))),menu.GAINS[i-3])
                    self.assertTrue(text.endswith(" point" if i==7 else " points"))
                    self.assertIn("％",text)
                cursor=q
            self.assertEqual(raw[cursor:],result[cursor:])
            if "11052:001460" in load("scene"):
                self.assertEqual(self.before[member][start:end],result[start:end])
            with self.assertRaises(ValueError):
                menu.translated(member,result)

    def test_conversation_answers(self):
        import answers
        from pathlib import Path
        from review_batch import line_width
        raw=self.disc.asset(self.disc.entries[answers.MEMBER])
        result=answers.translated(raw)
        self.assertEqual(len(raw),len(result))
        cursor=0
        for p,q,token,n in ((271105,271230,"094C",9),(273539,273545,"094A",1),
                            (274186,274748,"094B",32)):
            self.assertEqual(result[cursor:p],raw[cursor:p])
            words=answers.values(result,token)
            self.assertEqual(len(words),n)
            if token=="094A":
                self.assertEqual(words,["you   "])
            else:
                labels=json.loads(Path("work/glossary/terms.json").read_bytes())[answers.TABLES[token][1]]
                self.assertEqual(words,[labels[jp] for jp in answers.values(raw,token)])
            cursor=q
        self.assertEqual(raw[cursor:],result[cursor:])
        with self.assertRaises(ValueError):
            answers.translated(result)
        widths=atlas(self.disc.asset(self.disc.entries[10115]))[1]
        cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        self.assertEqual(line_width("11063:001bcb","%094D picked %094B",widths,cast),544)
        self.assertEqual(line_width("11064:001d17","%094C",widths,cast),166)
        self.assertEqual(line_width("11064:001cfc","%094D described %094E",widths,cast),494)

    def test_item_menu(self):
        import item_menu as menu
        raw=self.disc.asset(self.disc.entries[menu.MEMBER])
        result=menu.translated(raw)
        cursor=0
        for p,q,value in menu.edits(raw):
            self.assertEqual(result[cursor:p],raw[cursor:p])
            self.assertEqual(result[p:q],value)
            cursor=q
        self.assertEqual(result[cursor:],raw[cursor:])
        self.assertEqual(result[289056:289068],b"Wanna trade?")
        self.assertEqual(len(list(menu.edits(raw))),7)
        with self.assertRaises(ValueError):
            menu.translated(result)

    def test_training_orders(self):
        import training_orders as menu
        raw=self.disc.asset(self.disc.entries[menu.MEMBER])
        result=menu.translated(raw)
        cursor=0
        for p,q,value in menu.edits(raw):
            self.assertEqual(result[cursor:p],raw[cursor:p])
            self.assertEqual(result[p:q],value)
            cursor=q
        self.assertEqual(result[cursor:],raw[cursor:])
        self.assertEqual(len(set(menu.options(result))),27)
        for p in menu.SKILLS+menu.STATS:
            self.assertEqual(menu.field(raw,p),menu.field(result,p))
        self.assertEqual(menu.options(result)[0].rstrip(),"車両 skill")
        self.assertEqual(menu.options(result)[-1].rstrip(),"History")
        with self.assertRaises(ValueError):
            menu.translated(result)

    def test_loan_selector(self):
        import loan_menu as menu
        from review_batch import line_width
        from pathlib import Path
        cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        widths=atlas(self.disc.asset(self.disc.entries[10115]))[1]
        seen=set()
        for member in menu.SCRIPTS:
            raw=self.disc.asset(self.disc.entries[member])
            result=menu.translated(member,raw)
            cursor=0
            for p,q,value in menu.edits(member,raw):
                jp=raw[p:q].decode("cp932")
                seen.add(jp)
                self.assertEqual(result[cursor:p],raw[cursor:p])
                self.assertEqual(result[p:q].decode().rstrip(),menu.labels()[jp])
                self.assertEqual(result[q],0)
                cursor=q
            self.assertEqual(result[cursor:],raw[cursor:])
            with self.assertRaises(ValueError):
                menu.translated(member,result)
            if "11069:002edb" in load("scene"):
                a,b=menu.SCRIPTS[member][:2]
                self.assertEqual(self.before[member][a:b],result[a:b])
            amounts=([(117187,117669,"198A"),(117187,118390,"092A")] if member==11143 else
                     [(175612,175967,"198A"),(175612,176443,"092A"),(176860,177013,"199A"),
                      (176860,177439,"093A"),(175274,175541,"093A")])
            for base,p,key in amounts:
                self.assertEqual(raw[p:p+6],b"%"+key.encode()+b"\0")
                self.assertEqual(raw[p+16:p+20],b"w\x80\0\0")
                ref=base+int.from_bytes(raw[p+20:p+22],"little")
                self.assertEqual(raw[ref:ref+8],b"kingaku\0")
        self.assertEqual(seen,menu.labels().keys())
        self.assertEqual(line_width("11070:002bac","%093A yen",widths,cast),240+measure(" yen",widths))
        self.assertEqual([m.start() for m in re.finditer(b"%093B",raw)],[175359,177274])
        for key in ("11070:002bac","11071:001419"):
            self.assertEqual(line_width(key,"<You repaid %093B %093A yen.>",widths,cast),524)

    def test_actor_selector(self):
        import actor_menu as menu
        import wager_menu
        seen=set()
        for member in menu.SCRIPTS:
            raw=wager_menu.translated(member,self.disc.asset(self.disc.entries[member]))
            result=menu.translated(member,raw)
            cursor=0
            fields=list(menu.edits(member,raw))
            self.assertEqual(len(fields),{11143:1,11145:11}[member])
            for p,q,value in fields:
                source=raw[p:q].decode("cp932")
                seen.add(source)
                self.assertEqual(result[cursor:p],raw[cursor:p])
                self.assertEqual(result[p:q].decode().rstrip(),menu.labels()[source])
                self.assertEqual(result[q],0)
                cursor=q
            self.assertEqual(result[cursor:],raw[cursor:])
            if member==11145:
                self.assertEqual(result[740203:740207],raw[740203:740207])
                self.assertEqual(result[229910:229940],raw[229910:229940])
            with self.assertRaises(ValueError):
                menu.translated(member,result)
        self.assertEqual(seen,menu.labels().keys())

    def test_wager_selector(self):
        import wager_menu as menu
        for member in menu.SCRIPTS:
            raw=self.disc.asset(self.disc.entries[member])
            result=menu.translated(member,raw)
            self.assertEqual(len(raw),len(result))
            if member==11145:
                fields=result[menu.FIRST:menu.END-1].split(menu.SEP)
                self.assertEqual(fields,[b"Make a Wager",b"What is at stake?",b"An item",b"A person"])
                self.assertEqual(result[menu.END-1:229610],raw[menu.END-1:229610])
            else:
                self.assertEqual(raw[118762:121028],result[118762:121028])
            cursor=0
            for p,q,value in menu.edits(member,raw):
                self.assertEqual(result[cursor:p],raw[cursor:p])
                if p!=menu.FIRST:
                    self.assertEqual(result[p:q].decode().strip(),menu.labels()[raw[p:q].decode("cp932")])
                    self.assertEqual(result[q],0)
                cursor=q
            self.assertEqual(raw[cursor:],result[cursor:])
            with self.assertRaises(ValueError):
                menu.translated(member,result)

    def test_wager_widths(self):
        from pathlib import Path
        from gifts import records
        from review_batch import line_width
        rows=records(self.disc.asset(self.disc.entries[11168]))
        self.assertEqual(max(len(r[2]) for r in rows)*24,360)
        cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        widths=atlas(self.disc.asset(self.disc.entries[10115]))[1]
        for key,value,expected in (("11058:00102a","%185A grabs at %185K",552),
                                   ("11058:0020c3","%185A grabs at %185L",552),
                                   ("11057:005e7f","%090A received %090B's",500),
                                   ("11058:0073c3",'"%090C".',386)):
            self.assertEqual(line_width(key,value,widths,cast),expected)

    def test_training_selector(self):
        import training_menu as menu
        self.assertEqual(list(menu.stats().values()),
                         ["Stamina","Willpower","Agility","Dexterity","Charm"])
        for member,(pos,_) in menu.SCRIPTS.items():
            raw=self.disc.asset(self.disc.entries[member])
            result=menu.translated(member,raw)
            self.assertEqual(len(raw),len(result))
            cursor=0
            for delta in menu.LABELS:
                p=pos+delta
                self.assertEqual(raw[cursor:p],result[cursor:p])
                cursor=raw.index(0,p)
                original=raw[p:cursor].decode("cp932")
                self.assertEqual(result[p:cursor].decode(),menu.glossary()["training_menu"][original])
            self.assertEqual(raw[cursor:],result[cursor:])
            if "11053:0004dd" in load("scene"):
                self.assertEqual(self.before[member][pos:pos+215],result[pos:pos+215])
            with self.assertRaises(ValueError):
                menu.translated(member,result)

    def test_warning_names(self):
        from review_batch import line_width
        from pathlib import Path
        cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        widths=atlas(self.disc.asset(self.disc.entries[10115]))[1]
        script=self.disc.asset(self.disc.entries[11145])
        for k,a,b in (("163",227190,227246),("164",227761,227817)):
            for pos,suffix,actor in ((a,"A",b"act"),(b,"B",b"pas")):
                self.assertEqual(script[pos:pos+6],("%"+k+suffix).encode()+b"\0")
                self.assertIn(actor+b"\0",script[pos+23:pos+35])
        for key,s,px in (("11054:000c7b","%163A warned %163B about life off duty.",518),
                         ("11055:000c7d","%164A warned %164B about their love life.",528)):
            self.assertEqual(line_width(key,s,widths,cast),px)
            self.assertEqual(load("scene").get(key,"<"+s+">"),"<"+s+">")

    def test_internal_tab(self):
        from build import scenes
        from review_batch import line_width
        key = "11043:002e40"
        original = self.disc.entries[11043]
        source = next(r for r in scan(original,self.disc.asset(original)) if r["id"]==key)
        self.assertEqual(source["jp"].count("\t"),1)
        sample = "I beg to differ.\tHee, hee hee."
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        self.assertEqual(line_width(key,sample,widths,[{"en":"A","jp":"A"}]),288)
        data = dict(scenes(self.disc.entries,{key:sample}))[11043]
        self.assertIn(sample.encode(),data)
        with self.assertRaisesRegex(ValueError,"11043:002e40"):
            dict(scenes(self.disc.entries,{key:sample.replace("\t"," ")}))

    def test_incomplete_names(self):
        from extract import TOKEN
        for key,code in (("11075:000e80","%204"),("11076:000dba","%205")):
            entry=self.disc.entries[int(key[:5])]
            row=next(r for r in scan(entry,self.disc.asset(entry)) if r["id"]==key)
            self.assertEqual(row["controls"],[code])
            self.assertEqual(TOKEN.findall(code+"."),[code])
            self.assertEqual(TOKEN.findall(code+"A"),[code+"A"])
            self.assertEqual(TOKEN.findall(load("scene").get(key,code)),[code])

    def test_animal_speakers(self):
        from review_batch import ANIMALS
        for key, (token, actor) in ANIMALS.items():
            entry = self.disc.entries[int(key.split(":")[0])]
            row = next(r for r in scan(entry,entry.path.read_bytes()) if r["id"]==key)
            self.assertEqual(row["voice"], {25:"13,",17:"14,"}[actor])
            self.assertIn(token,row["controls"])

    def test_cs061_roles(self):
        from review_batch import ANIMALS, line_width
        script = self.disc.asset(self.disc.entries[11145])
        ref = lambda off: struct.unpack_from("<H",script,off)[0]
        for i,(letter,role) in enumerate(zip("BCA",(b"pas",b"pas2",b"act"))):
            for group in range(3):
                offset = 847396+49*(3*group+i)
                self.assertEqual(script[offset:offset+6],f"%{382+group}{letter}\0".encode())
                self.assertEqual(script[847152+ref(offset+26):].split(b"\0",1)[0],role)
        for offset,cue in [(852573,b"003_004"),(853141,b"003_006"),(854250,b"004_005")]:
            self.assertEqual(script[offset:offset+7],cue)
            self.assertEqual(ref(offset+17),0xa7)
        self.assertEqual(sum(k.startswith("11029:") for k in ANIMALS),14)
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        with open("work/glossary/cast.json","rb") as f:
            cast=json.load(f)["characters"]
        for suffix in ("00b01a","00b067","00e7d4","00e815"):
            key="11029:"+suffix
            self.assertNotIn(key,ANIMALS)
            prefix="%383" if suffix.startswith("00b") else "%384"
            self.assertEqual(line_width(key,prefix+"B"+prefix+"A",widths,cast),384)

    def test_cs061_comments(self):
        from build import repeated_speaker_comments
        from pack import encode
        entry = self.disc.entries[11029]
        raw = self.disc.asset(entry)
        rows = {r["offset"]:r for r in scan(entry,raw)}
        edits = repeated_speaker_comments(raw,rows,11029)
        self.assertEqual(len(edits),118)
        self.assertEqual(sum(n for n,_ in edits.values()),1216)
        self.assertTrue(all(rows[p-2]["section"]==3 and rows[p-2]["cue"] in ("003:","005:")
                            for p in edits))
        trimmed = apply_edits(raw,edits,True)
        expected = [r for off,r in rows.items() if off+2 not in edits]
        # scan skips empty comments. Check the marker and line ending in bytes.
        headers = lambda b:re.findall(rb"(?m)^/\*[^\r\n]*(\r?\n\d+,\r?$)",b)
        for data in (trimmed,self.assets[11029]):
            self.assertEqual(len(parts(data)),4)
            self.assertEqual(headers(raw),headers(data))
            tags = lambda r:(r["kind"],r["section"],r["cue"],r["voice"],r["controls"])
            removed = data.count(b"/*\r\n")-raw.count(b"/*\r\n")
            self.assertIn(removed,(0,118))
            before = expected if removed else rows.values()
            self.assertEqual([tags(r) for r in before],[tags(r) for r in scan(entry,data)])
        self.assertLessEqual(len(self.assets[11029]),65536)
        self.assertEqual(len(encode(entry,self.assets[11029])),26624)

    def test_request_menu(self):
        import request_menu as menu
        from meeting_dates import translated
        from review_batch import line_width
        from pathlib import Path
        entry=self.disc.entries[menu.MEMBER]
        base=translated(menu.MEMBER,self.disc.asset(entry))
        out=menu.translated(base)
        self.assertEqual(len(base),len(out))
        self.assertEqual(base[:menu.START],out[:menu.START])
        self.assertEqual(base[menu.END:],out[menu.END:])
        before=menu.unpack(base[menu.START:menu.END])
        after=menu.unpack(out[menu.START:menu.END])
        self.assertEqual(before[2:],menu.categories(self.disc.asset(self.disc.entries[11037])))
        self.assertEqual(after,[menu.labels()[s] for s in before])
        if "11037:001ce6" in load("scene"):
            if "11045:000091" in load("scene"):
                from event_titles import translated as patch_titles
                out=patch_titles(menu.MEMBER,out)
            if "11051:0004f1" in load("scene"):
                from study_menu import translated as patch_study
                out=patch_study(menu.MEMBER,out)
            if "11052:001460" in load("scene"):
                from work_menu import translated as patch_work
                out=patch_work(menu.MEMBER,out)
            if "11053:0004dd" in load("scene"):
                from training_menu import translated as patch_training
                out=patch_training(menu.MEMBER,out)
            if "11058:000d34" in load("scene"):
                from wager_menu import translated as patch_wager
                out=patch_wager(menu.MEMBER,out)
            if "11059:000cfc" in load("scene"):
                from actor_menu import translated as patch_actor
                out=patch_actor(menu.MEMBER,out)
            if "11061:00149d" in load("scene"):
                import answers
                out=answers.translated(out)
            if "11069:002edb" in load("scene"):
                import loan_menu
                out=loan_menu.translated(menu.MEMBER,out)
            if "11073:000c9a" in load("scene"):
                import training_orders
                out=training_orders.translated(out)
            if "11077:00110a" in load("scene"):
                import item_menu
                out=item_menu.translated(out)
            self.assertEqual(self.before[menu.MEMBER],out)
            self.assertEqual(menu.categories(self.assets[11037]),after[2:])
        cast=json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
        widths=atlas(self.disc.asset(self.disc.entries[10115]))[1]
        self.assertEqual(line_width("11037:000cb9","%375A",widths,cast),168)
        self.assertLessEqual(max(measure(x,widths) for x in after[2:]),168)
        for off in (279591,279668,279910,279945,280125):
            with self.assertRaises(ValueError):
                menu.translated(base[:off]+b"!"+base[off+1:])

    def test_gifts(self):
        from gifts import eligible,records,limits
        from review_batch import line_width
        script = self.disc.asset(self.disc.entries[11145])
        items = records(self.disc.asset(self.disc.entries[11168]))
        self.assertEqual(len(eligible(items,script)),216)
        self.assertEqual(limits(),(120,264))
        with self.assertRaises(ValueError):
            eligible(items,script[:195355]+b"!"+script[195356:])
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        with open("work/glossary/cast.json","rb") as f:
            cast=json.load(f)["characters"]
        self.assertEqual(line_width("11032:00036a","%391C: %391A digs %391B.",widths,cast),552)
        self.assertEqual(line_width("11031:0003e0","%390C: %390A digs %390B.",widths,cast),552)

    def test_names(self):
        keys = rb'c\d+\s+(-?\d+)[,\s]+"([^"]*)"'
        src = self.disc.asset(self.disc.entries[12275])
        self.assertEqual(re.findall(keys,src),re.findall(keys,self.assets[12275]))
        self.assertEqual(len(re.findall(keys,src)),131)

    def test_training_and_rivals(self):
        script = self.disc.asset(self.disc.entries[11145])
        for offset,tag,variable in [(544968,b"%326B",b"level"),(545005,b"%326C",b"skillevel"),
                                    (907608,b"%327B",b"data")]:
            self.assertEqual(script[offset:offset+5],tag)
            hi,lo = struct.unpack_from("<HH",script,offset+18)
            base = 906983 if tag==b"%327B" else 477352
            self.assertIn(hi,(0,0x1000))
            pos = base+((hi>>12)<<16)+lo
            self.assertEqual(script[pos:pos+len(variable)+1],variable+b"\0")
        self.assertEqual([script[906983+n:906987+n] for n in (0x159,0x1b0,0x204)],
                         [b"400\0",b"300\0",b"200\0"])
        for offset,tag,actor,cue in [(843988,b"%348A",b"pas",845002),
                                     (844040,b"%348B",b"pas2",845081),
                                     (844089,b"%348C",b"act",None),
                                     (844138,b"%349A",b"act",845495)]:
            self.assertEqual(script[offset:offset+5],tag)
            ref = script[offset+26:offset+28]
            pos = 843434+int.from_bytes(ref,"little")
            self.assertEqual(script[pos:pos+len(actor)+1],actor+b"\0")
            if cue:
                self.assertEqual(script[cue+17:cue+19],ref)
        self.assertEqual(script[845615:845617],ref)
        self.assertEqual(script[845718:845720],ref)

    def test_program_menu(self):
        import unicodedata
        e = self.disc.entries[11014]
        def menu(buf):
            return [r["jp"] for r in scan(e,buf) if r["kind"]=="dialogue"][6:]
        source = menu(self.disc.asset(e))
        localized = menu(self.assets[11014])
        self.assertEqual(len(localized),33)
        for n in range(0,33,3):
            self.assertEqual(re.findall("★+",source[n+1]),re.findall("★+",localized[n+1]))
            values = re.findall(r"[0-9]+|-",unicodedata.normalize("NFKC",source[n+2]))
            self.assertEqual(len(values),4)
            self.assertEqual(values,re.findall(r"[0-9]+|-",localized[n+2]))

    def test_inventory_fields(self):
        import csv
        from unittest.mock import patch
        from inventory import ITEM, FIELD, width, check_state
        unloaded = bytearray(0x436fac)
        struct.pack_into("<I",unloaded,0x436fa8,0x20000000)
        with patch("debug.ram",return_value=unloaded):
            with self.assertRaisesRegex(ValueError,"inventory has loaded"):
                check_state(None,self.assets[ITEM])
        widths = atlas(self.disc.asset(self.disc.entries[10115]))[1]
        def records(buf):
            for m in FIELD.finditer(buf.decode("cp932")):
                yield next(csv.reader([m[0].strip()[4:-1].strip()],skipinitialspace=True))
        old = list(records(self.disc.asset(self.disc.entries[ITEM])))
        new = list(records(self.assets[ITEM]))
        self.assertEqual((len(old),len(new)),(489,489))
        import ui_files
        traits = json.loads(ui_files.TEXT.read_bytes())["prerequisites"]
        for i,(a,b) in enumerate(zip(old,new)):
            self.assertEqual(len(b),35)
            self.assertEqual(a[:7]+[traits.get(x,x) for x in a[9:]],b[:7]+b[9:],i)
            self.assertEqual(a[7].count("★"),b[7].count("★"))
            for j in (7,8):
                self.assertEqual(bool(a[j]),bool(b[j]))
                self.assertTrue(b[j].replace("★","").isascii())
                self.assertLessEqual(len(b[j].encode("cp932")),78)
                lines = b[j].split(r"\n")
                self.assertLessEqual(len(lines),2)
                self.assertTrue(all(width(s,widths)<=500 for s in lines))
        self.assertIn("Driving★★",new[356][7])
        self.assertIn("Development★★★",new[355][7])

    def test_help_and_layouts(self):
        import inventory as inv
        catalog = self.disc.entries
        for i,expected in [(inv.STATUS,71),(inv.HANGAR,33)]:
            def keys(blob):
                return inv.FIELD.findall(blob.decode("cp932"))
            self.assertEqual(keys(self.disc.asset(catalog[i])),keys(self.assets[i]))
            self.assertEqual(len(keys(self.assets[i])),expected)
            for m in inv.FIELD.finditer(self.assets[i].decode("cp932")):
                self.assertTrue(m[0].isascii())
                title,body = inv.QUOTED.findall(m[0])
                self.assertTrue(title)
                self.assertLessEqual(len(body.split(r"\n")),9)
        for e in catalog:
            if e.id in inv.MENU or e.name.endswith("_SIGN.DBX"):
                original = self.disc.asset(e)
                if e.id == 10174:
                    # The battle interface also shifts five fields to fit English.
                    from stage_ui import layout
                    original = layout(original)
                before = original.decode("cp932")
                after = self.assets[e.id].decode("cp932")
                self.assertEqual(inv.TEXT.sub("",before),inv.TEXT.sub("",after))
                self.assertFalse(any(inv.JAPANESE.search(s) for _,s in inv.TEXT.findall(after)))
        for bad in ('"',"%s",r"\n","text;","bad#"):
            with self.assertRaises(ValueError):
                inv.safe(bad)

    def test_event_options(self):
        import event_choices as ec
        found = 0
        for i in ec.SCRIPTS:
            clean = lambda b: re.sub(r"#[^\n]*","",b.decode("cp932"))
            old = clean(self.disc.asset(self.disc.entries[i]))
            new = clean(self.assets[i])
            # Nested character, stat and flag selectors are still data keys.
            lookups = r'\[\s*"([^"]+)"'
            self.assertEqual(re.findall(lookups,old),re.findall(lookups,new),i)
            self.assertEqual(re.findall(r"★+|☆+|%\d{3}[A-Z]",old),
                             re.findall(r"★+|☆+|%\d{3}[A-Z]",new))
            self.assertEqual([m[1] for m in ec.CALL.finditer(old)],
                             [m[1] for m in ec.CALL.finditer(new)])
            for m in ec.CALL.finditer(new):
                for q in ec.QUOTED.finditer(m[2]):
                    if ec.REAL.search(q[1]):
                        found+=1
                        self.assertEqual(m[1],"select4")
                        self.assertTrue(m[2][:q.start()].rstrip().endswith("["))
            if i==11938:
                self.assertEqual(new.count('"Platoon 3211"'),2)
            if i in (11253,11770):
                opts={s for m in ec.CALL.finditer(new) if m[1]=="select3"
                      for s in ec.QUOTED.findall(m[2])}
                self.assertTrue(set(re.findall(r'(?:case|\$select_str\s*==)\s*"([^"]*)"',new))<=opts)
        self.assertEqual(found,16)
        self.assertIn(b'mess00 = "Kenji Gen"',self.assets[11395])

    def test_scenario_options(self):
        import scenario_choices as sc
        for addr in sc.WIDTHS:
            self.assertEqual(self.elf[addr-BASE],17)
        for addr in (0x205584,0x2055d4,0x253d18):
            self.assertEqual(self.elf[addr-BASE],self.disc.read(ELF)[addr-BASE])
        old_overlay=self.disc.read(sc.OVERLAY)
        new_overlay=self.writes[self.disc.loc(sc.OVERLAY)[0]]
        self.assertEqual(len(old_overlay),len(new_overlay))
        # The overlay also holds the calendar text (tools/date_line.py), which
        # test_font_ui.py checks. Apart from that, only the widths may change.
        import date_line
        # test_ui_port.py checks the menu strings written after it.
        import ui_strings
        want=bytearray(date_line.patch(sc.free_menu(old_overlay)))
        self.assertEqual({n:(a,b) for n,(a,b) in enumerate(zip(date_line.patch(old_overlay),want)) if a!=b},
                         {off:(10,17) for off in sc.OFFSETS})
        ui_strings.patch("free",want,[self.elf])
        # The name hook (tools/name_display.py) is the last change to it.
        import name_display
        name_display.patch_overlay(want)
        self.assertEqual(bytes(want),new_overlay)
        self.assertEqual(self.assets[sc.MENU].count(b"size\t402,"),2)
        self.assertEqual(self.assets[sc.MENU].count(b"pos\t418,0"),2)
        self.assertIn(b"textsize 35",self.assets[sc.MENU])
        translated=0
        for i in sc.SCRIPTS:
            before=self.disc.asset(self.disc.entries[i])
            after=self.assets[i]
            self.assertEqual(len(parts(before)),len(parts(after)),i)
            for (lo,hi),(a,b) in zip(parts(before),parts(after)):
                old,new=(re.sub(r"#[^\n]*","",v.decode("cp932"))
                         for v in (before[lo:hi],after[a:b]))
                # Check each section independently to catch shifted directories.
                def code(s):
                    s=re.sub(r'(mess0[01]\s*=\s*)cast[23]\s*\+\s*',r'\1',s)
                    return sc.CALL.sub(lambda m:m[1]+sc.QUOTED.sub('""',m[2]),
                                       re.sub(r'(mess0[01]\s*=\s*)"[^"]+"',r'\1""',s))
                self.assertEqual(code(old),code(new),i)
                for m in sc.CALL.finditer(old):
                    translated+=sum(bool(sc.REAL.search(q)) for q in sc.QUOTED.findall(m[2]))
                for m in sc.CALL.finditer(new):
                    self.assertFalse(sc.REAL.search(m[2]),i)
        self.assertEqual(translated,156)
        for i in (10287,10610):
            self.assertEqual(self.assets[i].count(b'mess00 = "The Countess"'),2)

    def test_sequence(self):
        for item, captions in load("prologue").items():
            i = int(item)
            e = self.disc.entries[i]
            original = self.disc.asset(e)
            updated = self.assets[i]
            self.assertEqual([r["jp"] for r in scan(e,updated)],captions)
            self.assertEqual(max(len(s) for s in captions)>0,True)
            for caption in captions:
                self.assertLessEqual(max(map(len,caption[:-1].split("/n"))),46)
            def objects(data):
                start = struct.unpack_from("<Q",data,48)[0]
                n = struct.unpack_from("<I",data,start)[0]
                for k in range(n):
                    off,size = struct.unpack_from("<II",data,start+12+20*k)
                    yield data[off:off+size]
            self.assertEqual(list(objects(original)),list(objects(updated)))

    def test_glyphs(self):
        for i in (10114,10115):
            image,widths = atlas(self.disc.asset(self.disc.entries[i]))
            self.assertTrue(all(w%2==0 and 0<w<=12 for w in widths))
            self.assertLess(measure("ill",widths),measure("WWW",widths))
            self.assertEqual(self.assets[i],image)
        for profile in load("title")["profiles"]:
            for line in profile.split("\\n"):
                self.assertLessEqual(measure(line,widths),552)

    def test_font_and_labels(self):
        """The finished build keeps the kerning, label and calendar edits."""
        import date_line, kerning, scenario_choices, ui_labels
        sheet,widths = atlas(self.disc.asset(self.disc.entries[10115]))
        for at,data in kerning.install(bytearray(self.disc.read(ELF)),sheet,widths).items():
            self.assertEqual(self.elf[at-BASE:at-BASE+len(data)],data)
        read = lambda i: self.disc.asset(self.disc.entries[i])
        for i,data in ui_labels.members(read,sheet,widths).items():
            self.assertEqual(self.assets[i],data)

    def test_text(self):
        translated = load("scene")
        for key in ("ui","title","scene","prologue"):
            validate(load(key))
        for i,buf in self.assets.items():
            e = self.disc.entries[i]
            if not e.name.endswith("TXT.BIN"):
                continue
            rows = lambda a: [x for x in scan(e,a) if x["kind"]=="dialogue"]
            before,after = rows(self.disc.asset(e)),rows(buf)
            self.assertEqual(len(before),len(after))
            for a,b in zip(before,after):
                self.assertEqual(a["controls"],b["controls"])
                self.assertEqual((a["cue"],a["voice"]),(b["cue"],b["voice"]))
                self.assertEqual(b["jp"],translated.get(a["id"],a["jp"]))


if __name__=="__main__":
    unittest.main()
