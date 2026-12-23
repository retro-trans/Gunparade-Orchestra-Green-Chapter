"""Patch event UI literals without changing the character or skill lookups."""
import hashlib
import re
from collections import Counter
from build import load
from cast_names import glossary
from inventory import safe
from remaining import CALL, QUOTED, REAL
from vwf import measure

SCRIPTS = (11253,11282,11283,11284,11288,11292,11296,11298,11302,11305,
           11309,11339,11371,11395,11419,11446,11479,11507,11534,11563,
           11589,11615,11669,11696,11719,11744,11770,11802,11831,11854,
           11879,11911,11936,11938,11940,11942,11943,11945,11947,11974,
           11976,11978,11980,11982,11984,11986)
DIGEST = "d7f6a3b7effe7bb21d66075b13b6d6a8689dc8c40228d740bf0812c83084aa5a"
KEYS = set(range(394,402))


def support(i, text, keys, en):
    """Follow exact-string branches and additional prompts assembled outside calls."""
    if i in (11253,11770):
        for n in (range(4,17) if i==11253 else (344,345)):
            start = r'(\$select_str\s*==\s*")' if i==11253 else r'(case\s+")'
            text,count = re.subn(start+re.escape(keys[n])+r'(")',lambda m:m[1]+en[str(n)]+m[2],text)
            if count!=1 or text.count('"'+en[str(n)]+'"')!=2:
                raise ValueError(f"Choice branch {i}:{n}")
    if 11309<=i<=11911:
        if i==11770:
            text = re.sub(r'(mess00\s*=\s*)"[^"]+"',r'\1"First Impression of Scipio"',text)
            text = re.sub(r'(mess01\s*=\s*)"[^"]+"',r'\1"How does Scipio strike you?"',text)
        else:
            # Each GT script belongs to one character, identified in its header.
            # The menu does not run the dialogue name substitution routine.
            actor = glossary()[re.search(r"(?m)^# ([^\s]+)　",text[:100])[1]]
            for key,label in (("mess00",f'"{actor}"'),("mess01",'"What\'s your first impression?"')):
                text,count = re.subn(r'('+key+r'\s*=\s*)cast2\s*\+\s*"[^"]+"',
                                     lambda m:m[1]+label,text)
                if count!=1:
                    raise ValueError(f"First impression {i} {key}")
    if i==11446:
        text,count = re.subn(r'(str\s*=\s*)"[^"]+"( \+ \$chr\[ namae \]\.first_name \+ )"[^"]+"',
                             r'\1"Oh, you mean "\2"?"',text)
        if count!=1:
            raise ValueError("Expected the variable name choice")
    if i in (11938,11940):
        def skills(m):
            label = "Military Music" if i==11938 else "Melee"
            return f'"{label} Lv. {m[1]}\\nChoose members."'
        text,n = re.subn(r'"[^"\n]*ＬＶ ([☆★]{3})\\n[^"\n]+"',skills,text)
        if n!=4:
            raise ValueError(f"Skill prompt {i}")
        for k,num in enumerate("１２３４",1):
            text=text.replace(f'"残り{num}人です。"',f'" {k} left."')
        text=re.sub(r'(skill_str\[ i \]\s*=\s*)"[^"]+"',
                    lambda m:m[1]+('"Hospitalized."' if '入院' in m[0] else '"Suspended."'),text)
    if i==11938:
        # Sort labels are compared again when the winner is announced.
        text=text.replace('"以上の５人でよろしいですか？"','"'+en["411"]+'"')
        for n in (403,404,405,406,407):
            text=text.replace('"'+keys[n]+'"','"'+en[str(n)]+'"')
        text=text.replace('"人目"', '"."').replace('"を選曲"','" selected"')
        for jp,label in zip(("３２１１小隊","エリート小隊","ライバル小隊"),
                            ("Platoon 3211","Elite Platoon","Rival Platoon")):
            text=text.replace('"'+jp+'"','"'+label+'"')
    return text


def members(read,widths):
    raw={i:read(i) for i in SCRIPTS}
    if hashlib.sha256(b"".join(raw.values())).hexdigest()!=DIGEST:
        raise ValueError("Unexpected event menu inputs")
    en=load("event_choices")
    if set(en)!=set(map(str,set(range(439))-KEYS)):
        raise ValueError("Incomplete choice table")
    for n,s in en.items():
        if not safe(s) or len(s)>34 or measure(s,widths)>320:
            raise ValueError(f"Bad choice {n}: {s}")
    result={}
    ids={}
    counts=Counter()
    for i,data in raw.items():
        text=data.decode("cp932")
        # Mask comments, retaining exact character offsets for the edits.
        clean=re.sub(r"#[^\n]*",lambda m:" "*len(m[0]),text)
        edits=[]
        for m in CALL.finditer(clean):
            for q in QUOTED.finditer(m[2]):
                s=q[1]
                if not REAL.search(s):
                    continue
                n=ids.setdefault(s,len(ids))
                if m[2][:q.start()].rstrip().endswith("["):
                    if n not in KEYS or m[1]!="select4":
                        raise ValueError(f"Unexpected selector {i}")
                    counts["key"]+=1
                    continue
                edits.append((m.start(2)+q.start(1),m.start(2)+q.end(1),en[str(n)]))
        counts["text"]+=len(edits)
        for a,b,s in reversed(edits):
            text=text[:a]+s+text[b:]
        text=support(i,text,list(ids),en)
        result[i]=text.encode("cp932")
        if len(result[i])>65536:
            raise ValueError(f"Event crossed a block: {i}")
    if len(ids)!=439 or counts["key"]!=16:
        raise ValueError(counts)
    print("Event choices",dict(counts),"in",len(result),"scripts")
    return result


if __name__=="__main__":
    from extract import entries
    from vwf import atlas
    catalog=entries()
    result=members(lambda i:catalog[i].path.read_bytes(),atlas(catalog[10115].path.read_bytes())[1])
    for i in (11253,11284,11309,11770,11938,11940,11986):
        print(i,len(result[i]),[m[0][:80] for m in CALL.finditer(result[i].decode("cp932"))][:2])
