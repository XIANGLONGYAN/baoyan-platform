import asyncio
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).parents[2]/'scripts/mentor_knowledge_base'))
import run_homepage_queue as queue


def test_fixed_cohort_drains_retries_and_records_failure_reasons(tmp_path,monkeypatch):
    with sqlite3.connect(tmp_path/'homepage-research.sqlite3') as db:
        db.execute('create table jobs(mentor_id text primary key,profile text,status text,result text)')
        db.executemany('insert into jobs values(?,?,?,?)',[(key,'{}','pending',None) for key in ('a','b','c')])
        db.execute('insert into jobs values(?,?,?,?)',('old','{}','unresolved','{}'))
    calls=[]
    async def fake_research(*args):
        with sqlite3.connect(tmp_path/'homepage-research.sqlite3') as db:
            key=db.execute("select mentor_id from jobs where status='pending' order by mentor_id limit 1").fetchone()[0]
            previous=calls.count(key);calls.append(key)
            if key=='a' and previous==0:status,result='retryable_error',{'failure_reason':'timeout'}
            elif key=='b':status,result='unresolved',{'failure_reason':'no_candidates','attempts':[]}
            else:status,result='verified',{'url':'https://example.edu.cn/person'}
            db.execute('update jobs set status=?,result=? where mentor_id=?',(status,json.dumps(result),key))
    monkeypatch.setattr(queue,'research',fake_research)
    asyncio.run(queue.drain(Path('unused'),tmp_path,Path('unused.env'),1))
    report=json.loads((tmp_path/'traversal-progress.json').read_text(encoding='utf-8'))
    assert report['cohort_total']==3 and report['complete']
    assert report['cohort_statuses']=={'unresolved':1,'verified':2}
    assert calls.count('a')==2 and 'old' not in calls
    failed=[json.loads(line) for line in (tmp_path/'traversal-failures.jsonl').open(encoding='utf-8')]
    assert failed[0]['mentor_id']=='b' and failed[0]['failure_reason']=='no_candidates'


def test_quota_failure_preserves_unvisited_pending_jobs(tmp_path,monkeypatch):
    import pytest
    with sqlite3.connect(tmp_path/'homepage-research.sqlite3') as db:
        db.execute('create table jobs(mentor_id text primary key,profile text,status text,result text)')
        db.execute("insert into jobs values('a','{}','pending',NULL)")
    async def unavailable(*args):raise RuntimeError('SEARCH_AUTH_OR_QUOTA')
    monkeypatch.setattr(queue,'research',unavailable)
    with pytest.raises(RuntimeError):asyncio.run(queue.drain(Path('unused'),tmp_path,Path('unused.env')))
    report=json.loads((tmp_path/'traversal-interruption.json').read_text(encoding='utf-8'))
    assert report['progress']['remaining_pending']==1
    assert not report['progress']['complete']
