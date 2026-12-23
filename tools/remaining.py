"""Count the Japanese still on the built disc outside the scenario script.

Groups are chosen by file and field, so counts are candidates for translation.
Render paths are not traced here. --write saves the strings to work/source only.
"""
import argparse
from collections import defaultdict
import json
import re
from build import TARGET
from disc import Disc, EXE, SOURCE
from extract import scan, scan_exe

REAL = re.compile(r"[\u3041-\u3096\u30a1-\u30fa\u4e00-\u9fff]")
QUOTED = re.compile(r'"([^"]*)"')
CALL = re.compile(r'\b(select[234]?|comm_select2?|act_select|yes_no|title|caption|mess)\s*\(((?:[^()"]|"[^"]*"|\([^()]*\))*)\)')
COMMAND = re.compile(r"(bustup|face|npc|goto|hide|stop|voice|destiny|wait|blackfade\w*)\b|[!:♪]")
DEBUG = re.compile(r"Error|gpoSysRe|GetLocator|getTerminal|getArea|MoveArea|SetDestination|Warning|IM実行|デバッグ|オブジェ|%s\s*[:(=]|\[%s\]|フラグ|存在しない|数値|引数|->|<<>>")


def plain(s):
    """True for text made of ASCII, kana, symbols and common kanji only."""
    raw = [c.encode("cp932","replace") for c in s if not c.isascii()]
    return all(len(b)==2 and (0x81<=b[0]<=0x84 or 0x88<=b[0]<=0x97) for b in raw)


def exe_rows(name,data):
    rows = [r for r in scan_exe(name,data)
            if r["kind"]=="exe" and r["offset"]%4==0 and REAL.search(r["jp"]) and plain(r["jp"])
            and (len(r["jp"])>3 or not any(c.isascii() for c in r["jp"]))]
    # Real strings sit in tables. Isolated hits are usually code or numbers.
    for i,r in enumerate(rows):
        gaps = [abs(r["offset"]-rows[j]["offset"]) for j in (i-1,i+1) if 0<=j<len(rows)]
        if gaps and min(gaps)<200:
            yield r


def layout_group(name):
    if re.fullmatch(r"BMSG\w+\.DBX",name):
        return "battle lines"
    if name=="TESTMSG.DBX":
        return "battle test file"
    if re.fullmatch(r"(SMSG|BAMSG|BEMSG)DB1\.DBX",name):
        return "battle briefings and notices"
    if name.endswith("_SIGN.DBX"):
        return "map signs"
    if name not in ("TEXTTEST.DBX","TEST.DBX","COMMAND.DBX"):
        return "menu layouts"


def collect(d):
    out = defaultdict(list)
    def add(group,name,s):
        if REAL.search(s):
            out[group].append((name,s))
    for name in EXE:
        for r in exe_rows(name,d.read(name)):
            add("code: debug or flags" if DEBUG.search(r["jp"]) else "code: labels and messages",name,r["jp"])
    for e in d.entries:
        n = e.name
        if n.endswith(".DBX"):
            for r in scan(e,d.asset(e)):
                m = re.match(r"(text|strdata)\s+(.*)",r["jp"])
                if r["kind"]=="layout" and m:
                    group = "battle names" if m[1]=="strdata" else layout_group(n)
                    if group:
                        add(group,n,m[2])
        elif n.endswith(".AQA"):
            text = re.sub(r"#[^\n]*","",d.asset(e).decode("cp932","replace"))
            group = {"ITEMDATA.AQA":"item names and descriptions","HELP.AQA":"help text",
                     "HANGARHELP.AQA":"help text","ATTRIBUTE.AQA":"personality traits"}.get(n)
            if group:
                for s in QUOTED.findall(text):
                    add(group,n,s)
            elif not n.startswith("DBG"):
                for m in CALL.finditer(text):
                    for s in QUOTED.findall(m[2]):
                        add("event choices and titles",n,s)
        elif n=="CALLNAME.BIN":
            for r in scan(e,d.asset(e)):
                add("forms of address",n,r["jp"])
        elif n.endswith((".TXT",".SUFF")):
            for r in scan(e,d.asset(e)):
                if r["kind"]=="sequence":
                    add("cutscenes",n,r["jp"])
                elif r["kind"] in ("demo","script_check") and not COMMAND.match(r["jp"]):
                    group = ("staff roll" if n=="STAFFROLL.TXT" else
                             "end-of-run terminal" if re.match(r"(OVER|BOOT)\d?\.TXT",n) else "cutscenes")
                    add(group,n,r["jp"])
    return out


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--iso")
    p.add_argument("--write",action="store_true")
    a = p.parse_args()
    d = Disc(a.iso or TARGET)
    found = collect(d)
    d.close()
    print("group | rows | unique | characters | files")
    for group,rows in sorted(found.items()):
        unique = {s for _,s in rows}
        print(group,"|",len(rows),"|",len(unique),"|",sum(map(len,unique)),"|",len({n for n,_ in rows}))
    if a.write:
        (SOURCE/"remaining.json").write_text(json.dumps(found,ensure_ascii=False,indent=1),encoding="utf8")
