"""Validate shareable .en.json files or export offset-keyed local bilingual rows."""
import argparse
import json
from pathlib import Path
import re

EN = Path("work/translation/en")
STAGED = EN / "staged"


def validate(data):
    payload = json.dumps(data, ensure_ascii=False,indent=2) + "\n"
    if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uff61-\uff9f]",payload):
        raise ValueError("Japanese script in English export")
    if re.search(r'"(?:jp|source_text|context|Japanese)"\s*:',payload):
        raise ValueError("Source field in export")
    return payload


def export(source, folder, write):
    records = json.loads(source.read_bytes())
    out = {}
    for r in records:
        if r.get("en") and not r.get("context_only"):
            if r["id"] in out or not re.fullmatch(r"\d+:[0-9a-f]{6}",r["id"]):
                raise ValueError("Duplicate or invalid ID")
            out[r["id"]] = r["en"]
    payload = validate(out)
    dest = folder / (source.stem+".en.json")
    if dest.exists():
        if dest.read_bytes()!=payload.encode("utf8") and dest.read_text(encoding="utf8")!=payload:
            raise ValueError(f"Existing translation differs at {dest}")
        return
    print(dest,len(out),payload[:120])
    if write:
        folder.mkdir(parents=True,exist_ok=True)
        with dest.open("x",encoding="utf8") as f:
            f.write(payload)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source",nargs="?",type=Path)
    p.add_argument("--write",action="store_true")
    p.add_argument("--stage",action="store_true",help="Preview all checked drafts outside the ISO input folder")
    a=p.parse_args()
    if a.stage:
        if a.source:
            p.error("--stage takes all pending batches, omit the source argument")
        from check_pending import check, drafts, Disc
        pending = drafts()
        d = Disc()
        try:
            check(d,pending)
        finally:
            d.close()
        for path in sorted(EN.glob("scene_batch[0-9][0-9][0-9][0-9].json")):
            if path.with_suffix(".en.json").exists():
                continue
            group = json.loads(path.read_bytes())
            if any(r["id"] in pending and not r["context_only"] for r in group):
                export(path,STAGED,a.write)
    elif a.source:
        export(a.source,EN,a.write)
    for path in EN.rglob("*.en.json"):
        validate(json.loads(path.read_bytes()))
        print("Checked",path)
