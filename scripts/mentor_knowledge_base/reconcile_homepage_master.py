"""Repair documented workbook permutations and apply independently checked homepages."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3

from import_review_bodies import canonical, export_details, norm
from find_official_homepages import accepted_page, domain_supported, inputs
from homepage_search_scope import classify_institution


def repair_candidate(mentor, source_rows, schools):
    proposed=set()
    for source in source_rows:
        if source['file']!='导师评价.xlsx' or source['sheet']!='导师评价' or not 54893<=source['row']<=94890:
            return None
        values=source['values']
        if len(values)<3:return None
        name,school,department=map(norm,values[:3])
        if (norm(mentor['institution']),norm(mentor['name']),norm(mentor['department']))!=(name,department,school):return None
        if school not in schools or not name or not department:return None
        proposed.add((school,name,department))
    return next(iter(proposed)) if len(proposed)==1 else None


def build(source,queue,destination,version):
    import re
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',version):raise ValueError('Invalid version')
    target=destination/'versions'/version;target.mkdir(parents=True,exist_ok=False)
    source_hash=sha256((source/'mentors.sqlite3').read_bytes()).hexdigest()
    masters,domains,_=inputs(source/'mentors.sqlite3')
    schools={norm(m['institution']) for m in masters if classify_institution(m['institution'])[0]!='unknown'}
    fixes=[];unresolved=[];filled=[];conflicts=[]
    try:
        shutil.copytree(source/'attachments',target/'attachments')
        with closing(sqlite3.connect((source/'mentors.sqlite3').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as old, closing(sqlite3.connect(target/'mentors.sqlite3')) as db, closing(sqlite3.connect(queue.resolve().as_uri()+'?mode=ro',uri=True)) as q:
            old.backup(db);db.execute('pragma foreign_keys=on')
            with db:
                for m in masters:
                    if classify_institution(m['institution'])[0]!='unknown':continue
                    sources=m.get('identity_provenance',{}).get('sources',[]);raw=[]
                    for loc in sources:
                        row=db.execute('select raw_cells_json from review_workbook_rows where record_id=?',(loc['record_id'],)).fetchone()
                        if row:raw.append({**loc,'values':[c['value'] for c in json.loads(row[0])]})
                    fixed=repair_candidate(m,raw,schools) if raw and len(raw)==len(sources) else None
                    if not fixed:
                        unresolved.append({'mentor_id':m['id'],'institution':m['institution'],'reason':'insufficient_identity_evidence'})
                        m['identity_verification_status']='invalid_institution_quarantined'
                    else:
                        before={k:m[k] for k in ('institution','name','department')}
                        m['identity_before_column_fix']=before
                        m['institution'],m['name'],m['department']=fixed
                        fixes.append({'mentor_id':m['id'],'before':before,'after':list(fixed),'method':'documented_concatenated_workbook_permutation_and_known_school'})
                        db.executemany('update review_workbook_rows set institution=?,name=?,department=? where record_id=?',[(*fixed,loc['record_id']) for loc in sources])
                    cl=json.loads(db.execute('select classification from mentors where id=?',(m['id'],)).fetchone()[0])
                    cl.update(institution=m['institution'],name=m['name'],department=m['department'])
                    db.execute('update mentors set institution=?,name=?,normalized_name=?,department=?,body=?,classification=? where id=?',(m['institution'],m['name'],norm(m['name']),m['department'],canonical(m),canonical(cl),m['id']))
                owners=defaultdict(set)
                for mid,body in db.execute('select id,body from mentors'):
                    url=json.loads(body).get('official_profile')
                    if url:owners[url.split('#')[0].rstrip('/')].add(mid)
                verified=q.execute("select j.mentor_id,j.result from jobs j join homepage_search_scope s using(mentor_id) where j.status='verified' and s.scope='china'").fetchall()
                for mid,result in verified:
                    e=json.loads(result);m=json.loads(db.execute('select body from mentors where id=?',(mid,)).fetchone()[0])
                    if m.get('official_profile'):continue
                    if any(m.get(k)!=e.get(k) for k in ('institution','name','department')):
                        conflicts.append({'mentor_id':mid,'reason':'identity_changed'});continue
                    u=e['official_profile'].split('#')[0].rstrip('/')
                    if owners[u]-{mid}:conflicts.append({'mentor_id':mid,'reason':'homepage_shared','owners':sorted(owners[u])});continue
                    trusted=set(domains[m['institution']])
                    for proof in e.get('domain_evidence',[]):
                        if proof['school']==m['institution'] and domain_supported(m['institution'],proof['url'],proof['title'],proof['identity_evidence'],proof['domain']):trusted.add(proof['domain'])
                    if not accepted_page(m,e['official_profile'],e['page_title'],e['identity_evidence'],trusted):
                        conflicts.append({'mentor_id':mid,'reason':'evidence_not_revalidated'});continue
                    m['official_profile']=e['official_profile'];m.setdefault('homepage_evidence',[]).append(e);owners[u].add(mid)
                    cl=json.loads(db.execute('select classification from mentors where id=?',(mid,)).fetchone()[0]);cl['official_profile_present']=True
                    db.execute('update mentors set body=?,classification=? where id=?',(canonical(m),canonical(cl),mid));filled.append(mid)
                db.execute('update metadata set value=? where key=?',(canonical(version),'dataset_version'))
            assert db.execute('pragma integrity_check').fetchone()[0]=='ok' and not db.execute('pragma foreign_key_check').fetchall()
            assert db.execute('select count(*) from mentors').fetchone()==old.execute('select count(*) from mentors').fetchone()
            assert db.execute('select count(*) from review_workbook_rows').fetchone()[0]==234013
            for rid,body in old.execute('select id,body from records'):
                assert db.execute('select body from records where id=?',(rid,)).fetchone()==(body,)
            coverage=db.execute("select count(*),sum(coalesce(json_extract(body,'$.official_profile'),'')!='') from mentors").fetchone()
        report={'repaired_identities':len(fixes),'unresolved_quarantined_identities':len(unresolved),'added_homepages':len(filled),'homepage_conflicts':len(conflicts),'mentors':coverage[0],'with_homepages':coverage[1],'missing_homepages':coverage[0]-coverage[1],'source_sha256':source_hash}
        for name,data in [('reconciliation-report',report),('identity-column-fixes',fixes),('unresolved-identities',unresolved),('homepage-conflicts',conflicts)]:
            (target/(name+'.json')).write_text(canonical(data)+'\n',encoding='utf-8')
        manifest=json.loads((source/'manifest.json').read_text(encoding='utf-8'));manifest.update(dataset_version=version,database_sha256=sha256((target/'mentors.sqlite3').read_bytes()).hexdigest(),snapshot_exports=export_details(target),reconciliation=report)
        assert sha256((source/'mentors.sqlite3').read_bytes()).hexdigest()==source_hash
        (target/'manifest.json').write_text(canonical(manifest)+'\n',encoding='utf-8');print(canonical(report));return report
    except BaseException:
        (target/'manifest.json').unlink(missing_ok=True);(target/'BUILD_FAILED').write_text('Do not activate');raise


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__)
    for name in ('source','queue','destination'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--version',required=True);a=p.parse_args();build(a.source,a.queue,a.destination,a.version)
