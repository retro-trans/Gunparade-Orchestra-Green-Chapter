"""Preview unexported bilingual batches and test their combined disc fit. No writes."""
import json
import re
from pathlib import Path

from build import Disc, EN, load, scenes
from extract import load_rows, scan
from pack import encode
from review_batch import line_width, fit_limits
from strip_jp import validate
from vwf import atlas


def drafts():
    rows = {}
    for path in sorted(EN.glob("scene_batch*.json")):
        m = re.fullmatch(r"scene_batch(\d{4})\.json",path.name)
        if not m or path.with_suffix(".en.json").exists():
            continue
        number = int(m[1])
        group = [r for r in json.loads(path.read_bytes()) if not r["context_only"]]
        if not any(r["en"] for r in group):
            continue
        start = (number-1)*80+1
        if not 1 <= len(group) <= 80 or any(not r["en"] for r in group):
            raise ValueError(f"Incomplete draft {path}")
        for i,r in enumerate(group,start):
            if r["ordinal"] != i or i in rows:
                raise ValueError(f"Ordinal mismatch at {i}")
            rows[i] = r
        print(number,len(group),group[0]["id"],group[0]["en"],"through",group[-1]["id"])
    if not rows:
        return {}
    sources = (r for r in load_rows() if r["kind"]=="dialogue")
    result = {}
    last = max(rows)
    for i,r in enumerate(sources,1):
        if i in rows:
            draft = rows[i]
            if any(r[k]!=draft[k] for k in ("id","jp","cue","voice","section")):
                raise ValueError(f"Source mismatch at {i}")
            result[r["id"]] = draft["en"]
        elif (i-1)//80*80+1 in rows:
            raise ValueError(f"Missing ordinal {i}")
        if i%80==0 and i==last:
            break
    if len(result)!=len(rows):
        raise ValueError("Unknown or duplicate ID")
    validate(result)
    return result


def check(d,pending):
    translations = load("scene")
    if translations.keys() & pending.keys():
        raise ValueError("Already exported ID in draft")
    translations.update(pending)
    changed = {int(k.split(":")[0]) for k in pending}
    subset = {k:v for k,v in translations.items() if int(k.split(":")[0]) in changed}
    cast = json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
    widths = atlas(d.asset(d.entries[10115]))[1]
    for k,s in pending.items():
        body = s.strip("<>|").rstrip("♪★▽")
        max_px,max_chars = fit_limits(k)
        if line_width(k,s,widths,cast)>max_px or len(body)>max_chars:
            raise ValueError((k,s,"display fit"))
    errors = []
    for i,buf in scenes(d.entries,subset):
        entry = d.entries[i]
        raw = d.asset(entry)
        if raw!=entry.path.read_bytes():
            raise ValueError(f"Stale source at {i}")
        def dialogue(data):
            return [r for r in scan(entry,data) if r["kind"]=="dialogue"]
        old,new = dialogue(raw),dialogue(buf)
        if len(old)!=len(new):
            raise ValueError((i,"row count"))
        for a,b in zip(old,new):
            if any(a[k]!=b[k] for k in ("controls","cue","voice","section")):
                raise ValueError((a["id"],"metadata mismatch"))
            if b["jp"]!=translations.get(a["id"],a["jp"]):
                raise ValueError((a["id"],"text mismatch"))
        try:
            packed = encode(entry,buf)
            print(i,len(old),"rows",len(buf),"decoded bytes",len(packed),"on disc")
        except ValueError:
            # build.py moves members that outgrow their sectors into the
            # grown GPOFILES.BIN (tools/disc_layout.py).
            from build import grow
            packed,_ = grow(entry,buf)
            print(i,len(old),"rows",len(buf),"decoded bytes",len(packed),"on disc (moved)")
    if errors:
        raise ValueError(errors)
    print(len(pending),"draft rows checked in",len(changed),"assets. No files written.")


if __name__=="__main__":
    d = Disc()
    try:
        check(d,drafts())
    finally:
        d.close()
