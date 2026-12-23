"""Encode an older test ISO against the original and verify a streamed restore."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

from build import TARGET, VERSION

OUTPUT = Path("work/output")
BUNDLE = Path("../retro-trans-tools/retro_trans/resources/xdelta3-windows.zip")


def digest(stream):
    h = hashlib.sha256()
    for chunk in iter(lambda:stream.read(4*1024*1024),b""):
        h.update(chunk)
    return h.hexdigest()


def archive(version,expected,tool,write):
    if not re.fullmatch(r"0\.\d+\.\d+",version) or not re.fullmatch("[a-f0-9]{64}",expected):
        raise ValueError("Specify an older version and expected lowercase ISO SHA-256")
    if tuple(map(int,version.split(".")))>=tuple(map(int,VERSION.split("."))):
        raise ValueError("Keep current version")
    original, = Path(".").glob("*.iso")
    old = OUTPUT / f"midori-{version}.iso"
    delta = old.with_suffix(".xdelta")
    if old.stat().st_size!=original.stat().st_size or delta.exists():
        raise ValueError("Unexpected old image length or delta already exists")
    print("Source",original,"old",old,"archive",delta,"tool",tool,flush=True)
    print("Stream restored ISO and require SHA-256",expected,flush=True)
    if not write:
        return
    if not TARGET.is_file() or TARGET.stat().st_size!=original.stat().st_size:
        raise ValueError("Finish building the new version first")
    with tempfile.TemporaryDirectory() as temp:
        exe=tool.resolve()
        if tool.suffix.lower()==".zip":
            with zipfile.ZipFile(tool) as z:
                member, = [p for p in z.namelist() if Path(p).name=="xdelta3.exe"]
                exe=Path(temp)/"xdelta3.exe"
                exe.write_bytes(z.read(member))
        part=delta.with_suffix(".new")
        if part.exists():
            raise FileExistsError(part)
        subprocess.run([str(exe),"-e","-s",str(original),str(old),str(part)],check=True)
        with subprocess.Popen([str(exe),"-d","-c","-s",str(original),str(part)],
                              stdout=subprocess.PIPE) as child:
            check=digest(child.stdout)
            if child.wait() or check!=expected:
                raise ValueError(f"Failed restore check: {check}")
        part.rename(delta)
        print("Verified",delta,delta.stat().st_size,"bytes",check,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("version")
    p.add_argument("sha256")
    p.add_argument("--xdelta",type=Path,default=shutil.which("xdelta3") or BUNDLE)
    p.add_argument("--write",action="store_true")
    args=p.parse_args()
    archive(args.version,args.sha256,args.xdelta,args.write)
