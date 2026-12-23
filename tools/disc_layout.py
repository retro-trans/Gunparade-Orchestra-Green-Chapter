"""Give GPOFILES.BIN the sectors of the spare root DEMO2.GPO copy.

The game plays SND/DEMO2.GPO (STARTUP.DBX: movie=SND/DEMO2.GPO). The root
DEMO2.GPO is a byte-identical second copy that directly follows
GPOFILES.BIN, and no executable or script names it. This module points the
root DEMO2.GPO entry at the SND copy and extends GPOFILES.BIN over the freed
sectors. The image size does not change. Both the ISO 9660 records (used by
the PS2) and the UDF file entries are rewritten so the two file systems agree.
Run from the project root.
"""
import struct

SECTOR = 2048
BIN_LBA = 1033855
BIN_LENGTH = 313540608
DEMO_LBA = 1186951
DEMO_COPY_LBA = 2538  # SND/DEMO2.GPO
DEMO_LENGTH = 80642052
DEMO_SECTORS = (DEMO_LENGTH+SECTOR-1)//SECTOR
GROWN_LENGTH = (DEMO_LBA+DEMO_SECTORS-BIN_LBA)*SECTOR
UDF_PARTITION = 264
UDF_BIN_ENTRY = 294
UDF_DEMO_ENTRY = 295


def both32(value):
    return struct.pack("<I",value)+struct.pack(">I",value)


def crc_itu(data):
    crc = 0
    for byte in data:
        crc ^= byte<<8
        for _ in range(8):
            crc = (crc<<1)^0x1021 if crc&0x8000 else crc<<1
            crc &= 0xFFFF
    return crc


def retag(desc):
    desc = bytearray(desc)
    length = struct.unpack_from("<H",desc,10)[0]
    struct.pack_into("<H",desc,8,crc_itu(desc[16:16+length]))
    desc[4] = sum(desc[:4]+desc[5:16])&0xFF
    return bytes(desc)


def read(f, lba, count=1):
    f.seek(lba*SECTOR)
    return f.read(count*SECTOR)


def root_extent(f):
    pvd = read(f,16)
    if pvd[1:6]!=b"CD001":
        raise ValueError("No ISO 9660 primary volume descriptor")
    lba,length = struct.unpack_from("<I",pvd,158)[0],struct.unpack_from("<I",pvd,166)[0]
    return lba,length


def iso_records(f):
    """Byte offsets of the root directory records for both files."""
    lba,length = root_extent(f)
    data = read(f,lba,(length+SECTOR-1)//SECTOR)
    found = {}
    p = 0
    while p<len(data):
        size = data[p]
        if not size:
            p = (p//SECTOR+1)*SECTOR
            continue
        name = data[p+33:p+33+data[p+32]]
        found[name] = lba*SECTOR+p
        p += size
    return found[b"GPOFILES.BIN;1"],found[b"DEMO2.GPO;1"]


def plan(f):
    """Return {image offset: bytes} for the layout change, after checking the source."""
    bin_rec,demo_rec = iso_records(f)
    writes = {}
    for off,(lba,length),new in ((bin_rec,(BIN_LBA,BIN_LENGTH),(BIN_LBA,GROWN_LENGTH)),
                                 (demo_rec,(DEMO_LBA,DEMO_LENGTH),(DEMO_COPY_LBA,DEMO_LENGTH))):
        f.seek(off)
        rec = f.read(18)
        if rec[2:10]!=both32(lba) or rec[10:18]!=both32(length):
            raise ValueError(f"Unexpected ISO 9660 record at {off}")
        writes[off+2] = both32(new[0])+both32(new[1])
    for a,b in ((DEMO_LBA,DEMO_COPY_LBA),):
        if read(f,a,DEMO_SECTORS)!=read(f,b,DEMO_SECTORS):
            raise ValueError("DEMO2.GPO copies differ")
    for entry,(lba,length),new in ((UDF_BIN_ENTRY,(BIN_LBA,BIN_LENGTH),(BIN_LBA,GROWN_LENGTH)),
                                   (UDF_DEMO_ENTRY,(DEMO_LBA,DEMO_LENGTH),(DEMO_COPY_LBA,DEMO_LENGTH))):
        fe = bytearray(read(f,entry))
        ea,ad = struct.unpack_from("<II",fe,168)
        if struct.unpack_from("<H",fe)[0]!=261 or ad!=8 or fe[34]&7:
            raise ValueError(f"Unexpected UDF file entry {entry}")
        base = 176+ea
        if (struct.unpack_from("<Q",fe,56)[0]!=length
                or struct.unpack_from("<II",fe,base)!=(length,lba-UDF_PARTITION)):
            raise ValueError(f"Unexpected UDF extent in {entry}")
        if retag(fe)!=bytes(fe):
            raise ValueError(f"UDF tag check failed for {entry}")
        struct.pack_into("<Q",fe,56,new[1])
        struct.pack_into("<Q",fe,64,(new[1]+SECTOR-1)//SECTOR)
        struct.pack_into("<II",fe,base,new[1],new[0]-UDF_PARTITION)
        writes[entry*SECTOR] = retag(fe)
    return writes


if __name__=="__main__":
    import sys
    from pathlib import Path
    path = Path(sys.argv[1]) if len(sys.argv)>1 else next(Path(".").glob("*.iso"))
    with path.open("rb") as f:
        for off,data in plan(f).items():
            print(off,len(data))
    print("GPOFILES.BIN",BIN_LENGTH,"->",GROWN_LENGTH,"bytes;",
          (GROWN_LENGTH-BIN_LENGTH)//SECTOR,"sectors added")
