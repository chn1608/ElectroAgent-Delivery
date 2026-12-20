import argparse
import hashlib
from pathlib import Path, PurePosixPath
import shutil
from tempfile import TemporaryDirectory
import urllib.request
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
URL="https://falstad.com/circuit/offline/circuitjs1-5.0.6ts-win.zip"
PREFIX="circuitjs1/resources/app/war/"

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--archive",type=Path)
    a=p.parse_args()
    with TemporaryDirectory() as t:
        archive=a.archive or Path(t)/"circuitjs.zip"
        if not a.archive:
            with urllib.request.urlopen(URL,timeout=45) as res, archive.open("wb") as f:
                shutil.copyfileobj(res,f)
        with archive.open("rb") as f:
            digest=hashlib.file_digest(f,"sha256").hexdigest()
        dest=ROOT/"frontend/vendor/circuitjs"
        with ZipFile(archive) as z:
            for name in z.namelist():
                if name.startswith(PREFIX) and not name.endswith("/"):
                    rel=PurePosixPath(name.removeprefix(PREFIX))
                    if rel.is_absolute() or ".." in rel.parts or any(":" in s or "\\" in s for s in rel.parts):
                        raise ValueError("无效 ZIP 路径")
                    out=dest.joinpath(*rel.parts)
                elif name=="circuitjs1/LICENSE":
                    out=dest/"LICENSE"
                else:
                    continue
                out.parent.mkdir(parents=True,exist_ok=True)
                with z.open(name) as source,out.open("wb") as f:
                    shutil.copyfileobj(source,f)
        print(f"Installed CircuitJS 5.0.6ts, source archive SHA256 {digest}")
if __name__=="__main__":
    main()
