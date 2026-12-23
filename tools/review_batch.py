"""Pair an ordinal-indexed English draft with the original local scenario rows."""
import argparse
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

from build import EN
from extract import SUBSTITUTION, TOKEN, entries
from slice_text import batch
from strip_jp import validate
import vwf
from vwf import atlas


def measure(text, widths):
    """Width in pixels. A full-width percent sign takes a whole 24-pixel cell."""
    return vwf.measure(text.replace("％",""),widths)+24*text.count("％")


# Each row identifies the speaker token and the two matching voice variants.
ANIMALS = {key:(token,actor) for token,cat,penguin in
           json.loads(Path("work/ui/animal_speakers.json").read_bytes())
           for key,actor in ((cat,25),(penguin,17))}


@lru_cache(maxsize=3)
def conversation_labels(topic_key):
    from substitutions import awkward_topics, conversation_tables, replacements, TOPIC
    catalog=entries()
    script=catalog[11145].path.read_bytes()
    words=awkward_topics(script)
    # CS034 uses the same des_tbl and val_tbl as CS033.
    if (script[251937:251948]!=b"CS_034_001\0" or
            script[251953:253395]!=script[259486:260928] or
            script[253715:253741]!=b"%905A"+script[261233:261254]):
        raise ValueError("Unexpected CS034 topic arrays")
    if topic_key=="%908A":
        if (script[28444:28455]!=b"CS_035_001\0" or script[30737:30743]!=b"%908B\0" or
                script[30786:30792]!=b"%908C\0" or script[30837:30859]!=
                b"%908A\0\x16\0\1\0\0\x14\0\1\0\0w\x80\0\0\xe8\x08" or
                script[30701:30707]!=b"wadai\0"):
            raise ValueError("Unexpected CS035 conversation bindings")
        words=conversation_tables(script,28421)
        phrases={m[1].decode("cp932") for m in re.finditer(
            rb"Z\x01\0\0([^\0]+)\0",script[43997:45504])}
        if (len(phrases)!=20 or script[43997:44003]!=b"%009A\0" or
                script[45504:45510]!=b"%009C\0" or script[45541:45547]!=b"%009B\0"):
            raise ValueError("Unexpected CS035 topic change")
        # Bound phrases by their mapped form. The original CP932 suffixes can
        # exceed the window if the runtime lookup does not fire.
        mapped={jp:en for jp,k,en in replacements(catalog) if k==TOPIC}
        if {mapped[s] for s in phrases}!={mapped[s] for s in words}:
            raise ValueError("Inconsistent topic change translations")
    pairs={jp:en for jp,k,en in replacements(catalog) if k==TOPIC and jp in words}
    if pairs.keys()!=words or len(words)!=20:
        raise ValueError("Incomplete conversation topics")
    return pairs


def short_name_width(tokens,widths,cast):
    from substitutions import SHORT_NAME, TOKENS
    if any(TOKENS[t]!=SHORT_NAME for t in tokens):
        raise ValueError("Missing short name lookup")
    names=json.loads(Path("work/glossary/terms.json").read_bytes())["short_dialogue_names"]
    return max(measure(names[c["jp"]],widths) if c["jp"] in names else len(c["jp"])*24 for c in cast)


# CS116 skill result rows: level arrow, learned skill, level arrow.
LEVEL_UP = ("11084:003a1f","11084:003a86","11084:003aad")


# Provisional ("/* 仮") hint scripts 11949–11969. Their Japanese lines run up to about
# 40 full-width characters (960 px), so this text is not shown in the 552 px dialogue box.
PROVISIONAL_HINTS = range(11949,11970)

def fit_limits(key):
    """Return the (pixel, character) limits for one display row."""
    if int(key.split(":")[0]) in PROVISIONAL_HINTS:
        return 960, 80
    return 552, 46

