"""English rows for the battle screens' name tables, BSTR1-BSTR19.DBX.

Each `strdata` line is one entry, read by row. work/translation/en/
battle_names.json holds the English rows by member, with a hash of the original
table. BSTR0 stays Japanese: its full names are lookup keys, and
tools/name_display.py swaps them for English when they are drawn.
"""
import hashlib
import json
import re
from pathlib import Path

TEXT = Path("work/translation/en/battle_names.en.json")
ROW = re.compile(rb"(strdata[ \t]+)([^\r\n]*?)(?=[ \t]*\r?\n)")


def translated(data, record):
    if hashlib.sha1(data).hexdigest() != record["sha1"]:
        raise ValueError("Unexpected battle table")
    rows = iter(record["rows"])

    def swap(m):
        text = next(rows).encode("cp932")
        if any(c in text for c in b"\t\r\n") or bool(text) != bool(m[2]):
            raise ValueError(f"Bad battle name {text}")
        return m[1] + text
    out = ROW.sub(swap, data)
    if next(rows, None) is not None:
        raise ValueError("Battle table rows differ")
    return out


def members(read):
    return {int(i): translated(read(int(i)), r) for i, r in json.loads(TEXT.read_bytes()).items()}
