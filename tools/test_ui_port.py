"""Checks for the menus, pictures and tables ported from White Chapter.

Reads the built ISO, so build it first (tools/build.py --write).
"""
import json
from pathlib import Path
import struct
import unittest

from unicorn import Uc, UC_ARCH_MIPS, UC_HOOK_CODE, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS32
from unicorn.mips_const import UC_MIPS_REG_0, UC_MIPS_REG_PC

import battle_names
import name_display
import opening_logo
import result_labels as results
import scenario_choices
import shared_files
import stage_ui
import ui_files
import ui_images
import ui_sheets
import ui_scripts
import ui_strings
from build import TARGET
from disc import Disc, ELF
from vwf import BASE, atlas, measure

BATTLE = "OVL_BTL.BIN"


def reg(n):
    return UC_MIPS_REG_0 + name_display.R[n]


class PortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old, cls.new = Disc(), Disc(TARGET)
        names = {"ee": ELF, "free": scenario_choices.OVERLAY, "battle": BATTLE}
        cls.before = {k: cls.old.read(n) for k, n in names.items()}
        cls.after = {k: cls.new.read(n) for k, n in names.items()}
        cls.read = staticmethod(lambda i: cls.old.asset(cls.old.entries[i]))
        cls.got = staticmethod(lambda i: cls.new.asset(cls.new.entries[i]))

    @classmethod
    def tearDownClass(cls):
        cls.old.close()
        cls.new.close()

    def machine(self):
        vm = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
        vm.mem_map(0, 0x2000000)
        vm.mem_write(BASE, bytes(self.after["ee"]))
        return vm

    def test_members(self):
        assets = {}
        for module in (ui_images, battle_names, ui_files, shared_files):
            assets.update(module.members(self.read))
        ui_sheets.apply(assets, self.read, self.got(10115), atlas(self.read(10115))[1])
        assets[10115] = self.got(10115)
        stage_ui.apply(assets, atlas(self.read(10115))[1])
        assets[opening_logo.MEMBER] = opening_logo.translated(
            self.read(opening_logo.MEMBER), self.got(10115), atlas(self.read(10115))[1])
        for i, data in assets.items():
            self.assertEqual(self.got(i), data, i)
        # The drawn pictures keep everything but pixels.
        for kind, places in ui_sheets.PLACES.items():
            for i, at in places:
                p = ui_sheets.Picture(bytearray(self.read(i)), at)
                self.assertEqual(self.got(i)[at:p.start], self.read(i)[at:p.start], (kind, i))

    def test_radio_names(self):
        """Exercise the linked tag tables in the actual disc executable."""
        vm = self.machine()
        entry = (name_display.words(self.after["ee"], name_display.TAG_HOOK) & 0x03ffffff) << 2
        cases = {"キメラ": "Chimera", "ゴブリンリーダー": "Goblin Leader",
                 "源": "Gen", "牧原": "Makihara", "unlisted": "unlisted"}
        for key, expected in cases.items():
            vm.mem_write(0x1200000, key.encode("cp932") + bytes(1))
            vm.reg_write(reg("a1"), 0x1200000)
            vm.reg_write(reg("ra"), 0x1fff000)
            vm.emu_start(entry, 0x1fff000, count=200000)
            actual = bytes(vm.mem_read(vm.reg_read(reg("s1")), 32)).split(bytes(1))[0]
            self.assertEqual(actual, expected.encode(), key)

    def test_room_names(self):
        """The corner label slides in by its length, so its cells must hold the English."""
        widths = atlas(self.got(10115))[1]
        for name in json.loads(Path("work/glossary/map_signs.json").read_bytes()).values():
            self.assertLessEqual(measure(name, widths), 24 * name_display.cells(len(name)), name)

    def test_shared_files(self):
        """Commands keep their tags and records, and fit; credits have no Japanese left."""
        widths = atlas(self.got(10115))[1]
        for i in shared_files.COMMANDS:
            old, new = self.read(i), self.got(i)
            a, b = shared_files.records(old), shared_files.records(new)
            self.assertEqual({k: v[0] for k, v in a.items()}, {k: v[0] for k, v in b.items()})
            blank = [bytearray(old), bytearray(new)]
            for at in a:
                for x in blank:
                    x[at:at+32] = bytes(32)
            self.assertEqual(*blank)
            for _, label in b.values():
                self.assertTrue(label.isascii())
                self.assertLessEqual(measure(label, widths), 326, label)
        for i in shared_files.CARDS:
            self.assertEqual(len(self.read(i)), len(self.got(i)))
        roll = [self_.decode("cp932").splitlines() for self_ in (self.read(shared_files.CREDITS), self.got(shared_files.CREDITS))]
        self.assertEqual(*map(len, roll))
        for a, b in zip(*roll):
            self.assertFalse(shared_files.KANA.search(b), b)
            self.assertEqual(bool(a.strip()), bool(b.strip()))

    def test_picture_sizes(self):
        """Only pixels and palettes change: same length, same headers."""
        for i, data in ui_images.members(self.read).items():
            old = self.read(i)
            self.assertEqual(len(old), len(data))
            self.assertEqual([p for p in ui_images.pictures(old)], [p for p in ui_images.pictures(data)], i)

    def test_scripts(self):
        """Same programs and instructions; only listed text operands differ."""
        for i in ui_scripts.MEMBERS:
            a, b = ui_scripts.split(self.read(i)), ui_scripts.split(self.got(i))
            self.assertEqual(len(a), len(b), i)
            self.assertEqual(ui_scripts.join(b), self.got(i))
            self.assertEqual([x is None for x in a], [x is None for x in b], i)
            for before, after in zip(a, b):
                if after is not None:
                    kinds = [[t[0] for t in ui_scripts.parse(x)[0]] for x in (before, after)]
                    self.assertEqual(*kinds, i)

    def test_strings(self):
        """Every listed string reads back in English through its slot or pointer."""
        texts = json.loads(ui_strings.TEXT.read_bytes())
        for name, rows in texts.items():
            old, new, base = self.before[name], self.after[name], ui_strings.BASE[name]
            words = {}
            for i, (w,) in enumerate(struct.iter_unpack("<I", old[:len(old)//4*4])):
                words.setdefault(w, []).append(4*i)
            for key, text in rows.items():
                at, want = int(key, 16), text.encode("cp932")
                if new[at:at+len(want)+1] == want+b"\0":
                    continue
                refs = words.get(base+at, [])
                self.assertTrue(refs, (name, key))
                for ref in refs:
                    to = struct.unpack_from("<I", new, ref)[0]-base
                    self.assertEqual(new[to:to+len(want)+1], want+b"\0", (name, key))
            self.assertEqual(len(old), len(new))

    def test_traits(self):
        """Traits compared by name have the same English on both sides."""
        old, new = self.read(11154), self.got(11154)
        texts = json.loads(ui_strings.TEXT.read_bytes())["ee"]
        labels = {}
        for off, size, text in json.loads(ui_files.TEXT.read_bytes())["11154"]["edits"]:
            labels.setdefault(old[off:off+size], text)
        pool = [k for k in texts if 0x29c630 <= int(k, 16) < 0x29c708]
        self.assertEqual(len(pool), 16)
        for key in pool:
            jp = ui_strings.slot(self.before["ee"], int(key, 16))[0]
            self.assertEqual(labels[jp], texts[key])
            self.assertIn(b'"' + texts[key].encode() + b'"', new)
        items = self.got(11168)
        for jp, en in json.loads(ui_files.TEXT.read_bytes())["prerequisites"].items():
            self.assertNotIn(b'"' + jp.encode("cp932") + b'"', items)
            self.assertEqual(labels[jp.encode("cp932")], en)

    def test_results(self):
        """Known stats show in English; the lookup strings and other text keep."""
        vm = self.machine()
        def text(at):
            raw = bytes(vm.mem_read(at, 80))
            return raw[:raw.index(0)]
        def put(at, raw, heap):
            if len(raw) < 11:
                vm.mem_write(at, bytes((len(raw)*2,))+raw.ljust(11, b"\0"))
            else:
                vm.mem_write(heap, raw+b"\0")
                vm.mem_write(at, struct.pack("<III", 0x101, len(raw), heap))
        def get(at):
            head = bytes(vm.mem_read(at, 12))
            return text(struct.unpack_from("<I", head, 8)[0]) if head[0] & 1 else head[1:1+(head[0] >> 1)]
        def helper(vm, at, size, _):      # the string helpers use R5900-only opcodes
            if at in (results.ASSIGN, results.APPEND):
                dst = vm.reg_read(reg("a0"))
                raw = text(vm.reg_read(reg("a1")))
                put(dst, (get(dst) if at == results.APPEND else b"")+raw, 0x1200000+(dst & 0xff)*64)
                vm.reg_write(UC_MIPS_REG_PC, vm.reg_read(reg("ra")))
        vm.hook_add(UC_HOOK_CODE, helper)
        labels = json.loads(results.LABELS.read_bytes())
        widths = atlas(self.got(10115))[1]
        space, sp = "\u3000", 0x1f00000
        for name in [*labels, "未知の項目", "最大体力の値段"]:
            columns = [name.encode("cp932"), "＋２".encode("cp932"), b""]
            for i, raw in enumerate(columns):
                put(0x1100000+16*i, raw, 0x1300000+64*i)
                put(sp+0xe8-16*i, raw, 0x1400000+64*i)
                vm.reg_write(reg(("s2", "s1", "s0")[i]), 0x1100000+16*i)
            vm.reg_write(reg("sp"), sp)
            vm.emu_start(results.START, results.END, count=20000)
            shown = [get(sp+0xe8-16*i) for i in range(3)]
            self.assertEqual([get(0x1100000+16*i) for i in range(3)], columns)
            self.assertEqual(shown[1:], [("＋２"+space*4).encode("cp932"), b""])
            if name in labels:
                self.assertEqual(shown[0].decode().rstrip(), labels[name])
                self.assertLessEqual(measure(shown[0].decode(), widths), results.WIDTH)
            else:
                self.assertEqual(shown[0], name.ljust(6, space).encode("cp932"))

    def test_name_box(self):
        """The box is measured with the English name; other text is untouched."""
        vm = self.machine()
        word = struct.unpack_from("<I", self.after["ee"], name_display.BOX_HOOK-BASE)[0]
        self.assertEqual(word >> 26, 3)
        cases = {"深澤\u3000正俊": b"Masatoshi Fukazawa", "達成条件": b"Objective", "Koga": None, "深澤": None}
        for text, want in cases.items():
            vm.mem_write(0x1000000, text.encode("cp932")+b"\0")
            vm.reg_write(reg("a0"), 0x1000000)
            vm.reg_write(reg("s0"), 0x1000000)
            vm.reg_write(reg("a1"), 0x77)
            vm.emu_start((word & 0x3ffffff) << 2, name_display.STRCMP, count=100000)
            self.assertEqual(vm.reg_read(UC_MIPS_REG_PC), name_display.STRCMP)
            self.assertEqual((vm.reg_read(reg("a0")), vm.reg_read(reg("a1"))), (0x1000000, 0x77))
            at = vm.reg_read(reg("s0"))
            if want is None:
                self.assertEqual(at, 0x1000000)
            else:
                self.assertEqual(bytes(vm.mem_read(at, len(want)+1)), want+b"\0")


if __name__ == "__main__":
    unittest.main()
