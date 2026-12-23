"""Compare original and rebuilt player-facing text, with source offsets."""
import argparse
from collections import Counter
import hashlib
import json
from disc import Disc, EXE, SOURCE
from build import TARGET, load, plan, verify
from extract import scan, scan_exe, JP, load_rows


def audit(src, target, deep=False):
    assets,elf,writes = plan(src)
    verify(target.path,assets,elf,writes)
    if deep:
        # Check every sector, not only the assets known to the packer.
        src.f.seek(0)
        target.f.seek(0)
        cursor = 0
        for off, expected in sorted(writes.items())+[(src.path.stat().st_size,b"")]:
            while cursor < off:
                n = min(4*1024*1024,off-cursor)
                if src.f.read(n)!=target.f.read(n):
                    raise ValueError(f"Unexpected ISO difference after {cursor:#x}")
                cursor += n
            src.f.seek(len(expected),1)
            target.f.seek(len(expected),1)
            cursor += len(expected)
        if target.path.stat().st_size != src.path.stat().st_size:
            raise ValueError("Disc length differs")
    stats = Counter()
    seen = set()
    approved = load("scene")
    for row in load_rows():
        k = row["kind"]
        stats[k]+=1
        if row["id"] in approved:
            seen.add(row["id"])
            stats["covered_"+k]+=1
    if seen!=set(approved):
        raise ValueError(set(approved)-seen)
    stats["covered_sequence"] = sum(map(len, load("prologue").values()))
    stats["ui_edits"] = len(load("ui"))
    report = {}
    def count(items):
        return dict(Counter(r["kind"] for r in items if JP.search(r["jp"])))
    for name in EXE:
        before,after = src.read(name),target.read(name)
        report[name] = [count(scan_exe(name,buf)) for buf in (before,after)]
    for e,t in zip(src.entries,target.entries):
        if e.id not in assets:
            # Members after a grown one move up (build.shift_tail); verify()
            # has already checked that they decode unchanged.
            if e._replace(offset=t.offset)!=t:
                raise ValueError(e.id)
            continue
        old,new = src.asset(e),target.asset(t)
        report[e.name] = [count(scan(e,old)), count(scan(t,new))]
        if e.name.endswith("TXT.BIN"):
            old_rows = [r for r in scan(e,old) if r["kind"]=="dialogue"]
            new_rows = [r for r in scan(t,new) if r["kind"]=="dialogue"]
            if len(old_rows)!=len(new_rows):
                raise ValueError(e.name)
            for a,b in zip(old_rows,new_rows):
                if b["jp"] != approved.get(a["id"],a["jp"]) or a["controls"]!=b["controls"]:
                    raise ValueError(a["id"])
    return dict(deep=deep,counts=dict(stats),by_file_before_after=report,
                elf_sha256=hashlib.sha256(elf).hexdigest())


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--write",action="store_true")
    p.add_argument("--deep",action="store_true")
    a=p.parse_args()
    d,t = Disc(),Disc(TARGET)
    result = audit(d,t,a.deep)
    print(result)
    if a.write:
        (SOURCE/"coverage.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    d.close()
    t.close()
