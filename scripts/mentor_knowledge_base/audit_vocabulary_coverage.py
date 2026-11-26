"""Export vocabulary and audit literal coverage without modifying a private database.

PYTHONPATH=backend/src python scripts/mentor_knowledge_base/audit_vocabulary_coverage.py
  --database <mentors.sqlite3> --output var/vocabulary-audit
Coverage is lexical occurrence, never precision, recall, or relevance quality.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from baoyan.modules.mentor_matching.library.vocabulary import load_keywords, normalized, report


def audit(database, output):
    items = load_keywords()
    patterns = []
    for item in items:
        for alias in [item['canonical_name'], *item['aliases']]:
            term = normalized(alias)
            pattern = (r'(?<![a-z0-9])' + re.escape(term) + r'(?![a-z0-9])'
                       if term.isascii() else re.escape(term))
            patterns.append((item['keyword_id'], item['kind'], re.compile(pattern)))
    connection = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)
    try:
        rows = connection.execute('SELECT id,body FROM mentors').fetchall()
    finally:
        connection.close()
    counts = dict.fromkeys((item['keyword_id'] for item in items), 0)
    covered = research_covered = direction_covered = 0
    for _, body in rows:
        body = json.loads(body)
        values = {f: normalized(str(body.get(f) or '')) for f in ('directions', 'domain')}
        hits, research_hits = set(), set()
        has_direction = False
        for identifier, kind, pattern in patterns:
            fields = [field for field, value in values.items() if pattern.search(value)]
            if fields:
                hits.add(identifier)
                has_direction |= 'directions' in fields
                if kind == 'research_concept':
                    research_hits.add(identifier)
        for identifier in hits:
            counts[identifier] += 1
        covered += bool(hits)
        research_covered += bool(research_hits)
        direction_covered += has_direction
    output.mkdir(parents=True, exist_ok=True)
    summary = report() | dict(database_sha256=hashlib.sha256(database.read_bytes()).hexdigest(),
                              mentors=len(rows), literal_covered=covered,
                              research_concept_covered=research_covered,
                              directions_covered=direction_covered,
                              limitation='literal occurrence only; not semantic relevance or recommendation quality')
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (output / 'vocabulary.json').write_text(json.dumps(items, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    with (output / 'vocabulary.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['id', '名称', '类型', '学科代码', '别名', '审核状态', '导师词面命中数'])
        for item in items:
            writer.writerow([item['keyword_id'], item['canonical_name'], item['kind'],
                             '|'.join(item['discipline_codes']), '|'.join(item['aliases']),
                             item['review_status'], counts[item['keyword_id']]])
    print(json.dumps(summary, ensure_ascii=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    audit(args.database, args.output)
