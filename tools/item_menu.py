"""Fixed-width item_select captions in the three item transfer scripts."""
import hashlib
from event_titles import REF,sections
from training_menu import glossary

MEMBER=11145
BLOCKS=(
    (280585,288824,"9e33b7f8d06a95d5fea9faacdbf59bedf11b235322ad09f4966cbbcd4081cc8d",(280754,280790)),
    (288824,297807,"349985e310fa5e7d269054faa6a47bb80841fddd6f3373d5d53c784d7799a5b8",(289056,289078,289305)),
    (297807,310433,"bd0d7c9082fd62b55e274a5afaf11c7c1e4fa28cf059959c34008818a8375a87",(298037,298061)),
)


def edits(data):
    labels=glossary()["item_menu"]
    for a,b,digest,positions in BLOCKS:
        block=data[a:b]
        if (a,b) not in sections(data) or hashlib.sha256(block).hexdigest()!=digest:
            raise ValueError(f"Unexpected item selector at {a}")
        refs=[(a+m.start(),a+int.from_bytes(m[1],"little")) for m in REF.finditer(block)]
        for p in positions:
            q=data.index(0,p,b)
            expected=[(289290,289056)] if p==289056 else []
            if data[p-4:p]!=b"Z\1\0\0" or [(s,t) for s,t in refs if p<=t<=q]!=expected:
                raise ValueError("Item selector reference changed")
            text=labels[data[p:q].decode("cp932")]
            if not text.isprintable() or "%" in text or not 0<len(text)<=q-p:
                raise ValueError((p,text,q-p))
            yield p,q,text.encode("ascii").ljust(q-p)


def translated(data):
    out=bytearray(data)
    for p,q,text in edits(data):
        out[p:q]=text
    return bytes(out)


if __name__=="__main__":
    from extract import entries
    from vwf import atlas,measure
    catalog=entries()
    data=catalog[MEMBER].path.read_bytes()
    widths=atlas(catalog[10115].path.read_bytes())[1]
    for p,q,text in edits(data):
        print(p,data[p:q].decode("cp932"),repr(text),measure(text.decode(),widths))
