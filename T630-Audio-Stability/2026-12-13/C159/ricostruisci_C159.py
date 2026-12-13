"""Join the C159 ISO from the private archive. Never overwrite an existing image."""
from pathlib import Path
import hashlib
import json
import tempfile

ROOT = Path(__file__).resolve().parent
EXPECTED = {
    "Daphile-fw2612130812-C159-6.12.117-rt23-t630-RME.iso": "42c4fa114ff3702f92eeb51f3cde1c857e8e8464bdc08cc26c4cdc881d8bc5f3",
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def rebuild(name, spec):
    target = ROOT / name
    parts = [name + f".{i:03d}" for i in range(1, 10)]
    if spec["sha256"] != EXPECTED[name] or sorted(spec["parts"]) != parts:
        raise ValueError("Invalid manifest")
    if target.exists():
        if digest(target) != EXPECTED[name]:
            raise FileExistsError(target)
        print("Already verified", name)
        return True
    if not any((ROOT / x).exists() for x in parts):
        return False
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        tmp = Path(folder) / "image"
        with tmp.open("xb") as f:
            for part in parts:
                data = (ROOT / part).read_bytes()
                if hashlib.sha256(data).hexdigest() != spec["parts"][part]:
                    raise ValueError(part)
                f.write(data)
        if digest(tmp) != EXPECTED[name]:
            raise ValueError("ISO mismatch")
        if target.exists():
            raise FileExistsError(target)
        import shutil
        with tmp.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        if digest(target) != EXPECTED[name]:
            raise ValueError("Destination mismatch")
    print("Verified", name)
    return True


if __name__ == "__main__":
    manifest = json.loads((ROOT / "ISO_C159.json").read_bytes())
    if not sum(rebuild(name, manifest[name]) for name in EXPECTED):
        raise SystemExit("No ISO parts found")