def line_width(key, text, widths, cast):
    """Estimate substitutions. Two speaker variants are explicitly nonhuman."""
    def name_px(c):
        return max(measure(c["en"],widths),len(c["jp"])*24)
    longest = max(map(name_px,cast))
    speaker = ANIMALS.get(key)
    tokens = SUBSTITUTION.findall(text)
    literal = SUBSTITUTION.sub("",text.strip("<>").replace("▽",""))
    incomplete={"11075:000e80":"%204","11076:000dba":"%205"}.get(key)
    if incomplete:
        if literal.count(incomplete)!=1 or tokens:
            raise ValueError("Unexpected incomplete name code")
        bound=360 if incomplete=="%205" else longest
        return measure(literal.replace(incomplete,""),widths)+max(measure(incomplete,widths),bound)
    if "\t" in literal:
        # The only internal tab in dialogue separates a reply and a laugh.
        # The stock fallback uses the default ASCII advance for code 8 or 9.
        if key!="11043:002e40" or tokens or literal.count("\t")!=1:
            raise ValueError("Unexpected dialogue tab")
        return measure(literal.replace("\t",""),widths)+12
    literal,icons = re.subn(r"[♪★→]","",literal)
    if key.startswith(("11076:","11077:","11079:")) and tokens:
        from item_labels import TOKENS,labels
        if any(t in TOKENS for t in tokens):
            item=max(measure(s,widths) for s in labels().values())
            return measure(literal,widths)+icons*24+sum(
                item if t in TOKENS else name_px(cast[speaker[1]])
                if speaker and t==speaker[0] else longest for t in tokens)
    if key in ("11139:000041","11141:000041") and tokens==["%950A","%950B","%950C"]:
        # CS901 system notice "<%950A's %950B %950C>": B is likely a relationship stat
        # and C a rise/fall word, not names. Budget both at 120 px pending a runtime check.
        return measure(literal,widths)+icons*24+longest+240
    if (key.startswith("11120:") and len(tokens)>=3 and
            set(tokens)<={f"%018{c}" for c in "BCDEFGHI"}):
        # CS152 tutorial: the source lists 3-4 unit members per row. Budget each name at
        # the original four full-width characters; long English names may still overflow.
        return measure(literal,widths)+icons*24+96*len(tokens)
    if key=="11939:00043f" and tokens==["%002C","%002D","%002E"]:
        # Karaoke contest result "<%002C位、%002D、%002E点>": C is a rank and E a score.
        # Stress two and four full-width digits; D is budgeted as the longest name.
        return measure(literal,widths)+icons*24+48+longest+96
    if key.startswith(("11104:","11106:")) and tokens and ((set(tokens)<={"%138C","%138D"} and literal.startswith("No. ")) or
            (tokens==["%138A"] and "Round" in literal)):
        # CS136/CS138 King's Game: round and lot numbers. Stress two full-width digits.
        return measure(literal,widths)+icons*24+48*len(tokens)
    if key.startswith(("11069:","11070:","11071:")):
        # CS101–103 bind these to kingaku. Stress ten full-width digits.
        amounts={"%198A","%199A","%092A","%093A"}
        if tokens in (["%093B","%093A"],["%093B"]):
            actor=short_name_width(tokens[:1],widths,cast)
            return measure(literal,widths)+icons*24+actor+240*(len(tokens)-1)
        if amounts.intersection(tokens):
            return measure(literal,widths)+icons*24+sum(
                240 if t in amounts else longest for t in tokens)
    if key.startswith(("11061:","11062:","11063:","11064:","11278:","11279:","11280:","11281:")):
        # 11278–11281 repeat the CS10x survey scripts and read the same answer table.
        if tokens in (["%094D","%094A"],["%094D","%094E"]):
            # The respondent and the other person have distinct names.
            return measure(literal,widths)+icons*24+sum(sorted(len(c["jp"])*24 for c in cast)[-2:])
        if tokens in (["%094D","%094B"],["%094C"]):
            import answers
            data=answers.translated(entries()[answers.MEMBER].path.read_bytes())
            size=max(measure(s,widths) for s in answers.values(data,tokens[-1][1:]))
            return measure(literal,widths)+icons*24+size+longest*(len(tokens)-1)
    # CS089 and CS090 use the same result text. Either participant can
    # win. The animal cue does not guarantee which name was set first.
    if key.startswith(("11057:", "11058:")) and tokens in (
            ["%090A", "%090B"], ["%090E", "%090D"]):
        return measure(literal,widths)+icons*24+sum(sorted(len(c["jp"])*24 for c in cast)[-2:])
    # CS090 wagers may be a person or an item. Reserve the full catalog
    # maximum (15 cells), including unused entries. CS089 has spare copy.
    if key.startswith(("11057:", "11058:")) and tokens==["%090C"]:
        return measure(literal,widths)+icons*24+360
    if key.startswith("11058:") and tokens and tokens[-1] in ("%185K","%185L"):
        # Both scripts bind %185B, while the four animal lines use %185A.
        # Check the intended speaker and the literal unexpanded token.
        animal={"11058:00102a":25,"11058:001075":17,
                "11058:0020c3":25,"11058:00210e":17}
        actor=0
        if len(tokens)>1:
            if tokens[:-1]!=["%185A"]:
                raise ValueError(key)
            actor=max(name_px(cast[animal[key]]),measure("%185A",widths))
        return measure(literal,widths)+icons*24+actor+360
    if key.startswith("11037:") and tokens==["%375A"]:
        from request_menu import labels
        menu=labels()
        return measure(literal,widths)+icons*24+max(
            max(len(jp)*24,measure(en,widths)) for jp,en in list(menu.items())[2:])
    if key=="11018:000fa5" and tokens==["%326B","%326C"]:
        # CS050 level and skillevel at 543366 and 544053. Allow three
        # full-width digits per value, plus the original arrow.
        return measure(literal,widths)+(icons+6)*24
    if (key,tokens) in ((LEVEL_UP[0],["%326B","%326C"]),(LEVEL_UP[2],["%326C","%326D"])):
        # CS116 repeats the CS050 level message: two levels of up to three digits.
        return measure(literal,widths)+(icons+6)*24
    if key==LEVEL_UP[1] and tokens==["%326A","%326B"]:
        # %326B is a skill label. CS105 stores those at a 14-byte stride, so
        # at most six full-width cells. %326A may be a skill or a person, so
        # reserve the longest name. Unverified in game; see review 927-936.
        return measure(literal,widths)+icons*24+longest+6*24
    if key=="11019:0000e6" and tokens==["%327A","%327B"]:
        # CS051 selects one of 400, 300 and 200 for its data variable.
        return measure(literal,widths)+longest+3*24
    if key=="11026:0000ba" and tokens==["%371B","%371C","%371D"]:
        # CS058 uses the selected person's opinion of the active character.
        # All three Japanese parameter labels occupy two full-width glyphs.
        pair = sorted(len(c["jp"])*24 for c in cast)[-2:]
        return measure(literal,widths)+sum(pair)+48
    if key=="11027:0000b4" and tokens==["%372B","%372C"]:
        # Stamina, morale, Willpower and Charm. Allow English equivalents too.
        return measure(literal,widths)+longest+max(48,measure("Willpower",widths))
    if "11012:001873"<=key<="11012:00332d" and tokens==["%003A","%003B","%003C"]:
        # Month and day each have up to two digits. Budget for full-width
        # digits and either the original weekday or two ASCII letters.
        return measure(literal,widths)+icons*24+5*24
    if key.startswith("10996:") and tokens in (["%140B"],["%140D","%140E"],["%028A"]):
        from substitutions import lessons, MORNING, LESSON
        subjects = json.loads(Path("work/glossary/terms.json").read_bytes())["subjects"]
        labels = lessons(entries()[11145].path.read_bytes(),subjects)
        kind = MORNING if tokens==["%028A"] else LESSON
        size = max(max(len(jp)*24,measure(en,widths)) for jp,k,en in labels if k==kind)
        return measure(literal,widths)+size+24*("%140D" in tokens)
    if (("11008:000dec"<=key<="11008:001aaf" and tokens==["%310A"]) or
            ("11013:000a60"<=key<="11013:001692" and tokens==["%316A"])):
        from substitutions import date_venues,outing_venues
        venues = date_venues if tokens==["%310A"] else outing_venues
        labels = json.loads(Path("work/glossary/terms.json").read_bytes())["locations"]
        return measure(literal,widths)+icons*24+max(max(len(jp)*24,measure(en,widths))
            for jp,_,en in venues(entries()[11145].path.read_bytes(),labels))
    if key=="11000:00294e" and tokens==["%032A"]:
        from substitutions import dining
        labels = json.loads(Path("work/glossary/terms.json").read_bytes())["locations"]
        return measure(literal,widths)+icons*24+max(max(len(jp)*24,measure(en,widths))
            for jp,_,en in dining(entries()[11143].path.read_bytes(),labels))
    if key.startswith(("10997:","10998:")) and tokens==["%146A"]:
        from substitutions import meals
        labels = json.loads(Path("work/glossary/terms.json").read_bytes())["meals"]
        return measure(literal,widths)+icons*24+max(max(len(jp)*24,measure(en,widths))
            for jp,_,en in meals(entries()[11145].path.read_bytes(),labels))
    if tokens==["%023Z"]:
        from substitutions import meeting_places
        labels = json.loads(Path("work/glossary/terms.json").read_bytes())["locations"]
        places = meeting_places(entries()[11145].path.read_bytes())
        return measure(literal,widths)+icons*24+max(
            max(len(jp)*24,measure(labels[jp],widths)) for jp in places)
    # Include unused item records in the estimate until the caller is known.
    items = {"10983":{"%075A"}, "10986":{"%131A","%132A","%141A"}, "10987":{"%142A"},
             "11026":{"%371A"},"11027":{"%372A"},"11028":{"%373A"}}
    if len(tokens)==1 and tokens[0] in items.get(key.split(":")[0],()):
        return measure(literal,widths)+icons*24+360
    message_topic={"11001":"%903A","11002":"%905A","11003":"%908A",
                   "11010":"%914A"}.get(key.split(":")[0])
    if message_topic=="%908A" and any(t in ("%009A","%009C") for t in tokens):
        topic=max(measure(en,widths) for en in conversation_labels(message_topic).values())
        if key=="11003:003f4c": # Dedicated Scipio voice 204
            speaker=("%009B",25)
        actor=name_px(cast[speaker[1]]) if speaker and speaker[0]=="%009B" else longest
        return measure(literal,widths)+icons*24+sum(
            topic if t in ("%009A","%009C") else actor for t in tokens)
    if message_topic in tokens:
        topic=max(max(len(jp)*24,measure(en,widths))
                  for jp,en in conversation_labels(message_topic).items())
        return measure(literal,widths)+icons*24+sum(topic if t==message_topic else longest for t in tokens)
    if key.startswith("10969:") and tokens:
        from topics import widths as topic_widths
        topics,speakers=topic_widths(True)
        def expansion(token):
            if token in topics:
                return topics[token]
            if token not in ("%008C","%009B") or key not in speakers:
                return longest
            actor=speakers[key]
            return longest if actor is None else len(cast[actor]["jp"])*24
        return measure(literal,widths)+icons*24+sum(map(expansion,tokens))
    # CS092 thanks. Both participants are named, at 180024 and 180073.
    # Voice 13 or 14 is one of them even if the speaker order changes.
    if key in ("11060:002711","11060:002754") and tokens==["%055A","%055B"]:
        return measure(literal,widths)+icons*24+longest+max(name_px(cast[i]) for i in (17,25))
    # The rescued hostage runs to the rescuer. The ceremony guest elbows
    # the yawning honoree. In Sc2_4FC1 the accuser smears the lead.
    # These cues require two distinct actors.
    # In CS_009_001 the active actor startles the other participant.
    pairs={"10394:00096c":["%001B","%001A"],"10643:000272":["%023B","%023A"],
           "10696:001116":["%001B","%001A"],"10977:000869":["%048A","%048B"],
           "10984:000057":["%071A","%071B"],"10984:000c3c":["%071A","%071B"],
           "11001:00113a":["%071A","%071B"],"11002:0018b1":["%071A","%071B"],
           "11002:006dd6":["%071A","%071B"]}
    # Two partners. The CS056 caller sets A only, with no call to
    # cue 001_003 found. Budget for both names even if B is literal.
    pairs["11024:002071"] = ["%910A","%910B"]
    # Spare CS056 lines with no literal key in the script. Distinct partners.
    for k in ("11024:007f35","11024:007f9b"):
        pairs[k] = ["%040A","%040B"]
    if pairs.get(key)==tokens:
        return measure(literal,widths)+icons*24+sum(sorted(map(name_px,cast))[-2:])
    # Sc2_4CB4 binds the friend and two allies. CS_007_001 picks the
    # speaker's least friendly contact. Both use original in-message names.
    # Recheck these estimates if the cast display moves into dialogue.
    original={"10673:000823":["%001D","%001E","%001F"],
              "10975:00117c":["%044B","%044A"],
              "11004:005994":["%072A","%072B"], # CS_036_006 act and pas
              "11007:00354b":["%037A","%037B"], # CS_039_003 at 189807, 189856
              "11007:0035db":["%043A","%043B"], # CS_039_004 at 190084, 190133
              "11010:0057a0":["%915A","%915B"], # CS_042_006 at 203690, 203739
              "11010:0076e3":["%105A","%105B"], # CS_042_008 at 204553, 204602
              "11010:008a9e":["%106A","%106B"], # CS_042_009 at 205218, 205267
              "11068:003852":["%915A","%915B"], # CS_100_002 at 207723, 207772
              "11068:0057bf":["%105A","%105B"], # CS_100_004 at 208193, 208242
              "11068:006b78":["%106A","%106B"], # CS_100_005 at 208474, 208523
              "11011:003c5f":["%912A","%912B"], # CS_043_003, reused in 007
              "11011:003ce4":["%913A","%913B"], # CS_043_004, reused in 008
              "11011:005897":["%912A","%912B"],
              "11011:00591c":["%913A","%913B"],
              # CS061 sets B to pas and A to act. The voice belongs to
              # pas2 here, so B cannot be bounded by the animal's name.
              "11029:00b01a":["%383B","%383A"],
              "11029:00b067":["%383B","%383A"],
              "11029:00e7d4":["%384B","%384A"],
              "11029:00e815":["%384B","%384A"],
              # CS062 thanks. No local setters found. Allow two distinct
              # original names even if these render as literal codes.
              "11030:00366a":["%055A","%055B"],
              "11030:0036ad":["%055A","%055B"],
              "11032:00320c":["%055A","%055B"],
              "11032:00324f":["%055A","%055B"],
              "11033:00172e":["%035A","%035B"],
              "11038:000319":["%019A","%019B"], # CS_070_001 at 181865, 181921
              "11040:000053":["%035A","%035B"], # CS_072_001 at 216996, 217052
              "11040:0000b5":["%035A","%035B"], # CS_072_002 reuses keys 105, 161
              "11041:000f27":["%039A","%039B"], # CS_073_002 at 216241, 216290
              "11041:003270":["%040A","%040B"], # Two partners. No local setter for 005.
              "11043:000fbc":["%119B","%119C"], # CS_075_001 active actor and rumor target
              # CS079 uses act and pas at offsets 88 and 229, then
              # reuses the same bindings in cues 010 through 012.
              "11047:0022e0":["%035A","%035B"],
              "11047:00531e":["%035A","%035B"],
              "11047:002c73":["%039A","%039B"],
              "11047:005cb1":["%039A","%039B"],
              # CS056 sections 3-7, 10-11 and 13. Sections 12 and 14
              # duplicate other messages despite different script setters.
              "11024:003dbc":["%912A","%912B"],
              "11024:003e41":["%913A","%913B"],
              "11024:003e9f":["%035A","%035B"],
              "11024:003f01":["%038A","%038B"],
              "11024:005b23":["%912A","%912B"],
              "11024:005ba8":["%913A","%913B"],
              "11024:005c23":["%913A","%913B"],
              "11024:005c81":["%038A","%038B"],
              "11024:005ce1":["%038A","%038B"]}
    warning={"11054:000c7b":["%163A","%163B"],"11055:000c7d":["%164A","%164B"]}
    if warning.get(key)==tokens:
        actor=short_name_width(tokens,widths,cast)
        return measure(literal,widths)+icons*24+2*actor
    if key.startswith("11032:") and any(t in ("%391A","%391B") for t in tokens):
        from gifts import limits
        actor,item=limits()
        sizes={"%391A":actor,"%391B":item}
        if speaker and speaker[0]=="%391C":
            sizes["%391C"]=name_px(cast[speaker[1]])
        return measure(literal,widths)+icons*24+sum(sizes.get(t,longest) for t in tokens)
    if key.startswith("11031:") and tokens[-2:]==["%390A","%390B"]:
        # The target of the crush is a different person (or the listener
        # pronoun). The reporting speaker is the active actor at 193681.
        if len(tokens)==2 or (speaker and tokens==["%390C","%390A","%390B"]):
            names = sorted(len(c["jp"])*24 for c in cast)
            reporter = name_px(cast[speaker[1]]) if len(tokens)==3 else 0
            return measure(literal,widths)+icons*24+sum(names[-2:])+reporter
    # CS_016_006 binds the active and passive actors' original names.
    # CS_013_005 carries the same 59 narration lines with no confirmed caller.
    # CS_036_003 binds act and pas at 251228 and 251277 in CSPCAQA.
    averted = tokens==["%037A","%037B"] and (
        "10981:007ad7"<=key<="10981:008abd" or "10984:0015bf"<=key<="10984:00273d" or
        "11004:0016e1"<=key<="11004:0026c7" or
        "11010:0010fd"<=key<="11010:0020e3" or # CS_042_002 at 202847, 202896
        # CS_043_005, 009 and 010 share the bindings at 210066, 210115.
        "11011:003d4f"<=key<="11011:004d35" or
        "11011:005987"<=key<="11011:00696d" or
        "11011:006a82"<=key<="11011:007a68" or
        "11024:003fdd"<=key<="11024:004fc1" or
        "11024:005d4e"<=key<="11024:006d32" or
        "11024:006e47"<=key<="11024:007e2b" or
        "11040:000b5b"<=key<="11040:001b41" or # CS_072_004 at 217760, 217809
        "11041:000f90"<=key<="11041:001f76" or # CS_073_003 at 216567, 216616
        "11042:0019f6"<=key<="11042:0029dc" or # CS_074_003 at 259144, 259193
        "11047:004232"<=key<="11047:00528b")   # CS_079_009 at 223735, 223784
    # CS065 sets act and pas at 219260 and 219309.
    embrace = tokens==["%038A","%038B"] and (
        "11033:001792"<=key<="11033:002052" or
        "11041:000055"<=key<="11041:000ec2" or # CS_073_001 at 215962, 216018
        "11047:002344"<=key<="11047:002c04" or # CS_079_004 at 222801, 222850
        "11047:005382"<=key<="11047:005c42")
    if original.get(key)==tokens or averted or embrace:
        names = sorted(len(c["jp"])*24 for c in cast)
        return measure(literal,widths)+icons*24+sum(names[-len(tokens):])
    return measure(literal,widths)+icons*24+sum(
        name_px(cast[speaker[1]]) if speaker is not None and tok==speaker[0] else longest
        for tok in tokens)


