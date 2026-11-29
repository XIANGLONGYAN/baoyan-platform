"""Reproduce the pinned 2022 taxonomy from the official PDF (pypdf required).

Run from repository root, passing a downloaded official PDF. No network access.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re

from pypdf import PdfReader

SOURCE = 'https://www.gov.cn/zhengce/zhengceku/2022-09/14/5709785/files/bb23485679bf489aba5d3299c36e0606.pdf'
SOURCE_SHA256 = '9693faf68dd3156afc0f580fadbfe4f64dd1a815eedf1f1e56b992887a7b0fba'


def extract(path):
    content = Path(path).read_bytes()
    actual_hash = hashlib.sha256(content).hexdigest()
    if actual_hash != SOURCE_SHA256:
        raise ValueError(f'Official source PDF SHA-256 mismatch: expected {SOURCE_SHA256}, got {actual_hash}')
    nodes = []
    pages = PdfReader(io.BytesIO(content)).pages
    # The first two pages are title and explanatory notes.
    for page_number, page in enumerate(pages[2:], 3):
        for line in page.extract_text().splitlines():
            match = re.match(r'^\s*(\d{4}|\d{2})\s+([^\s（*]+)', line)
            if not match:
                continue
            code, name = match.groups()
            kind = ('discipline_group' if len(code) == 2 else
                    'professional_degree' if int(code[2]) >= 5 else 'first_level_discipline')
            nodes.append(dict(code=code, name=name, kind=kind,
                              parent_code=code[:2] if len(code) == 4 else None,
                              source_page=page_number))
    # Three professional degrees are specified inline in medical-discipline notes.
    for code, name in [('1051', '临床医学'), ('1052', '口腔医学'), ('1055', '药学')]:
        source_page = next(i for i, p in enumerate(pages, 1) if code in p.extract_text())
        nodes.append(dict(code=code, name=name, kind='professional_degree', parent_code='10', source_page=source_page))
    counts = {kind: sum(n['kind'] == kind for n in nodes) for kind in
              ('discipline_group', 'first_level_discipline', 'professional_degree')}
    if counts != dict(discipline_group=14, first_level_discipline=117, professional_degree=67):
        raise ValueError(f'Unexpected official directory counts: {counts}')
    return dict(version='moe-graduate-2022', source_url=SOURCE,
                source_sha256=actual_hash,
                scope='2022 published edition; later additions are not asserted',
                nodes=sorted(nodes, key=lambda n: n['code']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('pdf', type=Path)
    args = parser.parse_args()
    target = Path('backend/src/baoyan/modules/mentor_matching/library/discipline-taxonomy.json')
    target.write_text(json.dumps(extract(args.pdf), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
