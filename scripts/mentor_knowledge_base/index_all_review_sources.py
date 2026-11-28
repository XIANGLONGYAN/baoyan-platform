"""Index source statements by complete identity; no official verification claimed."""
from collections import defaultdict, Counter
from contextlib import closing
from hashlib import sha256
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
from import_review_bodies import canonical, norm, body_hash, privacy_flags, export_details
from homepage_search_scope import classify_institution
from baoyan.modules.mentor_matching.library.importer import normalize


def index_reviews(db, *, approvals=None, release=False):
    approvals = approvals or []
    if release and not approvals:
        raise ValueError("Release requires per-record approvals")
    approved = {}
    for approval in approvals:
        key = approval.get("record_id")
        if not key or key in approved or not approval.get("reviewer", "").strip() or not approval.get("identity_evidence", "").strip() or approval.get("content_checked") is not True or approval.get("permission") != "authenticated_display":
            raise ValueError("Invalid or duplicate per-record approval")
        approved[key] = approval
    masters={m['id']:m for m in (json.loads(b) for b, in db.execute('select body from mentors'))}
    identities=defaultdict(list)
    for mid,m in masters.items():
        if m.get('identity_verification_status')=='invalid_institution_quarantined':continue
        identities[tuple(norm(m.get(k)) for k in ('institution','name','department'))].append(mid)
    existing_locations=defaultdict(set)
    bodies=defaultdict(set)
    for rid,mid,body in db.execute("select id,mentor_id,body from records where kind='reviews'"):
        r=json.loads(body)
        for source in r.get('source_record_ids',[]):existing_locations[source].add(rid)
        if r.get('text'):bodies[(mid,body_hash(r['text']))].add(rid)
    groups=defaultdict(list);unresolved=Counter();created=0
    def isolate(rid,reason):
        unresolved[reason]+=1
        db.execute("update review_workbook_rows set mentor_id=NULL,review_record_id=NULL,association_status='isolated',display_permission='identity_quarantine' where record_id=?",(rid,))
    for rid,s,n,d,text,h,file,sheet,row,raw,issues in db.execute('select record_id,institution,name,department,text,body_sha256,file,sheet,physical_row,raw_cells_json,original_issues_json from review_workbook_rows'):
        if body_hash(text)!=h:raise ValueError('Archived body hash mismatch: '+rid)
        identity=tuple(map(norm,(s,n,d)))
        if not all(identity):isolate(rid,'missing_identity_fields');continue
        if classify_institution(identity[0])[0]=='unknown':isolate(rid,'malformed_institution');continue
        candidates=identities.get(identity,[])
        if len(candidates)>1:
            # Only resolve previously marked corrected duplicates to their sole original identity.
            originals=[mid for mid in candidates if masters[mid].get('identity_verification_status')!='corrected_duplicate_pending_merge']
            if len(originals)!=1:isolate(rid,'multiple_identity_candidates');continue
            candidates=originals
        if not candidates:
            mid='S'+sha256(canonical(identity).encode()).hexdigest()[:24]
            if mid in masters:raise ValueError('ID collision')
            m={'id':mid,'institution':s,'name':n,'department':d,'title':'','domain':'','directions':'','education':'','career':'','honors':'','official_profile':'','institution_type':'','additional_sources':[],
               'schema_version':2,'batch':'all-review-source-index','admissions_status':'not_checked',
               'identity_verification_status':'review_attachment_only_unverified',
               'limitations':'身份来自评价附件，尚未官网核验；非已确认的任职或招生事实。','review_evidence':{'sources':[]}}
            cl={'mentor_id':mid,'name':n,'institution':s,'department':d,'discipline_groups':[],'discipline_tags':[],'official_profile_present':False,'research_direction_present':False,'review_index_count':0,'admissions_status':'not_checked'}
            db.execute('insert into mentors values(?,?,?,?,?,?,?,?,?)',(mid,n,normalize(n),s,d,'unknown',None,canonical(m),canonical(cl)))
            masters[mid]=m;identities[identity]=[mid];candidates=[mid];created+=1
        groups[(candidates[0],h)].append({'record_id':rid,'text':text,'file':file,'sheet':sheet,'row':row,'issues':json.loads(issues)})
    changed=0;added=0;cross=0;affected=set()
    hash_owners=defaultdict(set)
    for mid,h in groups:hash_owners[h].add(mid)
    for group_number,((mid,h),sources) in enumerate(sorted(groups.items()),1):
        if group_number % 10000 == 0:print(canonical({'processed_groups':group_number,'total_groups':len(groups)}),flush=True)
        matches=set(bodies.get((mid,h),set()))
        for s in sources:matches.update(existing_locations.get(s['record_id'],set()))
        records=[]
        for rid in sorted(matches):
            row=db.execute('select mentor_id,body from records where id=?',(rid,)).fetchone()
            if row[0]!=mid:continue
            value=json.loads(row[1])
            if value.get('text') and body_hash(value['text'])!=h:continue
            records.append((rid,value))
        if records:rid,value=records[0]
        else:rid='source-review-'+sha256((mid+'|'+h).encode()).hexdigest();value={'mentor_id':mid,'source':'private_workbook_batch','source_review_id':rid};added+=1
        previous=canonical(value);locs={canonical(x):x for x in value.get('source_locations',[])}
        for s in sources:
            location={k:s[k] for k in ('file','sheet','row')};location['url']='attachments/'+s['file'];locs[canonical(location)]=location
        flags=privacy_flags(sources[0]['text']);is_cross=len(hash_owners[h])>1
        cross+=is_cross
        display = release and all(s['record_id'] in approved and approved[s['record_id']].get('mentor_id') == mid and approved[s['record_id']].get('body_sha256') == h for s in sources)
        permission = 'authenticated_display' if display else 'withheld'
        value.update(text=sources[0]['text'],content_status='body_available',display_permission=permission,statement_type='anonymous_source_statement',review_date=value.get('review_date'),
            privacy_flags=flags,privacy_notice='含隐私信息，请勿传播或用于联系个人' if flags else None,
            source_locations=list(locs.values()),source_record_ids=sorted({s['record_id'] for s in sources}|set(value.get('source_record_ids',[]))),
            same_text_other_identities=is_cross,identity_match_method='exact_school_name_department', approval_evidence=[approved[s['record_id']] for s in sources] if display else [])
        if canonical(value)!=previous:
            db.execute('insert or replace into records values(?,?,?,?)',(rid,'reviews',mid,canonical(value)));changed+=1
        db.executemany("update review_workbook_rows set mentor_id=?,review_record_id=?,association_status='linked',display_permission=? where record_id=?",[(mid,rid,permission,s['record_id']) for s in sources]);affected.add(mid)
    for mid in affected:
        m=masters[mid];count=db.execute("select count(*) from records where kind='reviews' and mentor_id=?",(mid,)).fetchone()[0]
        m.setdefault('review_evidence',{}).update(status='indexed_with_body',indexed_review_count=count,message='匿名评价为来源陈述，身份按学校姓名院系关联，未自动完成官网核验。')
        cl=json.loads(db.execute('select classification from mentors where id=?',(mid,)).fetchone()[0]);cl['review_index_count']=count
        db.execute('update mentors set body=?,classification=? where id=?',(canonical(m),canonical(cl),mid))
    return {'added_mentor_source_identities':created,'added_review_records':added,'changed_reviews':changed,'indexed_body_groups':len(groups),'indexed_mentors':len(affected),'cross_identity_text_groups_marked':cross,'unresolved_rows':dict(unresolved)}


