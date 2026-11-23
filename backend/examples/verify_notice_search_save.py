"""Run with approved DeepSeek environment credentials. Writes public evidence to stdout.

Example: uv run --project backend --extra api --extra model python backend/examples/verify_notice_search_save.py
Uses live provider calls and an isolated, temporary SQLite database.
"""
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from baoyan.modules.information_search.official import search_official
from baoyan.modules.official_notices.schemas import Criteria, Start
from baoyan.modules.official_notices.service import execute
from baoyan.modules.official_notices.store import NoticeStore


def main():
    query = '天津大学 化工学院 2026 夏令营'
    owner = 'isolated-acceptance'
    report = {
        'sha': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=Path(__file__).parent, text=True).strip(),
        'started_utc': datetime.now(timezone.utc).isoformat(), 'query': query, 'jobs': [],
    }
    rows = asyncio.run(search_official(owner, query, notices_only=True))
    report['sources'] = [{key: row[key] for key in ('title', 'url', 'retrieval_method', 'excerpt')} for row in rows]
    with TemporaryDirectory() as directory:
        store = NoticeStore(Path(directory) / 'notices.sqlite')
        store.init()
        for row in rows[:2]:
            criteria = Criteria(entry_year=2027, source_urls=[row['url']], max_pages=1, max_searches=1)
            job, _ = store.create(owner, Start(request_id=uuid4(), criteria=criteria))
            execute(job['id'], store)
            finished = store.get(job['id'])
            saved = NoticeStore(store.path).list(owner)
            ids = {str(identifier) for identifier in finished['notice_ids']}
            matched = [item for item in saved.items if str(item.id) in ids and item.source.url == row['url']]
            verified = finished['status'] == 'succeeded' and bool(matched)
            report['jobs'].append({
                'selected_source_saved': verified, 'job_notice_ids': sorted(ids),
                'id': job['id'], 'criteria': criteria.model_dump(), 'status': finished['status'],
                'warnings': finished['warnings'], 'reopened_total': saved.total,
                'reopened_items': [{'id': str(i.id), 'title': i.data.title, 'revision': i.revision,
                                    'source_url': i.source.url, 'source_sha256': i.source.sha256} for i in matched],
            })
            if verified:
                break
    report['finished_utc'] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if any(job['selected_source_saved'] for job in report['jobs']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
