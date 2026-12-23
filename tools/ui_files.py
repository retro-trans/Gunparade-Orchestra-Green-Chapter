"""English for small text files: game over screens, traits and
the name table for generated soldiers.

work/ui/traits_and_names.json holds, by member, a hash of the original file
and the changed spans as [offset, length, English]. The program compares some
traits by name, so tools/ui_strings.py uses the same English for them.
"""
import hashlib
import json
from pathlib import Path

TEXT = Path("work/ui/traits_and_names.json")


def translated(data, record):
    if hashlib.sha1(data).hexdigest() != record["sha1"]:
        raise ValueError("Unexpected text file")
    out, at = bytearray(), 0
    for off, size, text in record["edits"]:
        if off < at or off + size > len(data):
            raise ValueError("Overlapping text edits")
        out += data[at:off] + text.encode("cp932")
        at = off + size
    return bytes(out + data[at:])


def members(read):
    return {int(i): translated(read(int(i)), r) for i, r in json.loads(TEXT.read_bytes()).items() if i.isdigit()}


def prerequisites(items):
    """Item uses can require a trait, matched by the name in ATTRIBUTE.AQA."""
    names = json.loads(TEXT.read_bytes())["prerequisites"]
    total = 0
    for jp, en in names.items():
        old = b'"' + jp.encode("cp932") + b'"'
        total += items.count(old)
        items = items.replace(old, b'"' + en.encode("ascii") + b'"')
    if total != 22:
        raise ValueError("Unexpected item prerequisites")
    return items
