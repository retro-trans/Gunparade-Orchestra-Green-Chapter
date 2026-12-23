"""SCPS-15108 ISO and GPOPACK1 reader. Run from the project root."""
from pathlib import Path
import argparse
import hashlib
import json
import struct
from typing import NamedTuple

import pycdlib

SOURCE = Path("work/source")
ELF = "SCPS_151.08"
EXE = [ELF, "OVL_FREE.BIN", "OVL_BTL.BIN"]
RECORD = struct.Struct("<IHHIII")


class Entry(NamedTuple):
    id: int
    name: str
    parent: int
    link: int
    blocks: int
    offset: int
    size: int
    stored: int

    @property
    def path(self):
        return SOURCE / "files" / f"{self.id:05}_{self.name}"


def decompress(buf):
    out = bytearray()
    i = 0
    while i < len(buf):
        flag = buf[i]
        i += 1
        for bit in range(8):
            if i == len(buf):
                break
            if flag >> bit & 1:
                out.append(buf[i])
                i += 1
            else:
                pos, length = struct.unpack_from("<HB", buf, i)
                i += 3
                distance = (len(out) - pos - 259) % 65536 or 65536
                for _ in range(length + 4):
                    out.append(out[-distance] if distance <= len(out) else 0)
    return out


def decode(e, data):
    if not e.blocks:
        return data[:e.size]
    out = bytearray()
    p = 0
    for block in range(e.blocks):
        span, size = struct.unpack_from("<iI", data, p)
        if span < 0:
            raw, length = struct.unpack_from("<II", data, p + 8)
            part = decompress(data[p + 16:p + 16 + length])
            if raw != size or length + 16 > -span:
                raise ValueError((e, block, raw, size, length, span))
        else:
            part = data[p + 8:p + 8 + size]
        if len(part) != size:
            raise ValueError((e, block, len(part), size))
        out.extend(part)
        p += abs(span)
    if len(out) != e.size or p != e.stored:
        raise ValueError((e, len(out), p))
    return bytes(out)


class Disc:
    def __init__(self, path=None):
        self.path = Path(path) if path else next(Path(".").glob("*.iso"))
        self.iso = pycdlib.PyCdlib()
        self.iso.open(str(self.path))
        self.f = self.path.open("rb")
        t = self.read("GPOFILES.TBL")
        self.table = t
        self.base, length = self.loc("GPOFILES.BIN")
        total, _, strings, _, names, _, _, _, _, _, _, _, paths, _, self.index, table_len = struct.unpack_from("<16I", t, 8)
        if t[:8] != b"GPOPACK1" or total != len(t):
            raise ValueError("Expected GPOPACK1")
        def word(n):
            start = strings + struct.unpack_from("<I", t, names + 8 * (n-1))[0]
            return t[start:t.index(0, start)].decode("cp932") if n else ""
        self.entries = []
        for i in range(table_len // RECORD.size):
            a, link, blocks, offset, size, stored = RECORD.unpack_from(t, self.index + i * RECORD.size)
            x, y, parent = struct.unpack_from("<3H", t, paths + a * 2)
            name = word(x) + "." + word(y)
            if Path(name).name != name or offset + stored > length:
                raise ValueError((name, offset, stored))
            self.entries.append(Entry(i, name, parent, link, blocks, offset, size, stored))

    def loc(self, name):
        r = self.iso.get_record(iso_path="/" + name + ";1")
        return r.extent_location() * 2048, r.data_length

    def read(self, name):
        pos, length = self.loc(name)
        self.f.seek(pos)
        return self.f.read(length)

    def asset(self, e):
        self.f.seek(self.base + e.offset)
        return decode(e, self.f.read(e.stored))

    def close(self):
        self.f.close()
        self.iso.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--iso")
    args = parser.parse_args()
    disc = Disc(args.iso)
    if args.write:
        (SOURCE / "files").mkdir(parents=True, exist_ok=True)
    def save(path, data):
        if args.write and (not path.exists() or path.read_bytes() != data):
            path.write_bytes(data)
    for name in EXE + ["GPOFILES.TBL", "GPOVOICE.TBL", "SYSTEM.CNF"]:
        save(SOURCE / name, disc.read(name))
    manifest = []
    for e in disc.entries:
        data = disc.asset(e)
        if e.id % 1000 == 0 or e.id in (10114, 11008):
            print(e.path, len(data), data[:18], flush=True)
        save(e.path, data)
        manifest.append(dict(e._asdict(), sha256=hashlib.sha256(data).hexdigest()))
    save(SOURCE / "manifest.json", json.dumps(manifest, indent=1).encode())
    print(len(manifest), "entries,", sum(e.size for e in disc.entries), "bytes")
    disc.close()
