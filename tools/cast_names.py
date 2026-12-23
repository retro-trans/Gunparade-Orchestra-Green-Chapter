"""English names for the character tables CHR000-CHR002.

The game fills names into cutscenes, battle chat and other text from these
tables, not from the menus' draw-time replacement. Each record has four name
fields: name (family, full-width space, given), familyName, firstName and
shortName, the form used in running text. Only those four values change. IDs,
code names and every other byte stay as they are.

Run it to list the new values and check them: python tools/cast_names.py
"""
import json
import re
from pathlib import Path

MEMBERS = (10263, 10264, 10265)
FIELDS = ("name", "familyName", "firstName", "shortName")
LINE = re.compile(rb"(?m)^(\t(name|familyName|firstName|shortName)\t+)([^\t\r\n]*)(\r?)$")
# Names that are not "given family" in the glossary, or whose short form is
# neither part. Keyed by the original full name, without the full-width space.
SPECIAL = {
    "ハードボイルドペンギン": ("Hard-Boiled", "Penguin", "Penguin"),
    "青の厚志": ("the Blue", "Atsushi", "Atsushi"),
    "スキピオ・ヌマ・ブフリコラ": ("Scipio", "Scipio", "Scipio"),
    # Called Estelle in the glossary's dialogue forms. The table says 紅 (Huang).
    "紅・エステル・ヴァラ": ("Huang", "Vara", "Estelle"),
    "牧原倖": ("Makihara", "Yuki", "Yuki"),
    "伯爵": ("The Countess", "The Countess", "The Countess"),
    "シマシマ": ("Shimashima", "Shimashima", "Shimashima"),
}
FULL = {"ハードボイルドペンギン": "Hard-Boiled Penguin",
        "スキピオ・ヌマ・ブフリコラ": "Scipio Numa Bufricola"}


def glossary():
    cast = json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
    return {c["jp"]: c["en"] for c in cast}


def english(fields, names):
    """The four English values for one record's original fields."""
    key = fields["name"].replace("\u3000", "")
    full = FULL.get(key) or names[key]
    if key in SPECIAL:
        family, first, short = SPECIAL[key]
    else:
        first, family = full.split(" ", 1)
        if fields["shortName"] == fields["familyName"]:
            short = family
        elif fields["shortName"] == fields["firstName"]:
            short = first
        else:
            raise ValueError(f"Unknown short name for {full}")
    return {"name": full, "familyName": family, "firstName": first, "shortName": short}


def convert(data, names):
    """Return the table with English names, and the list of changed records."""
    out, records = bytearray(), []
    for chunk in re.split(rb"(?m)(?=^\{\r?$)", data):
        found = {m.group(2).decode(): m.group(3).decode("cp932") for m in LINE.finditer(chunk)}
        if not found:
            out += chunk
            continue
        if set(found) != set(FIELDS):
            raise ValueError(f"Incomplete record {found}")
        new = english(found, names)
        # Scripts, battle data and the program find characters by the full
        # name, so that field keeps its original value.
        new["name"] = found["name"]
        for key, value in new.items():
            if key == "name":
                continue
            if not value.isascii() or not value.isprintable() or "\t" in value or len(value) > 31:
                raise ValueError(value)
        chunk = LINE.sub(lambda m: m.group(1) + new[m.group(2).decode()].encode("cp932") + m.group(4), chunk)
        out += chunk
        records.append(new)
    if LINE.sub(b"", bytes(out)) != LINE.sub(b"", data):
        raise ValueError("Changed something besides the name fields")
    return bytes(out), records


TITLE = 10275 + 2000  # TITLEMESS.AQA, member 12275
LABEL = re.compile(rb'(c\d+\s+)(-?\d+)(,\s*")([^"]+)(")')


def title(data, full):
    """Give the new-game cast list the same names as the tables.

    The game finds the chosen character by this label, so it must equal the
    table's name field exactly. `full` maps charaId to the English full name.
    """
    seen = set()
    def label(m):
        num = int(m.group(2))
        if num not in full:
            return m.group(0)
        seen.add(num)
        return m.group(1) + m.group(2) + m.group(3) + full[num].encode("ascii") + m.group(5)
    out = LABEL.sub(label, data)
    if not seen:
        raise ValueError("No cast labels found")
    return out


def members(read):
    """English bytes for each table and the cast list. `read(member)` gives current bytes."""
    names = glossary()
    out, full = {}, {}
    for m in MEMBERS:
        data, records = convert(read(m), names)
        out[m] = data
        for num, r in zip(re.findall(rb"(?m)^\tcharaId\t+(\d+)", data), records):
            full[int(num)] = r["name"]
    if len(full) != 69:
        raise ValueError("Unexpected character count")
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    from extract import entries
    catalog = entries()
    names = glossary()
    total = 0
    for m in MEMBERS:
        data, records = convert(catalog[m].path.read_bytes(), names)
        total += len(records)
        for r in records:
            print(m, r["name"], "|", r["familyName"], "|", r["firstName"], "|", r["shortName"])
    print(total, "characters")
