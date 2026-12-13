"""Reproduce the 0.5.30 bundle from the original 0.5.28 ZIP and studio.js.patch."""
import hashlib
import io
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parent
BASE = '429b4578e159806006dd828b0717fdf9ea335aba248ca910215e078118b12b9b'
RESULT = '2aa68d5d27826931cfd261f65ba0b3de37daef2876fc3493da49fc8c287279ac'
STUDIO = '848cac6b9bd745d7c3cb8ca3527f2579e59da63d94ebe14e5c92828e4500b237'

def digest(data):
    return hashlib.sha256(data).hexdigest()

def patched(data):
    lines = data.splitlines(keepends=True)
    diff = (ROOT / 'studio.js.patch').read_bytes().splitlines(keepends=True)
    out = []
    pos = 0
    for line in diff[2:]:
        if line.startswith(b'@@'):
            start = int(re.match(rb'@@ -(\d+)', line)[1]) - 1
            if start < pos:
                raise ValueError('Invalid hunk')
            out.extend(lines[pos:start])
            pos = start
            continue
        if line[0:1] in (b' ', b'-'):
            if lines[pos] != line[1:]:
                raise ValueError('Source mismatch')
            pos += 1
        if line[0:1] in (b' ', b'+'):
            out.append(line[1:])
    js = b''.join(out + lines[pos:])
    if digest(js) != STUDIO:
        raise ValueError('JavaScript mismatch')
    return js

def pack(raw):
    if digest(raw) != BASE:
        raise ValueError('Incorrect source archive')
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(buf, 'w') as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == 'DaphileRME/install.xml':
                data = data.replace(b'0.5.28', b'0.5.30')
            elif name == 'DaphileRME/backend/rme/ui/studio.js':
                data = patched(data)
            dst.writestr(src.getinfo(name), data)
    if digest(buf.getvalue()) != RESULT:
        raise ValueError('Bundle mismatch. Check Python and zlib versions.')
    return buf.getvalue()

if __name__ == '__main__':
    data = pack((ROOT / 'DaphileRME-0.5.28.zip').read_bytes())
    dest = ROOT / 'DaphileRME-0.5.30.zip'
    if not dest.exists():
        with dest.open('xb') as f:
            f.write(data)
    if dest.read_bytes() != data:
        raise FileExistsError(dest)
    print(RESULT, dest.name)
