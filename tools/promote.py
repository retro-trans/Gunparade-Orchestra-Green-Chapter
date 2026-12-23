"""Preview moving a reviewed range of English-only files to the next ISO input set."""
import argparse
import json
from build import EN, load
from check_pending import drafts
from strip_jp import STAGED, validate


def promote(start, end, write):
    if not 1 <= start <= end:
        raise ValueError("Specify inclusive batch numbers")
    pending = drafts()
    live = load("scene")
    changes = []
    for i in range(start, end+1):
        name = f"scene_batch{i:04}"
        source = STAGED / (name+".en.json")
        dest = EN / source.name
        if dest.exists():
            raise FileExistsError(dest)
        staged = json.loads(source.read_bytes())
        validate(staged)
        rows = json.loads((EN / (name+".json")).read_bytes())
        expected = {r["id"]:pending[r["id"]] for r in rows if not r["context_only"]}
        if not expected or staged!=expected or live.keys() & staged.keys():
            raise ValueError(f"Stale or overlapping {source}")
        print(source,"->",dest,len(staged),next(iter(staged.items())))
        live.update(staged)
        changes.append((source,dest))
    print(len(changes),"batches. New script row count",len(live))
    if write:
        for source,dest in changes:
            source.rename(dest)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("start",type=int)
    p.add_argument("end",type=int)
    p.add_argument("--write",action="store_true")
    a=p.parse_args()
    promote(a.start,a.end,a.write)
