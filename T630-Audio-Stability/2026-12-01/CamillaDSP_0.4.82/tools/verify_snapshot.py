#!/usr/bin/env python3
"""Read-only integrity check for the source snapshot; never imports audio code."""
import hashlib
import json
from pathlib import Path, PurePosixPath


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    root = Path(__file__).resolve().parents[1]
    manifest_path = root / 'MANIFEST.json'
    if manifest_path.is_symlink():
        raise ValueError('Manifest must not be a symlink')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    expected = manifest['files']
    allowed = set(expected) | {'MANIFEST.json', 'SHA256SUMS'}
    actual = set()
    for path in root.rglob('*'):
        if path.is_symlink():
            raise ValueError('Symlink forbidden: ' + str(path.relative_to(root)))
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
    if actual != allowed:
        raise ValueError('File set differs: ' + repr(sorted(actual ^ allowed)))
    for relative, spec in expected.items():
        parts = PurePosixPath(relative)
        if parts.is_absolute() or '..' in parts.parts or '\\' in relative:
            raise ValueError('Unsafe manifest path')
        data = (root / relative).read_bytes()
        if len(data) != spec['bytes'] or sha256(data) != spec['sha256']:
            raise ValueError('Content mismatch: ' + relative)
        data.decode('utf-8')
        if b'\x00' in data:
            raise ValueError('Binary data in source snapshot: ' + relative)
    checksums = {}
    for line in (root / 'SHA256SUMS').read_text(encoding='ascii').splitlines():
        digest, relative = line.split('  ', 1)
        if relative in checksums or relative not in allowed - {'SHA256SUMS'}:
            raise ValueError('Unexpected checksum path')
        checksums[relative] = digest
    if set(checksums) != allowed - {'SHA256SUMS'}:
        raise ValueError('Incomplete checksum file')
    for relative, digest in checksums.items():
        if sha256((root / relative).read_bytes()) != digest:
            raise ValueError('Checksum mismatch: ' + relative)
    source_files = [x for x in expected if x.startswith('source/')]
    if len(source_files) != 49:
        raise ValueError('Expected exactly 49 original text members')
    delta = json.loads((root / 'SOURCE_DELTA.json').read_text(encoding='utf-8'))
    if len(delta['changed']) != 6:
        raise ValueError('Expected exactly six changed members')
    for item in delta['changed']:
        relative = 'source/' + item['member']
        if expected[relative]['sha256'] != item['new_sha256']:
            raise ValueError('Delta does not match: ' + relative)
    print(json.dumps({'status': 'PASS', 'source_members': 49,
                      'changed_source_members': 6, 'content_files': len(expected),
                      'manifest_sha256': sha256(manifest_path.read_bytes())}, indent=2))


if __name__ == '__main__':
    main()
