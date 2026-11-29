"""Compare the shipped tar's regular files with the upstream Vosk ZIP or a pinned manifest."""
import argparse
import hashlib
import json
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT/'frontend/public/assets/speech/cn-0.22.tar.gz'
MANIFEST = ROOT/'docs/frontend-review/video-interview/model-files.json'
URL = 'https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip'


def digest(file):
    return hashlib.file_digest(file,'sha256').hexdigest()


def record(files, path, size, stream):
    if not path or path.startswith('/') or '..' in path.split('/') or path in files:
        raise ValueError(f'Unexpected or duplicate path: {path}')
    with stream:
        files[path] = dict(bytes=size, sha256=digest(stream))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--upstream-zip',type=Path)
    parser.add_argument('--write-manifest',action='store_true')
    parser.add_argument('--archive',type=Path,default=ARCHIVE)
    args = parser.parse_args()
    files = {}
    with tarfile.open(args.archive,'r:gz') as archive:
        for m in archive:
            if m.isdir(): continue
            if not m.isfile() or not m.name.startswith('model/'): raise ValueError(m.name)
            record(files,m.name[len('model/'):],m.size,archive.extractfile(m))
    with args.archive.open('rb') as f:
        result = dict(url=URL, archive_sha256=digest(f), files=files)
    if args.upstream_zip:
        original = {}
        with zipfile.ZipFile(args.upstream_zip) as source:
            for m in source.infolist():
                if m.is_dir(): continue
                if not m.filename.startswith('vosk-model-small-cn-0.22/'): raise ValueError(m.filename)
                record(original,m.filename.split('/',1)[1],m.file_size,source.open(m))
        if original != files: raise ValueError('Archive file set, sizes or contents differ from upstream ZIP')
        with args.upstream_zip.open('rb') as f: result['upstream_zip_sha256'] = digest(f)
    if args.write_manifest:
        if not args.upstream_zip: raise ValueError('Require upstream ZIP')
        MANIFEST.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    else:
        expected = json.loads(MANIFEST.read_text())
        if not args.upstream_zip: expected.pop('upstream_zip_sha256')
        if expected != result: raise ValueError('Mismatch against reviewed manifest')
    print(f'{len(files)} regular files, {sum(m["bytes"] for m in files.values())} bytes; SHA-256 verified.')

if __name__ == '__main__':
    main()
