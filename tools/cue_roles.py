"""Trace literal dialogue calls and name bindings in the local scene files.

This is a static reading aid. A conditional assignment is a candidate, not
proof of which branch runs. Raw dialogue is never included in the output.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

from extract import entries, parts, scan

ROLES = {"主人公":"lead", "ヒロイン":"heroine", "友人":"friend", "仲間0":"ally0",
         "仲間1":"ally1", "宿敵":"rival", "上官":"superior", "達成条件":"objective",
         "<ファン>":"fan", "<逆恨み>":"grudge-holder", "<憲兵>":"MP",
         "名誉の目標":"paragon", "復讐すべき敵":"nemesis",
         "<遺品の手紙のあて先>":"letter-recipient",
         "探し物":"search-target", "<同志>":"comrade", "<協力者>":"helper",
         "手がかりの場所":"clue-location", "<トラブルメーカー>":"troublemaker", "母親":"mother",
         "裏切り者":"traitor", **{f"整備兵{i}":f"mechanic{i}" for i in range(4)}}
ITEMS = json.loads(Path("work/glossary/terms.json").read_bytes())["items"]
TIME = re.compile(r'\$event\s*\[\s*"(\w+)"\s*\]\s*\.time_limit')
VARIABLE = re.compile(r'(\w+)\s*=\s*([^;]+);')
BIND = re.compile(r'set_txtchg\s*\(\s*"(%\d{3}[A-Za-z])"\s*,\s*(.*?)\s*\)\s*;')
CALL = re.compile(r'(demo|talk_sc)\s*\(\s*"(\d+)"\s*,\s*"(\d+)"(?:\s*,\s*([^,)]+))?')
ROLE = re.compile(r'\$(chr|cau)\s*\[\s*"([^"]+)"\s*\]\s*\.(name|param)')


def resolve(expr, variables, limits):
    expr = expr.strip()
    if expr in variables:
        return variables[expr]
    if re.fullmatch(r'\$real_place\s*\[\s*\w+\s*\]',expr):
        return "location"
    timer = TIME.fullmatch(expr)
    if timer:
        return limits.get(timer[1], "?")
    if expr.startswith('"') and expr.endswith('"') and expr[1:-1] in ITEMS:
        return "item:" + ITEMS[expr[1:-1]]
    role = ROLE.fullmatch(expr)
    if role:
        label = role[2]
        return ROLES.get(label, label)
    if re.fullmatch(r'character_list[23]?\s*\[\s*offset\s*\+\s*1\s*\]',expr):
        return "given-name"
    if expr in ('"上官"','"達成条件"','"母親"'):
        return ROLES[expr.strip('"')]
    if re.fullmatch(r'\w+',expr):
        return '?' + expr
    return '?'


def calls(data):
    sections = [data[start:end].decode("cp932","replace") for start,end in parts(data)]
    limits = {}
    for section in sections:
        for owner,body in re.findall(r"(?ms)^[ \t]*EventData\s+(\w+)\s*\{([^}]*)\}",section):
            value = re.search(r"(?m)^[ \t]*timeLimit\s+(\d+)\s*,",body)
            if value:
                limits[owner] = value[1]+"min"
    for section in sections:
        variables, bindings = {}, {}
        event = None
        for num,line in enumerate(section.splitlines(),1):
            line = line.strip()
            if not line or line.startswith(("#","//","/*",";")):
                continue
            decl = re.match(r"SceneEvent\s+(\w+)",line)
            if decl:
                event = decl[1]
                variables, bindings = {}, {}
                continue
            if not event:
                continue
            m = VARIABLE.match(line)
            if m:
                variables[m[1]] = resolve(m[2],variables,limits)
            m = BIND.match(line)
            if m:
                bindings[m[1]] = resolve(m[2],variables,limits)
            m = CALL.match(line)
            if m:
                speaker = resolve(m[4],variables,limits) if m[4] and m[1]=="talk_sc" else "-"
                yield (int(m[2]),int(m[3])), event, num, speaker, bindings.copy()


def trace(catalog, source):
    entry = catalog[source]
    if not entry.name.endswith("_TXT.BIN"):
        raise ValueError("Expected a scenario text member")
    partner = entry.name.replace("_TXT.BIN",".BIN")
    matches = [e for e in catalog if e.name == partner]
    if len(matches)!=1:
        raise ValueError((source,partner,"No unique event file"))
    logic = matches[0]
    by_cue = defaultdict(list)
    for key,*info in calls(logic.path.read_bytes()):
        by_cue[key].append(info)
    tokens = defaultdict(dict)
    for row in scan(entry,entry.path.read_bytes()):
        if row["kind"]!="dialogue" or not row["cue"]:
            continue
        key = (row["section"]+1,int(row["cue"].rstrip(": ")))
        tokens[key].update(dict.fromkeys(re.findall(r"%\d{3}[A-Za-z]",row["jp"])))
    for key,used in tokens.items():
        for event,num,speaker,bindings in by_cue[key] or [("?",0,"?",{})]:
            yield key, event, num, speaker, {t:bindings.get(t,"?") for t in used}


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",nargs="+",type=int,help="Scenario text member IDs")
    parser.add_argument("--tokens",action="store_true",help="Only cues with placeholders")
    opt=parser.parse_args()
    catalog=entries()
    for source in opt.source:
        for (section,cue),event,num,speaker,tokens in trace(catalog,source):
            if opt.tokens and not tokens:
                continue
            print(f"{source} {section:03}/{cue:03} {event}:{num} speaker={speaker}",
                  *(f"{k}={v}" for k,v in tokens.items()))
