#!/usr/bin/env python3
"""Build the pinned QR-compatible collector. Requires Go 1.27.4 on PATH."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import urllib.request
from apply_xhs_qr_patch import apply, COMMIT

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA256 = 'd59790cb01f0b0c0b94a9670564446cf39e4685220bfe067575b819962c1cf51'

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'var/xhs-build')
    parser.add_argument('--browser', help='Run the isolated Chromium DOM regression before building')
    args = parser.parse_args()
    if args.browser is not None and (not args.browser or not Path(args.browser).is_file() or not os.access(args.browser, os.X_OK)):
        parser.error('--browser requires an existing executable Chromium path')
    version = subprocess.check_output(['go', 'version'], text=True).split()[2]
    if version != 'go1.27.4':
        raise ValueError('Expected pinned Go 1.27.4')
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    archive = output/'source.tar.gz'
    if not archive.exists():
        with urllib.request.urlopen(f'https://codeload.github.com/xpzouying/xiaohongshu-mcp/tar.gz/{COMMIT}', timeout=90) as response:
            archive.write_bytes(response.read())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError('Upstream archive checksum mismatch')
    source = output/f'xiaohongshu-mcp-{COMMIT}'
    if not source.exists():
        with tarfile.open(archive) as bundle:
            bundle.extractall(output, filter='data')
    apply(source)
    apply(source)  # Complete-source idempotence check.
    if args.browser:
        subprocess.run(['go', 'test', './xiaohongshu', '-run', '^Test(RegionalQrcode|RegionalLoginStatus|QrcodeContextDoesNotCancelBackgroundScan)$', '-count=1'],
                       cwd=source, env={**os.environ, 'XHS_TEST_BROWSER':args.browser}, check=True)
        subprocess.run(['go', 'test', '.', '-run', '^TestScan', '-count=1'],
                       cwd=source, env={**os.environ, 'XHS_TEST_BROWSER':args.browser}, check=True)
        if os.name != 'nt':
            subprocess.run(['go', 'test', '-tags=integration', '.', '-run',
                            '^TestLoginQrcodeClosesBrowserOnNavigationError$', '-count=1'], cwd=source, check=True)
    binary = output/'xiaohongshu-mcp-linux-amd64'
    subprocess.run(['go', 'build', '-trimpath', '-buildvcs=false', '-ldflags=-s -w', '-o', str(binary), '.'],
                   cwd=source, env={**os.environ, 'GOOS':'linux', 'GOARCH':'amd64', 'CGO_ENABLED':'0'}, check=True)
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    manifest = json.loads((ROOT/'backend/src/baoyan/modules/xiaohongshu/connector/upstream.json').read_text())
    if digest != manifest['assets']['linux-amd64']['sha256']:
        raise ValueError(f'Built collector differs from reviewed binary checksum: {digest}')
    (output/'receipt.json').write_text(json.dumps({'upstream_commit':COMMIT, 'go':version,
        'source_sha256':SOURCE_SHA256, 'binary_sha256':digest, 'platform':'linux-amd64',
        'patched_login_sha256':hashlib.sha256((source/'xiaohongshu/login.go').read_bytes()).hexdigest(),
        'navigation_sha256':hashlib.sha256((source/'xiaohongshu/qr_navigation.go').read_bytes()).hexdigest(),
        'scan_overlay_sha256':{name:hashlib.sha256((source/name).read_bytes()).hexdigest() for name in
            ('service.go','scan_events.go','scan_observe.go','scan_events_test.go','scan_browser_test.go')}}, indent=2)+'\n')
    print('Verified collector artifact:', digest)

if __name__ == '__main__': main()
