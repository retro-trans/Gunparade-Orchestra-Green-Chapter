"""Run exact menu keys through a copied, pre-title debug state in slot 8."""
import argparse
from pathlib import Path

from build import DEBUG_ELF
from debug import STATES, ram
from preview import apply, preview_slot
from study_menu import subjects
from training_menu import stats
from vwf import BASE
from item_labels import labels,read_labels
from gifts import records
from extract import entries
import struct


LABELS = {en:jp for jp,en in {**stats(),**subjects()}.items()}
LABELS.update({f"item-{i}":jp for k,i,jp,_,_ in records(entries()[11168].path.read_bytes())
               if k!=-1 and len(jp.encode("cp932"))<16})
START=0x3a2908
ORIGINAL=b"New Game".ljust(16,b"\0")+b"Continue".ljust(16,b"\0")


def prepare(state,options):
    if len(options)!=2 or state.resolve().parent!=STATES.resolve():
        raise ValueError("Use a project pre-title state and two labels")
    data=bytearray(ram(state))
    elf=DEBUG_ELF.read_bytes()
    for p,n in ((0x217650,64),(0x393000,6656),(0x1a5ea8,104),(START,32)):
        if data[p:p+n]!=elf[p-BASE:p-BASE+n]:
            raise ValueError(f"State differs from current debug ELF at {p:#x}")
    if data[START:START+32]!=ORIGINAL:
        raise ValueError("Unexpected title menu")
    if any(option.startswith("item-") for option in options):
        def word(p):
            if not 0x100000<=p<=len(data)-4 or p%4:
                raise ValueError("Tables not ready. Use a later opening state.")
            return struct.unpack_from("<I",data,p)[0]
        font=word(word(word(0x436fc0)+0x1a0)+0x10)
        read_labels(data[font:font+702585])
        if word(word(word(0x436fa8)+0x618)+4)!=489:
            raise ValueError("Item data unavailable in this state")
    for pos,option in enumerate(options):
        raw=LABELS[option].encode("cp932")
        if not 0<len(raw)<16:
            raise ValueError("Oversize label")
        p=START+16*pos
        display=labels()[int(option[5:])] if option.startswith("item-") else option
        print(hex(p),option,len(raw),"input bytes",display)
        data[p:p+16]=raw.ljust(16,b"\0")
    return data


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("state",type=Path)
    parser.add_argument("options",nargs=2,choices=LABELS)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    mem=prepare(args.state,args.options)
    print("Title label test in",preview_slot())
    if args.apply:
        apply(args.state,mem,dialogue=False)
        print("Wait for the title menu. Reboot before normal play.")