def prepare(number, draft, write=False, full=False):
    records = batch(number)
    path = EN / f"scene_batch{number:04}.json"
    if path.with_suffix(".en.json").exists():
        raise ValueError("Batch already exported")
    if path.exists():
        saved = json.loads(path.read_bytes())
        if [(r["id"], r["jp"]) for r in saved] != [(r["id"], r["jp"]) for r in records]:
            raise ValueError("Source changed")
        if any(r["en"] for r in saved if not r["context_only"]):
            raise ValueError("Working copy has edits")
    selected = [r for r in records if not r["context_only"]]
    if set(draft) != {r["ordinal"] for r in selected}:
        raise ValueError("Missing or extra ordinals")
    widths = atlas(entries()[10115].path.read_bytes())[1]
    cast = json.loads(Path("work/glossary/cast.json").read_bytes())["characters"]
    bad = []
    for i,r in enumerate(selected):
        n = r["ordinal"]
        source = r["jp"]
        text = draft[n]
        if r["en"]:
            raise ValueError(f"Already translated {r['id']}")
        # Program skill requirements contain two independent runs of stars.
        if (text.count("\t")!=source.count("\t") or not re.sub("[★→]","",text).isascii()
                or text.strip()!=text or not text.replace("\t","").isprintable()):
            raise ValueError((n, text))
        prefix = re.match(r"[<|]*",source)[0]
        suffix = re.search(r"[♪★▽>|]*$",source)[0]
        if len(re.findall("★+",source))>1:
            suffix = suffix.lstrip("★")
        body = source[len(prefix):len(source)-len(suffix)]
        if bool(body)!=bool(text):
            raise ValueError((n,"Empty row mismatch"))
        r["en"] = prefix+text+suffix
        if re.findall("★+",source)!=re.findall("★+",r["en"]):
            raise ValueError((n, "Changed skill stars"))
        if source.count("→")!=r["en"].count("→"):
            raise ValueError((n, "Changed arrow"))
        # Three cues put the page marker before the final punctuation.
        for end,english in (("▽)",")"),("▽。",".")):
            if source.endswith(end):
                if not text.endswith(english):
                    raise ValueError((n,"Expected punctuation after page marker"))
                r["en"] = prefix+text[:-1]+"▽"+english
        if TOKEN.findall(source)!=TOKEN.findall(r["en"]):
            raise ValueError((n,r["id"],"Control mismatch"))
        px = line_width(r["id"],r["en"],widths,cast)
        max_px,max_chars = fit_limits(r["id"])
        if full or i in (0,1,len(selected)-1) or px>max_px-32 or len(text)>max_chars:
            print(n,r["id"],px,r["en"])
        if px>max_px or len(text)>max_chars:
            bad.append(n)
    validate([r["en"] for r in selected])
    print(path, len(selected), "rows", "fit issues", bad)
    if write:
        if bad:
            raise ValueError("Check width and script cursor")
        tmp = path.with_suffix(".json.tmp")
        with tmp.open("x",encoding="utf8") as f:
            json.dump(records,f,ensure_ascii=False,indent=2)
        tmp.replace(path)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("number", type=int)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--full", action="store_true")
    args=parser.parse_args()
    draft = {}
    for line in sys.stdin.read().splitlines():
        k,_,v=line.partition(" ")
        if int(k) in draft:
            raise ValueError(k)
        draft[int(k)] = v
    prepare(args.number,draft,args.write,args.full)
