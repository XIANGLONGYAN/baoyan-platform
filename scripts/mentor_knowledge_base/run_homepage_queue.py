"""Drain a fixed pending cohort, checkpoint each batch, export failure reasons."""
import argparse
import asyncio
from collections import Counter
from contextlib import closing
from datetime import datetime,timezone
import json
from pathlib import Path
import sqlite3

from find_official_homepages import research,canonical


def snapshot(output):
    with closing(sqlite3.connect(output/'homepage-research.sqlite3')) as db:
        statuses=dict(db.execute('select status,count(*) from jobs group by status'))
        cohort=dict(db.execute('select j.status,count(*) from jobs j join traversal_cohort c using(mentor_id) group by j.status'))
        reasons=Counter()
        with (output/'traversal-failures.jsonl').open('w',encoding='utf-8') as stream:
            for mid,profile,status,result in db.execute("select j.mentor_id,j.profile,j.status,j.result from jobs j join traversal_cohort c using(mentor_id) where j.status NOT IN ('verified','pending')"):
                details=json.loads(result) if result else {}
                attempts=details.get('attempts',[])
                reason=details.get('failure_reason') or (attempts[-1].get('reason') if attempts else None) or status
                reasons[reason]+=1
                stream.write(canonical({'mentor_id':mid,'identity':json.loads(profile),'status':status,'failure_reason':reason,'details':details})+'\n')
        summary={'updated_at':datetime.now(timezone.utc).isoformat(),'statuses':statuses,'cohort_statuses':cohort,
                 'cohort_total':sum(cohort.values()),'remaining_pending':cohort.get('pending',0),
                 'failure_reason_counts':dict(reasons),'complete':cohort.get('pending',0)==0 and cohort.get('retryable_error',0)==0}
        (output/'traversal-progress.json').write_text(canonical(summary)+'\n',encoding='utf-8')
        print(canonical(summary),flush=True)
        return summary


async def drain(database,output,env_file,batch_size=200):
    with closing(sqlite3.connect(output/'homepage-research.sqlite3')) as db:
        db.execute('CREATE TABLE IF NOT EXISTS traversal_cohort(mentor_id TEXT PRIMARY KEY)')
        scoped=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='homepage_search_scope'").fetchone()
        if scoped:
            db.execute("DELETE FROM traversal_cohort WHERE mentor_id NOT IN (SELECT mentor_id FROM homepage_search_scope WHERE scope='china')")
        if not db.execute('select count(*) from traversal_cohort').fetchone()[0]:
            if scoped:
                db.execute("insert into traversal_cohort select j.mentor_id from jobs j join homepage_search_scope s using(mentor_id) where j.status='pending' and s.scope='china'")
            else:
                db.execute("insert into traversal_cohort select mentor_id from jobs where status='pending'")
        db.commit()
    summary=snapshot(output)
    try:
        while summary['remaining_pending']:
            await research(database,output,batch_size,False,env_file)
            summary=snapshot(output)
        # Transient transport failures get two bounded revisit rounds.
        for _ in range(2):
            with closing(sqlite3.connect(output/'homepage-research.sqlite3')) as db:
                count=db.execute("select count(*) from jobs join traversal_cohort using(mentor_id) where status='retryable_error'").fetchone()[0]
                if not count:break
                db.execute("update jobs set status='pending' where status='retryable_error' AND mentor_id IN (SELECT mentor_id FROM traversal_cohort)");db.commit()
            summary=snapshot(output)
            while summary['remaining_pending']:
                await research(database,output,batch_size,False,env_file)
                summary=snapshot(output)
        snapshot(output)
    except BaseException as exc:
        summary=snapshot(output)
        (output/'traversal-interruption.json').write_text(canonical({'error':type(exc).__name__,
            'reason':str(exc) if isinstance(exc,RuntimeError) else 'See private stderr log','progress':summary})+'\n',encoding='utf-8')
        raise


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__)
    for name in ('database','output','env-file'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--batch-size',type=int,default=200)
    a=p.parse_args();asyncio.run(drain(a.database,a.output,a.env_file,a.batch_size))