def build(source,destination,version, *, approvals=None, release=False):
    import re
    if not re.fullmatch('[A-Za-z0-9_-]{1,80}',version):raise ValueError('Invalid version')
    target=destination/'versions'/version;target.mkdir(parents=True,exist_ok=False)
    try:
        shutil.copytree(source/'attachments',target/'attachments')
        with closing(sqlite3.connect((source/'mentors.sqlite3').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as old, closing(sqlite3.connect(target/'mentors.sqlite3')) as db:
            old.backup(db);db.execute('pragma foreign_keys=on');db.execute('create index if not exists review_raw_mentor on review_workbook_rows(mentor_id)')
            db.execute('create index if not exists review_raw_review on review_workbook_rows(review_record_id)')
            with db:
                report=index_reviews(db, approvals=approvals, release=release)
                totals={'mentors':db.execute('select count(*) from mentors').fetchone()[0],**dict(db.execute('select kind,count(*) from records group by kind'))}
                db.execute('update metadata set value=? where key=?',(canonical(version),'dataset_version'));db.execute('update metadata set value=? where key=?',(canonical(totals),'counts'))
            if db.execute('pragma integrity_check').fetchone()[0]!='ok' or db.execute('pragma foreign_key_check').fetchall():raise ValueError('Integrity check failed')
            report.update(total_mentors=totals['mentors'],archive_status=dict(db.execute('select association_status,count(*) from review_workbook_rows group by association_status')))
            if sum(report['archive_status'].values())!=old.execute('select count(*) from review_workbook_rows').fetchone()[0]:raise ValueError('Archive row count changed')
            if not all(db.execute('select 1 from mentors where id=?',(mid,)).fetchone() for mid, in old.execute('select id from mentors')):raise ValueError('Old mentor lost')
        m=json.loads((source/'manifest.json').read_text(encoding='utf-8'));m.update(dataset_version=version,counts=totals,database_sha256=sha256((target/'mentors.sqlite3').read_bytes()).hexdigest(),snapshot_exports=export_details(target),all_source_index=report)
        (target/'all-source-index-report.json').write_text(canonical(report)+'\n',encoding='utf-8');(target/'manifest.json').write_text(canonical(m)+'\n',encoding='utf-8');print(canonical(report))
    except BaseException:
        (target/'manifest.json').unlink(missing_ok=True);(target/'BUILD_FAILED').write_text('Do not activate');raise


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__)
    for k in ('source','destination'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--version',required=True)
    p.add_argument('--approvals',type=Path)
    p.add_argument('--release',action='store_true')
    a=p.parse_args()
    approvals=json.loads(a.approvals.read_text(encoding='utf-8')) if a.approvals else None
    build(a.source,a.destination,a.version,approvals=approvals,release=a.release)
