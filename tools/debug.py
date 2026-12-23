"""PINE control for the project PCSX2 and offline state inspection."""
import argparse
import ctypes
from datetime import datetime
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import time
import zipfile

EMU = Path("work/emulator/pcsx2").resolve()
STATES = EMU.parent / "states"
PORT = int(os.getenv("GPO_PINE_PORT", 28152))
SERIAL = "SCPS-15108"
PAD = 0x2e63b0
MASK = 0x2e6454
TICK = MASK + 4
STICK = MASK + 8
BUTTONS = dict(select=0x100, start=0x800, up=0x1000, right=0x2000, down=0x4000,
               left=0x8000, l2=1, r2=2, l1=4, r1=8, triangle=16, circle=32, cross=64, square=128)


def check_owner():
    # Check the PID that owns the listening socket before sending PINE commands.
    lines = subprocess.check_output(["netstat", "-ano", "-p", "tcp"]).decode(errors="replace")
    pids = {ln.split()[-1] for ln in lines.splitlines() if re.search(rf":{PORT}\s+\S+:0\s", ln)}
    if len(pids) != 1:
        raise RuntimeError(f"Expected one listener on {PORT}")
    pid = int(pids.pop())
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.OpenProcess(4096, False, pid))
    buf = ctypes.create_unicode_buffer(32768)
    try:
        if not handle or not kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(ctypes.c_uint(len(buf)))):
            raise ctypes.WinError(ctypes.get_last_error())
        exe = buf.value
    finally:
        if handle:
            kernel.CloseHandle(handle)
    if Path(exe) != EMU / "pcsx2-qt.exe":
        raise RuntimeError("Another application owns the port")


class Pine:
    def __init__(self):
        check_owner()
        self.sock = socket.create_connection(("127.0.0.1", PORT), 12)
        self.stream = self.sock.makefile("rb")
        self.serial = self.command(b"\x0c")[4:].rstrip(b"\0").decode()
        if self.serial != SERIAL:
            raise RuntimeError(f"Expected {SERIAL}, got {self.serial!r}")

    def command(self, payload):
        self.sock.sendall(struct.pack("<I", len(payload) + 4) + payload)
        size, status = struct.unpack("<IB", self.stream.read(5))
        if status or not 5 <= size <= 0x100000:
            raise RuntimeError("PINE command failed")
        data = self.stream.read(size - 5)
        if len(data) != size - 5:
            raise EOFError("Short PINE response")
        return data

    def read(self, address, size):
        if address < 0 or size < 1 or address + size > 0x2000000:
            raise ValueError("Outside EE RAM")
        start = address & ~7
        data = bytearray()
        for i in range(start, address + size, 2048):
            data.extend(self.command(b"".join(struct.pack("<BI", 3, p)
                for p in range(i, min(i + 2048, address + size), 8))))
        return data[address - start:address - start + size]

    def stick(self, x=0, y=0):
        """Set raw left-stick bytes. (0, 0) returns control to the pad."""
        if not (0 <= x <= 255 and 0 <= y <= 255):
            raise ValueError("Invalid stick axis")
        if self.read(PAD + 84, 4) != struct.pack("<I", 0x95070000 | (STICK & 65535)):
            raise ValueError("Requires the analog debug ELF")
        self.command(struct.pack("<BIBB", 5, STICK, x, y))

    def press(self, name):
        if self.read(PAD + 24, 4) != struct.pack("<I", 0x3c08002e):
            raise ValueError("Use the debug ELF for virtual input")
        def set_mask(bits):
            self.command(struct.pack("<BIH", 5, MASK, bits))
        try:
            set_mask(BUTTONS[name])
            old = struct.unpack("<I", self.read(TICK, 4))[0]
            for _ in range(250):
                tick = struct.unpack("<I", self.read(TICK, 4))[0]
                if (tick-old) & 0xffffffff >= 6:
                    return
                time.sleep(.01)
            raise TimeoutError("No pad polling")
        finally:
            set_mask(0)

    def capture(self, label, keep):
        if not re.fullmatch("[A-Za-z0-9_-]+", label):
            raise ValueError(label)
        name = datetime.now().strftime("%Y%m%d_%H%M%S_%f_") + label
        target = Path("work/ui") / (name + ".png")
        target.parent.mkdir(parents=True, exist_ok=True)
        def find():
            return list((EMU / "sstates").glob(SERIAL+"*.09.p2s"))
        prev = {p: p.stat().st_mtime_ns for p in find()}
        self.command(b"\x09\x09")
        for _ in range(1200):
            time.sleep(.1)
            for path in find():
                try:
                    if path.stat().st_mtime_ns == prev.get(path):
                        continue
                    with zipfile.ZipFile(path) as z:
                        # Before the first frame PCSX2 can save valid EE memory
                        # without including a screenshot. Don't hold PINE open
                        # waiting for a file that will never be added.
                        png = z.read("Screenshot.png") if "Screenshot.png" in z.namelist() else None
                        if png is None and z.getinfo("eeMemory.bin").file_size!=0x2000000:
                            continue
                    if keep:
                        STATES.mkdir(exist_ok=True)
                        state=STATES / (name + ".p2s")
                        state.write_bytes(path.read_bytes())
                        print(state)
                    if png is None:
                        if not keep:
                            raise RuntimeError("No screenshot yet. Wait for the first frame.")
                        print("Saved pre-frame state without a screenshot.")
                        return
                    target.write_bytes(png)
                    print(target)
                    return
                except (OSError, zipfile.BadZipFile, KeyError):
                    continue
        raise TimeoutError("No new state in slot 9")


def ram(file):
    with zipfile.ZipFile(file) as z:
        return z.read("eeMemory.bin")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["status","read","shot","save","press","ram","diff","load"])
    p.add_argument("args", nargs="*")
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    op, args = a.action, a.args
    if op == "diff":
        left, right = (ram(x) for x in args[:2])
        lo, hi = [int(x, 0) for x in args[2:]] or (0, len(left))
        count = 0
        for i in range(lo, hi, 4):
            if left[i:i+4] != right[i:i+4]:
                if count < 64:
                    print(hex(i), left[i:i+4].hex(), right[i:i+4].hex())
                count += 1
        print(count, "changed words")
    elif op == "ram":
        data = ram(args[0])
        print(len(data), "bytes to", args[1])
        if a.apply:
            with open(args[1], "xb") as f:
                f.write(data)
    else:
        client = Pine()
        print(client.serial, "PINE", PORT, client.command(b"\x08")[4:].decode().strip("\0"))
        if op == "read":
            print(client.read(*(int(x,0) for x in args)).hex(" ",4))
        elif op != "status":
            print(op, args, "apply" if a.apply else "preview")
            if a.apply:
                if op == "press":
                    for key in args:
                        client.press(key)
                        time.sleep(.5)
                elif op == "load":
                    client.command(b"\x0a\x09")
                else:
                    client.capture(args[0], op == "save")
