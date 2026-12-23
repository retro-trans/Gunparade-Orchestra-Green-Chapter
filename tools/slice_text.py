"""Local, read-only source slices with neighboring context, for manual editing."""
import argparse
import json
import csv
from pathlib import Path
from extract import load_rows
from build import load, EN
from strip_jp import STAGED, validate


def progress():
    """Produce an ID-only checklist in catalogue order without source text."""
    translations = load("scene")
    staged = {}
    for path in sorted(STAGED.glob("scene_batch*.en.json")):
        rows = json.loads(path.read_bytes())
        validate(rows)
        if rows.keys() & (translations.keys() | staged.keys()):
            raise ValueError(f"Duplicate staged IDs in {path}")
        staged.update(rows)
    unresolved = set(staged)
    ids = []
    number = 1
    def summary():
        done = sum(k in translations for k in ids)
        first_open = next((k for k in ids if k not in translations),"")
        waiting = sum(k in staged for k in ids)
        unresolved.difference_update(ids)
        next_draft = next((k for k in ids if k not in translations and k not in staged),"")
        return (number,ids[0],ids[-1],len(ids),done,len(ids)-done,first_open,
                waiting,len(ids)-done-waiting,next_draft)
    for r in load_rows():
        if r["kind"]!="dialogue":
            continue
        ids.append(r["id"])
        if len(ids)==80:
            yield summary()
            number += 1
            ids.clear()
    if ids:
        yield summary()
    if unresolved:
        raise ValueError(f"Staged IDs missing from catalogue: {sorted(unresolved)[:2]}")


def batch(number, context=4):
    first, last = (number-1)*80, number*80
    translations = load("scene")
    selected = []
    n = 0
    for r in load_rows():
        if r["kind"]!="dialogue":
            continue
        if n>=last+context:
            break
        if n>=first-context:
            selected.append(dict(r, ordinal=n+1, context_only=not first<=n<last,
                                 en=translations.get(r["id"],"")))
        n+=1
    if n<=first:
        raise IndexError(number)
    return selected


if __name__=="__main__":
    p = argparse.ArgumentParser()
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("number",type=int,nargs="?")
    mode.add_argument("--progress",action="store_true")
    p.add_argument("--write",action="store_true")
    a = p.parse_args()
    if a.progress:
        path=Path("docs/dialogue-progress.csv")
        groups=list(progress())
        print(path, len(groups), "batches", sum(g[4] for g in groups), "covered",
              sum(g[5] for g in groups), "outside ISO",sum(g[7] for g in groups),"staged",
              sum(g[8] for g in groups),"undrafted")
        for row in groups[:1]+[g for g in groups if g[7]][:1]+[g for g in groups if g[8]][:1]+groups[-1:]:
            print(row)
        if a.write:
            with path.open("w",encoding="utf8",newline="") as f:
                table=csv.writer(f)
                table.writerow(["batch","start_id","end_id","rows","covered","remaining","next_id",
                                "staged","undrafted","next_draft_id"])
                table.writerows(groups)
        raise SystemExit(0)
    if a.number<1:
        p.error("Slices start at 1")
    records = batch(a.number)
    path = EN / f"scene_batch{a.number:04}.json"
    print(path,len(records),"including context")
    sample = next(r for r in records if not r["context_only"])
    print(sample["id"],ascii(sample["jp"][:32]),sample["en"])
    if a.write:
        with path.open("x",encoding="utf8") as f:
            json.dump(records,f,ensure_ascii=False,indent=2)
