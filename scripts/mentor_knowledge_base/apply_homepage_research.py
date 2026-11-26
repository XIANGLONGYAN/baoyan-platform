"""Build a new inactive version from page-verified, fill-only homepage evidence."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3

from find_official_homepages import canonical, accepted_page, inputs
from import_review_bodies import export_details


def build(source,research,destination,version):
    import re
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',version):raise ValueError('Invalid version')
    report=json.loads((research/'report.json').read_text(encoding='utf-8'))
    database=source/'mentors.sqlite3'
    original=sha256(database.read_bytes()).hexdigest()
    if report['source_database_sha256']!=original:raise ValueError('Research belongs to different source')
    evidence=[json.loads(l) for l in (research/'verified-homepages.jsonl').open(encoding='utf-8') if l.strip()]
    if not evidence:raise ValueError('No verified pages; do not create empty version')
    _,domains,candidates=inputs(database)
    from find_official_homepages import compact,domain_supported
    if len({e['mentor_id'] for e in evidence})!=len(evidence):raise ValueError('Duplicate evidence identity')
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        owners={}
        for mid,body in db.execute('select id,body from mentors'):
            u=json.loads(body).get('official_profile')
            if u:owners.setdefault(u.split('#')[0].rstrip('/'),set()).add(mid)
        for e in evidence:
            u=e['official_profile'].split('#')[0].rstrip('/')
            if owners.get(u,set())-{e['mentor_id']}:raise ValueError('Homepage already belongs to another identity')
            owners.setdefault(u,set()).add(e['mentor_id'])
            if not e.get('checked_on'):raise ValueError('Missing homepage verification date')
    target=destination/'versions'/version;target.mkdir(parents=True,exist_ok=False)
    try:
        shutil.copytree(source/'attachments',target/'attachments')
        with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as old:
            with closing(sqlite3.connect(target/'mentors.sqlite3')) as db:
                old.backup(db);changed=set()
                with db:
                    for e in evidence:
                        row=db.execute('select body,classification from mentors where id=?',(e['mentor_id'],)).fetchone()
                        if not row:raise ValueError('Unknown mentor')
                        m,cl=map(json.loads,row)
                        if len(candidates.get(tuple(compact(m[k]) for k in ('institution','name','department')),[]))>1:
                            raise ValueError('Multiple source profiles require identity review')
                        if any(m.get(k)!=e.get(k) for k in ('name','institution','department')):raise ValueError('Identity changed')
                        trusted=set(domains[m['institution']])
                        for proof in e.get('domain_evidence',[]):
                            if proof.get('school')==m['institution'] and domain_supported(m['institution'],proof['url'],proof['title'],proof['identity_evidence'],proof['domain']):
                                trusted.add(proof['domain'])
                        if not accepted_page(m,e['official_profile'],e['page_title'],e['identity_evidence'],trusted):raise ValueError('Unsupported page')
                        if m.get('official_profile'):
                            if m['official_profile']!=e['official_profile']:raise ValueError('Cannot overwrite homepage')
                            continue
                        m['official_profile']=e['official_profile'];m.setdefault('homepage_evidence',[]).append(e)
                        cl['official_profile_present']=True
                        db.execute('update mentors set body=?,classification=? where id=?',(canonical(m),canonical(cl),m['id']));changed.add(m['id'])
                    db.execute('update metadata set value=? where key=?',(canonical(version),'dataset_version'))
                if db.execute('pragma integrity_check').fetchone()[0]!='ok' or db.execute('pragma foreign_key_check').fetchall():raise ValueError('Integrity failed')
                for mid,body in old.execute('select id,body from mentors'):
                    saved=db.execute('select body from mentors where id=?',(mid,)).fetchone()[0]
                    if mid not in changed and saved!=body:raise ValueError('Unexpected change')
                for table in ('records','attachments','mentor_aliases','mentor_keywords'):
                    if db.execute(f'SELECT * FROM {table} ORDER BY rowid').fetchall()!=old.execute(f'SELECT * FROM {table} ORDER BY rowid').fetchall():
                        raise ValueError('Evidence or relationships changed')
                if db.execute('SELECT count(*) FROM mentors').fetchone()!=old.execute('SELECT count(*) FROM mentors').fetchone():raise ValueError('Mentor count changed')
        if sha256(database.read_bytes()).hexdigest()!=original:raise ValueError('Source database changed')
        manifest=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
        manifest.update(dataset_version=version,database_sha256=sha256((target/'mentors.sqlite3').read_bytes()).hexdigest(),
                        snapshot_exports=export_details(target),homepage_research={'filled':len(changed),'source_database_sha256':original})
        (target/'manifest.json').write_text(canonical(manifest)+'\n',encoding='utf-8');print(canonical(manifest['homepage_research']))
        return len(changed)
    except BaseException:
        (target/'manifest.json').unlink(missing_ok=True);(target/'BUILD_FAILED').write_text('Do not activate',encoding='utf-8');raise


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__)
    for n in ('source','research','destination'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--version',required=True);a=p.parse_args();build(a.source,a.research,a.destination,a.version)
