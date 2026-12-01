"""Apply the bounded rate-limit patch to the pinned private WeRSS checkout.

Usage: python scripts/apply_werss_rate_limit_patch.py /path/to/we-mp-rss
Run before starting/restarting WeRSS. No credentials or runtime data are read.
"""
import argparse
from pathlib import Path
import subprocess

UPSTREAM_COMMIT = '8fe5bf93874383b5956026f3747885e3674b1857'
START = "                if msg['base_resp']['ret'] == 200013:\n"
END = "                if msg['base_resp']['ret'] == 200003:\n"
REPLACEMENT = START + "                    raise RuntimeError('WeChat freq control ret=200013; wait before retrying')\n\n"


def apply(checkout: Path):
    checkout = checkout.resolve()
    commit = subprocess.run(['git', '-C', str(checkout), 'rev-parse', 'HEAD'],
                            check=True, capture_output=True, text=True).stdout.strip()
    if commit != UPSTREAM_COMMIT:
        raise ValueError('Unsupported WeRSS commit; review the upstream collector before updating the patch')
    path = checkout / 'core/wx/model/web.py'
    source = path.read_text(encoding='utf-8')
    expected = subprocess.run(['git', '-C', str(checkout), 'show', 'HEAD:core/wx/model/web.py'],
                              check=True, capture_output=True, encoding='utf-8').stdout
    if expected.count(START) != 1 or expected.count(END) != 1:
        raise ValueError('Unexpected WeRSS rate-limit branch')
    first, last = expected.index(START), expected.index(END)
    patched = expected[:first] + REPLACEMENT + expected[last:]
    if source == patched:
        return False
    if source != expected:
        raise ValueError('WeRSS collector has other local edits; refusing to replace them')
    path.write_text(patched, encoding='utf-8', newline='\n')
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout', type=Path)
    args = parser.parse_args()
    print('Applied WeRSS rate-limit patch' if apply(args.checkout) else 'WeRSS rate-limit patch already applied')
