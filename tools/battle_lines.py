"""Compile plain English squad lines into wrapped battle message files.

Input: work/translation/en/battle_lines/<member>.txt, one `msgno<TAB>English`
per distinct source line (the first msgno that uses it). Repeats are filled in,
lines are wrapped to the battle window, and battle_<member>.en.json is written.
`|` forces a line break and `▽` marks a page, as in the source.
The briefing files are in work/translation/en/briefings, keyed 12.0, 12.1, ... where one message has several texts.
"""
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

from battle_trial import BLOCK, EN, TAG, fits, limit_px, line_px, parts
from build import TARGET
from disc import Disc
from vwf import atlas

LINES = EN / "battle_lines"
BRIEFINGS = EN / "briefings"


def messages(data):
    """Return [(msgno, state, text)] for the messages the game reads."""
    out = []
    for m in BLOCK.finditer(data.decode("cp932")):
        state = re.search(r"(?m)^[ \t]*state[ \t]+(\d+)", m[0])
        out += [(key, state[1], t[2]) for key, t in parts(m[0])] if state else []
    return out


def wrap(text, widths, member=None):
    """Use as few lines as possible, then prefer sentence ends and even lines."""
    limit = limit_px(member)

    def piece(words):
        n = len(words)

        @lru_cache(None)
        def best(i):
            if i == n:
                return (0, 0, ())
            found = []
            for j in range(i + 1, n + 1):
                line = " ".join(words[i:j])
                w = line_px(line, widths, member)
                if w > limit and j > i + 1:
                    break
                count, cost, rest = best(j)
                cost += (limit - w) ** 2 / 1000
                if j < n and not re.search(r"[.!?,]$", words[j - 1]):
                    cost += 15
                found.append((count + 1, cost, (line,) + rest))
            return min(found)
        return best(0)[2]

    return "▽".join("\\n".join(l for part in page.split("|") for l in piece(part.split()))
                    for page in text.split("▽"))


def compile_member(rows, english, common, widths, member=None):
    """Return ({msgno: wrapped text}, [problems])."""
    groups, out, bad = {}, {}, []
    for number, state, text in rows:
        groups.setdefault(text, []).append((number, state))
    left = dict(english)
    for text, uses in groups.items():
        first = uses[0][0]
        new = left.pop(first, None) or common.get(text)
        if new is None:
            bad.append(f"{first}: missing {text}")
            continue
        if sorted(TAG.findall(new)) != sorted(TAG.findall(text)):
            bad.append(f"{first}: tags differ: {new} / {text}")
        if new.count("▽") != text.count("▽"):
            bad.append(f"{first}: pages differ")
        if not new.replace("▽", "").isascii() or "%" in new:
            bad.append(f"{first}: unsupported character: {new}")
            continue
        done = wrap(new, widths, member)
        for number, state in uses:
            try:
                fits(number, state, done, widths, member)
            except ValueError as e:
                bad.append(f"{e}: {done}")
                break
        out.update((n, done) for n, _ in uses)
    bad += [f"{n}: not a first use" for n in left]
    return out, bad


def main(members):
    d = Disc(TARGET)
    failed = False
    try:
        widths = atlas(d.asset(d.entries[10115]))[1]
        common = json.loads((LINES / "common.json").read_bytes())
        for member in members or sorted(
                int(p.stem) for folder in (LINES, BRIEFINGS) for p in folder.glob("*.txt")):
            rows = messages(d.asset(d.entries[member]))
            english = {}
            path = BRIEFINGS / f"{member}.txt"
            briefing = path.exists()
            if not briefing:
                path = LINES / f"{member}.txt"
            for line in path.read_text("utf-8").splitlines():
                if line.strip():
                    n, text = line.split("\t", 1)
                    if n in english:
                        raise ValueError(f"{member}: {n} given twice")
                    english[n] = text.strip()
            out, bad = compile_member(
                rows, english, {} if briefing else common, widths, member)
            print(member, len(out), "of", len(rows), "messages,", len(bad), "problems")
            for b in bad:
                print("  ", b)
            failed |= bool(bad)
            if not bad:
                with open(EN / f"battle_{member}.en.json", "w", encoding="utf-8", newline="\n") as f:
                    json.dump(out, f, ensure_ascii=False, indent=1)
    finally:
        d.close()
    return failed


if __name__ == "__main__":
    sys.exit(main([int(a) for a in sys.argv[1:]]))
