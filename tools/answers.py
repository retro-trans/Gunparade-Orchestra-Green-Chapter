"""Read and replace the CS094–096 answers used in dialogue substitutions."""
import hashlib
import json
from pathlib import Path
from event_titles import REF, sections


MEMBER = 11145
BLOCKS = {
    270829: "868007a9c99bd972f11b99ee988364941108b6c92db1e9b6e4eabcf913509349",
    272964: "25e6d814d4167c9ca5ba0a9a05893f21af1572e8ca824e888ad18a27da146bbc",
    273861: "6c74c5e4dfd30b8a4c7e9393f989a4bc62e9beea97df341455216adfefe7138e",
}
# Token, section, glossary, first string, end (exclusive), setter.
TABLES = {
    "094C": (270829,"friendship",271105,271230,271628),
    "094B": (273861,"preferences",274186,274748,274982),
}
SEP = b"\0Z\1\0\0"
YOU = 273539


def values(data,token):
    if token=="094A":
        return [data[YOU:YOU+6].decode("cp932")]
    _,_,p,q,_=TABLES[token]
    if data[q-1]!=0 or data[p-4:p]!=SEP[1:]:
        raise ValueError("Malformed answer table")
    return [x.decode("cp932") for x in data[p:q-1].split(SEP)]


def translated(data):
    ends=dict(sections(data))
    for start,digest in BLOCKS.items():
        if hashlib.sha256(data[start:ends[start]]).hexdigest()!=digest:
            raise ValueError("Unexpected answer script")
    result=bytearray(data)
    glossary=json.loads(Path("work/glossary/terms.json").read_bytes())
    # CS094 refers back to this literal by offset. Its only use ends
    # a dialogue row, so preserve the terminator with trailing blanks.
    if data[YOU:YOU+7]!="あなた\0".encode("cp932"):
        raise ValueError("Unexpected listener pronoun")
    result[YOU:YOU+6]=b"you   "
    for token,(start,key,p,q,setter) in TABLES.items():
        labels=glossary[key]
        source=values(data,token)
        if source!=list(labels) or not data.startswith(b"%"+token.encode()+b"\0",setter):
            raise ValueError("Unexpected answer order or token")
        # CP932 characters inside the arrays can resemble references.
        # Only inspect the executable bytes before and after the values.
        for code in (data[start:p],data[q:ends[start]]):
            if any(p<=start+int.from_bytes(m[1],"little")<q for m in REF.finditer(code)):
                raise ValueError("Shared answer value")
        if any(not s or not s.isprintable() or s.strip()!=s or "%" in s for s in labels.values()):
            raise ValueError("Invalid answer")
        packed=SEP.join(labels[jp].encode("ascii") for jp in source)+b"\0"
        if len(packed)!=q-p:
            raise ValueError("Answer array changed size")
        result[p:q]=packed
    return bytes(result)


if __name__=="__main__":
    from extract import entries
    from pack import encode
    from vwf import atlas,measure
    source=entries()
    widths=atlas(source[10115].path.read_bytes())[1]
    entry=source[MEMBER]
    result=translated(entry.path.read_bytes())
    print(MEMBER,len(result),len(encode(entry,result)))
    for token in ("094A",*TABLES):
        for i,label in enumerate(values(result,token)):
            print(token,i,repr(label),measure(label,widths))
