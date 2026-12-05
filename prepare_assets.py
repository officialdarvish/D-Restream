"""Precompress public text assets once during the container build."""
import gzip
from pathlib import Path

def prepare(root):
    count=0
    before=after=0
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file() or path.suffix not in (".css",".js",".svg"):
            continue
        data=path.read_bytes()
        if len(data)<512:continue
        compressed=gzip.compress(data,compresslevel=9,mtime=0)
        if len(compressed)>=len(data):continue
        path.with_name(path.name+".gz").write_bytes(compressed)
        count+=1
        before+=len(data)
        after+=len(compressed)
    print(f"Precompressed {count} assets: {before} -> {after} bytes")
    return count,before,after

if __name__=="__main__":
    prepare(Path(__file__).resolve().parent/"static")
