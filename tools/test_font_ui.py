"""Text box spacing, label sheets and calendar text. Needs the local source files."""
import json
from pathlib import Path
import re
import struct
import unittest
from unicorn import Uc, UC_ARCH_MIPS, UC_MODE_MIPS64, UC_MODE_LITTLE_ENDIAN
from unicorn.mips_const import (UC_MIPS_REG_S0 as S0, UC_MIPS_REG_S1 as S1, UC_MIPS_REG_S4 as S4,
                                UC_MIPS_REG_S5 as S5, UC_MIPS_REG_V1 as V1, UC_MIPS_REG_PC as PC)
import date_line
import kerning
import ui_labels
from disc import ELF, SOURCE
from extract import entries
from vwf import BASE, atlas, measure, patch

OBJECT, SPRITES = 0x801000, 0x802000


class FontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = entries()
        cls.stock = (SOURCE/ELF).read_bytes()
        image = bytearray(cls.stock)
        patch(image, cls.catalog)
        cls.read = staticmethod(lambda i: cls.catalog[i].path.read_bytes())
        cls.sheet, cls.widths = atlas(cls.read(10115))
        cls.parts = kerning.install(image, cls.sheet, cls.widths)
        cls.table = kerning.pairs(kerning.glyphs(cls.sheet, cls.widths))
        cls.image = image
        cls.vm = Uc(UC_ARCH_MIPS, UC_MODE_MIPS64 | UC_MODE_LITTLE_ENDIAN)
        cls.vm.mem_map(0x100000, 0x300000)
        cls.vm.mem_write(0x100000, bytes(image[0x100000-BASE:0x400000-BASE]))
        cls.vm.mem_map(0x800000, 0x10000)

    def advance(self, size, a, b, width):
        vm = self.vm
        vm.mem_write(OBJECT, bytes(256))
        vm.mem_write(OBJECT+0x14, struct.pack("<II", 3, SPRITES))
        vm.mem_write(OBJECT+0x24, struct.pack("<I", 8))        # tracking must be ignored
        vm.mem_write(OBJECT+0x40, struct.pack("<I", size))
        vm.mem_write(SPRITES+3*16-8, struct.pack("<h", width))
        for reg, value in ((S0, b), (S1, a), (S4, 100), (S5, OBJECT)):
            vm.reg_write(reg, value)
        vm.emu_start(0x217820, kerning.NEXT, count=100)
        self.assertEqual(vm.reg_read(PC), kerning.NEXT)
        return vm.reg_read(S4)-100

    def test_pairs(self):
        for a in range(32, 127):
            for b in list(range(0, 256, 5))+list(range(60, 128)):
                inside = 65 <= a < 123 and 65 <= b < 123
                k = struct.unpack_from("b", self.table, (a-65)*64+b-65)[0] if inside else 0
                self.assertEqual(self.advance(24, a, b, 10), 10+k, (a, b))
                self.assertEqual(self.advance(18, a, b, 8), 8, (a, b))
        self.assertTrue(any(self.table))
        self.assertTrue(all(-3 <= k <= 2 for k in struct.unpack(f"{len(self.table)}b", self.table)))

    def test_space(self):
        for size in (18, 24):
            self.vm.reg_write(V1, size)
            self.vm.reg_write(S4, 100)
            self.vm.emu_start(0x2176e8, kerning.NEXT, count=20)
            self.assertEqual(self.vm.reg_read(S4)-100, measure(" ", self.widths) if size == 24 else 4)

    def test_table_space(self):
        """Every name, its terminator and its cell size stay as shipped."""
        touched = {p for at, data in self.parts.items() for p in range(at, at+len(data))}
        for j in range(kerning.ROWS):
            p = kerning.NAMES+68*j
            end = self.stock.index(0, p-BASE)+BASE
            self.assertFalse(touched & (set(range(p, end+1)) | set(range(p+64, p+68))))
        self.assertTrue(all(kerning.NAMES <= p < kerning.NAMES+68*kerning.ROWS for p in touched))

    def test_line_widths(self):
        """No line that fitted a text box may stop fitting because of kerning."""
        late = []
        for path in Path("work/translation/en").rglob("*.en.json"):
            # Scene dialogue has one 552-pixel box. 452-550 are White Chapter's menu boxes.
            limits = (552,) if path.name.startswith("scene") else (452, 526, 550, 552)
            for text in re.findall(r'"((?:[^"\\]|\\.)*)"', path.read_text(encoding="utf-8")):
                for line in re.split(r"\\+n|%n|<br>", text):
                    if not line.isascii():
                        continue
                    w = measure(line, self.widths)
                    k = kerning.shift(self.table, line)
                    late += [(path.name, line, w, w+k) for limit in limits if w <= limit < w+k]
        self.assertEqual(late, [])

    def test_labels(self):
        result = ui_labels.members(self.read, self.sheet, self.widths)
        for i, data in result.items():
            old, new = ui_labels.Sheet(self.read(i)), ui_labels.Sheet(data)
            self.assertEqual(old.data[:old.start]+old.data[old.end:], new.data[:new.start]+new.data[new.end:])
            self.assertNotEqual(old.pixels, new.pixels)
            if i == 1838:                                   # empty cells stay as they were
                for j in (27, 29):
                    for y in range(j//2*19, j//2*19+19):
                        x = y*old.w+j%2*91
                        self.assertEqual(old.pixels[x:x+91], new.pixels[x:x+91])
        labels = json.loads(ui_labels.LABELS.read_bytes())
        self.assertEqual((len(labels["buttons"]), len(labels["story"])), (36, 11))

    def test_dates(self):
        old = next(SOURCE.glob("OVL_FREE.BIN")).read_bytes()
        new = date_line.patch(old)
        self.assertEqual(len(old), len(new))
        text = lambda p: new[p:new.index(0, p)].decode("ascii")
        # Follow each patched load to the words it now reads.
        def load(pc):
            low = struct.unpack_from("<h", new, pc-date_line.BASE)[0]
            return text(0x540000+low-date_line.BASE)
        self.assertEqual([load(p) for p in (0x4c1dd8, 0x4c1e10, 0x4c1e48, 0x4c1e7c, 0x4c1ec4)],
                         ["/", "/", ", ", ".", " (Clear)"])
        self.assertEqual([load(p) for p in (0x52d270, 0x52d2d0, 0x52d330, 0x52d380, 0x52d410, 0x52d430)],
                         ["/", "/", ", ", ".", " (", ")"])
        days = [text(struct.unpack_from("<I", new, 0x536c70+4*i-date_line.BASE)[0]-date_line.BASE) for i in range(7)]
        self.assertEqual(days, list(date_line.NAMES))
        allowed = {p for at, (n, _, _) in date_line.SLOTS.items() for p in range(at, at+n)}
        changed = {p for p in range(len(old)) if old[p] != new[p]}
        code = {p & ~3 for p in changed-allowed}
        self.assertEqual(len(code), 9)                      # 3 loads and 6 number calls


if __name__ == "__main__":
    unittest.main()
