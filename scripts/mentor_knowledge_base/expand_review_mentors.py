"""User-authorized provisional mentor expansion from review identities."""
import argparse
from collections import defaultdict, Counter
from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3

from audit_review_identity_reasons import classify
from import_review_bodies import norm, canonical, export_details, annotate_archive_privacy


def expansion(db):
    exact, sn, nd = defaultdict(list), defaultdict(list), defaultdict(list)
    for mid,s,n,d in db.execute('select id,institution,name,department from mentors'):
        s,n,d=map(norm,(s,n,d));exact[(s,n,d)].append(mid);sn[(s,n)].append(mid);nd[(n,d)].append(mid)
    groups=defaultdict(list)
    for rid,s,n,d,file,sheet,physical in db.execute('select record_id,institution,name,department,file,sheet,physical_row from review_workbook_rows'):
        s,n,d=map(norm,(s,n,d))
        if classify(s,n,d,exact,sn,nd)=='no_matching_identity_candidate':
            groups[(s,n,d)].append({'record_id':rid,'file':file,'sheet':sheet,'row':physical})
    added=[]
    for (s,n,d),sources in sorted(groups.items()):
        mid='R'+sha256(canonical([s,n,d]).encode()).hexdigest()[:24]
        mentor={'id':mid,'name':n,'institution':s,'department':d,'institution_type':'',
                'title':'','domain':'','directions':'','education':'','career':'','honors':'','official_profile':'',
                'schema_version':2,'batch':'user-approved-review-identity-expansion','admissions_status':'not_checked',
                'identity_verification_status':'review_attachment_only_unverified',
                'limitations':'学校、姓名、院系来自评价附件；身份和当前任职尚未官网核验。不得据此推断研究方向或招生资格。',
                'additional_sources':[],
                'review_evidence':{'status':'source_identity_pending_link','indexed_review_count':0,'sources':[],
                                   'message':'评价附件身份档案，评价正文关联另行按规则核对'},
                'identity_provenance':{'method':'user_authorized_school_name_department','sources':sources}}
        classification={'mentor_id':mid,'name':n,'institution':s,'department':d,'discipline_groups':[],
                        'discipline_tags':[],'official_profile_present':False,'research_direction_present':False,
                        'review_index_count':0,'admissions_status':'not_checked'}
        db.execute('insert into mentors values(?,?,?,?,?,?,?,?,?)',(mid,n,norm(n),s,d,'unknown',None,canonical(mentor),canonical(classification)))
        # Identity-only association; review_record_id stays null for conflict prose.
        db.executemany("update review_workbook_rows set mentor_id=? where record_id=?",[(mid,r['record_id']) for r in sources])
        added.append(mid)
    return added


def write_manual_review(db,path):
    db.execute('CREATE INDEX IF NOT EXISTS review_workbook_mentor ON review_workbook_rows(mentor_id)')
    groups=defaultdict(list)
    for mid,s,n,d,body in db.execute('select id,institution,name,department,body from mentors'):
        m=json.loads(body)
        if m.get('batch')=='user-approved-review-identity-expansion':groups[(norm(s),norm(n))].append(m)
    fields=['审核组','导师ID','学校','姓名','院系','来源行数','不同正文数','示例文件','示例工作表','示例物理行',
            '审核决定_待审保留删除合并','合并到导师ID','核对依据','备注']
    rows=[]
    for (s,n),mentors in sorted(groups.items()):
        if len({norm(m['department']) for m in mentors})<2:continue
        gid=sha256(canonical([s,n]).encode()).hexdigest()[:16]
        for m in mentors:
            sources=m['identity_provenance']['sources'];sample=sources[0]
            count=db.execute('select count(distinct body_sha256) from review_workbook_rows where mentor_id=?',(m['id'],)).fetchone()[0]
            rows.append([gid,m['id'],s,n,m['department'],len(sources),count,sample['file'],sample['sheet'],sample['row'],
                         '待审','','','身份来自评价附件，尚未官网核验'])
    def safe(v):
        v=str(v)
        return "'"+v if v.startswith(('=','+','-','@')) else v
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow(fields);writer.writerows([[safe(v) for v in row] for row in rows])
    return {'manual_review_groups':len({r[0] for r in rows}),'manual_review_profile_rows':len(rows)}


def build(source,destination,version):
    import re
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',version):raise ValueError('Invalid version')
    original=sha256((source/'mentors.sqlite3').read_bytes()).hexdigest()
    target=destination/'versions'/version;target.mkdir(parents=True,exist_ok=False)
    try:
        shutil.copytree(source/'attachments',target/'attachments')
        with closing(sqlite3.connect((source/'mentors.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as old:
            with closing(sqlite3.connect(target/'mentors.sqlite3')) as db:
                old.backup(db);db.execute('pragma foreign_keys=on')
                before=db.execute('select count(*) from mentors').fetchone()[0]
                with db:
                    added=expansion(db)
                    if expansion(db):raise ValueError('Expansion replay created mentors')
                    annotate_archive_privacy(db)
                    db.execute('update metadata set value=? where key=?',(canonical(version),'dataset_version'))
                    totals={'mentors':before+len(added),**dict(db.execute('select kind,count(*) from records group by kind'))}
                    db.execute('update metadata set value=? where key=?',(canonical(totals),'counts'))
                if db.execute('pragma integrity_check').fetchone()[0]!='ok' or db.execute('pragma foreign_key_check').fetchall():raise ValueError('Integrity failed')
                for mid,body,cl in old.execute('select id,body,classification from mentors'):
                    if db.execute('select body,classification from mentors where id=?',(mid,)).fetchone()!=(body,cl):raise ValueError('Old mentor changed')
                for rid,body in old.execute('select id,body from records'):
                    if db.execute('select body from records where id=?',(rid,)).fetchone()!=(body,):raise ValueError('Old evidence changed')
                review=write_manual_review(db,target/'同校同名不同院系_人工审核.csv')
                report={'previous_mentors':before,'added_mentors':len(added),'total_mentors':before+len(added),
                        'replay_added':0,'old_records_unchanged':True,**review,
                        'body_rows':db.execute('select count(*) from review_workbook_rows').fetchone()[0],
                        'new_identity_source_rows':db.execute("select count(*) from review_workbook_rows where mentor_id like 'R%'").fetchone()[0]}
        if original!=sha256((source/'mentors.sqlite3').read_bytes()).hexdigest():raise ValueError('Source changed')
        manifest=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
        manifest.update(dataset_version=version,counts=totals,database_sha256=sha256((target/'mentors.sqlite3').read_bytes()).hexdigest(),
                        snapshot_exports=export_details(target),review_identity_expansion=report)
        (target/'expansion-report.json').write_text(canonical(report)+'\n',encoding='utf-8')
        (target/'manifest.json').write_text(canonical(manifest)+'\n',encoding='utf-8')
        print(canonical(report));return report
    except BaseException:
        (target/'manifest.json').unlink(missing_ok=True)
        (target/'BUILD_FAILED').write_text('Do not activate',encoding='utf-8');raise


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__)
    for name in ('source','destination'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--version',required=True);a=p.parse_args();build(a.source,a.destination,a.version)
