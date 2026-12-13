from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
import re
from pathlib import Path
from uuid import uuid4, uuid5, NAMESPACE_URL
import sqlite3

from .schemas import Start, Notice, NoticePage, Job, Watch, Source


def now(): return datetime.now(timezone.utc).isoformat()

def dump(value): return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


class Conflict(ValueError): pass


class NoticeStore:
    def __init__(self, path: Path): self.path = Path(path)

    def init(self):
        if self.path.is_symlink() or self.path.parent.is_symlink(): raise ValueError('Invalid notice data path')
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600); os.close(fd); self.path.chmod(0o600)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS notice_jobs(id TEXT PRIMARY KEY,owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,status TEXT NOT NULL,body TEXT NOT NULL,UNIQUE(owner,request_id));
            CREATE TABLE IF NOT EXISTS notices(id TEXT PRIMARY KEY,owner TEXT NOT NULL,url TEXT NOT NULL,revision INTEGER NOT NULL,read_revision INTEGER NOT NULL DEFAULT 0,body TEXT NOT NULL,UNIQUE(owner,url));
            CREATE TABLE IF NOT EXISTS notice_versions(id TEXT NOT NULL,owner TEXT NOT NULL,revision INTEGER NOT NULL,body TEXT NOT NULL,PRIMARY KEY(id,revision));
            CREATE TABLE IF NOT EXISTS notice_publications(
                owner TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
                fingerprint TEXT, published_revision INTEGER NOT NULL,
                PRIMARY KEY(owner,id,revision));
            CREATE INDEX IF NOT EXISTS publication_history ON notice_publications(owner,id,published_revision,revision);
            CREATE TABLE IF NOT EXISTS notice_watches(id TEXT PRIMARY KEY,owner TEXT NOT NULL,body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS watch_requests(owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,body TEXT NOT NULL,PRIMARY KEY(owner,request_id));
            CREATE TABLE IF NOT EXISTS notice_imports(owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,project_id TEXT,body TEXT NOT NULL,PRIMARY KEY(owner,request_id));''')
            db.execute('CREATE TABLE IF NOT EXISTS notice_sections(owner TEXT NOT NULL,target TEXT NOT NULL,url TEXT NOT NULL,body TEXT NOT NULL,PRIMARY KEY(owner,target,url))')
            from .bulletins import init
            init(db)
            from .following import init as init_following
            init_following(db)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10); db.row_factory = sqlite3.Row
        try:
            with db: yield db
        finally: db.close()

    def _create(self, db, owner, payload, profile, watch_id=None):
        request = payload.model_dump(mode='json'); fingerprint = hashlib.sha256(dump(request).encode()).hexdigest()
        old = db.execute('SELECT * FROM notice_jobs WHERE owner=? AND request_id=?', (owner, str(payload.request_id))).fetchone()
        if old:
            if old['fingerprint'] != fingerprint: raise Conflict('NOTICE_REQUEST_CONFLICT')
            return json.loads(old['body']), True
        active = db.execute("SELECT owner FROM notice_jobs WHERE status IN ('queued','running')").fetchall()
        if len(active) >= 20 or sum(r['owner'] == owner for r in active) >= 2: raise Conflict('NOTICE_LIMIT_REACHED')
        job = dict(id=str(uuid4()), _owner=owner, _profile=profile, _state={}, request=request, status='queued', stage='queued', created_at=now(), updated_at=now(),
                   notice_ids=[], usage={'search_requests': 0, 'fetch_requests': 0, 'model_requests': 0, 'total_tokens': 0}, trace=[], warnings=[], error=None, cancel_requested=False, watch_id=watch_id)
        db.execute('INSERT INTO notice_jobs VALUES(?,?,?,?,?,?)', (job['id'], owner, str(payload.request_id), fingerprint, job['status'], dump(job)))
        return job, False

    def create(self, owner, payload, profile=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE'); return self._create(db, owner, payload, profile)

    def get(self, identifier, owner=None):
        with self.db() as db:
            row = db.execute('SELECT body FROM notice_jobs WHERE id=?' + (' AND owner=?' if owner else ''), (str(identifier), owner) if owner else (str(identifier),)).fetchone()
        return json.loads(row[0]) if row else None

    def jobs(self, owner):
        with self.db() as db: return [json.loads(r[0]) for r in db.execute('SELECT body FROM notice_jobs WHERE owner=? ORDER BY rowid DESC LIMIT 30', (owner,))]

    @staticmethod
    def section_target(criteria):
        # Discovery is independent of entry year but private to the exact search
        # identity. A college change must not inherit another college's source.
        return dump({'schools':criteria['schools'],'topic':criteria['topic']})

    def sections(self, owner, criteria):
        with self.db() as db:
            rows=db.execute('SELECT body FROM notice_sections WHERE owner=? AND target=? ORDER BY rowid DESC LIMIT 4',
                            (owner,self.section_target(criteria))).fetchall()
        return [json.loads(row[0]) for row in rows]

    def save_section(self, owner, criteria, section):
        with self.db() as db:
            db.execute('INSERT INTO notice_sections VALUES(?,?,?,?) ON CONFLICT(owner,target,url) DO UPDATE SET body=excluded.body',
                       (owner,self.section_target(criteria),section['url'],dump(section)))

    def save(self, job):
        with self.db() as db:
            only = (job.get('_follow') or {}).get('official_only')
            if only:
                # Serialize the cancellation check with the checkpoint write.
                db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT body FROM notice_jobs WHERE id=?', (job['id'],)).fetchone()
            if old and json.loads(old[0])['cancel_requested']: job['cancel_requested'] = True
            if only and job['cancel_requested'] and job['status'] in ('succeeded', 'partial'):
                job.update(status='cancelled', stage='stopped', error='CANCELLED')
            job['updated_at'] = now()
            db.execute('UPDATE notice_jobs SET status=?,body=? WHERE id=?', (job['status'], dump(job), job['id']))

    def claim(self, identifier):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT body FROM notice_jobs WHERE id=? AND status='queued'", (str(identifier),)).fetchone()
            if not row: return None
            job = json.loads(row[0]); job.update(status='running', stage='searching', updated_at=now())
            db.execute('UPDATE notice_jobs SET status=?,body=? WHERE id=?', (job['status'], dump(job), str(identifier)))
        return job

    def action(self, owner, identifier, resume=False):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT body FROM notice_jobs WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            if not row: return None
            job = json.loads(row[0])
            if resume:
                if not _can_resume(job):
                    raise Conflict('NOTICE_NOT_RESUMABLE')
                if job.get('_follow'):
                    current = db.execute('SELECT body FROM notice_follows WHERE owner=?', (owner,)).fetchone()
                    # A previous check cannot silently resume a different
                    # mode. Title alerts are recovered by /following/check.
                    if current and json.loads(current[0]).get('official_only'):
                        raise Conflict('NOTICE_NOT_RESUMABLE')
                active = db.execute("SELECT owner FROM notice_jobs WHERE status IN ('queued','running')").fetchall()
                if len(active) >= 20 or sum(r['owner'] == owner for r in active) >= 2: raise Conflict('NOTICE_LIMIT_REACHED')
                job.update(status='queued', stage='queued', error=None, cancel_requested=False)
            elif job['status'] in ('queued','running'):
                job['cancel_requested'] = True
                if job['status']=='queued': job.update(status='cancelled', stage='cancelled')
            job['updated_at'] = now(); db.execute('UPDATE notice_jobs SET status=?,body=? WHERE id=?', (job['status'],dump(job),str(identifier)))
        return job

    def recover(self):
        from .following import recover_pending_finishes, recover_running_follow
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            rows = db.execute("SELECT id,body FROM notice_jobs WHERE status='running'").fetchall()
            for row in rows:
                job=json.loads(row['body']);job.update(status='interrupted',stage='interrupted',error='NOTICE_INTERRUPTED',updated_at=now())
                recover_running_follow(db, job)
                db.execute('UPDATE notice_jobs SET status=?,body=? WHERE id=?', (job['status'], dump(job), row['id']))
            recover_pending_finishes(self, db)
        return len(rows)

    def queued_ids(self):
        with self.db() as db:return [r[0] for r in db.execute("SELECT id FROM notice_jobs WHERE status='queued'")]

    def notice(self, owner, identifier, revision=None, *, url=None):
        with self.db() as db:
            if revision is not None:
                row = db.execute('SELECT body FROM notice_versions WHERE owner=? AND id=? AND revision=?', (owner,str(identifier),revision)).fetchone()
                return json.loads(row[0]) if row else None
            row = db.execute('SELECT * FROM notices WHERE owner=? AND ' + ('url=?' if url else 'id=?'), (owner,url or str(identifier))).fetchone()
        if not row:return None
        result=json.loads(row['body']);result['unread']=row['read_revision']<row['revision'];return result

    def upsert(self, owner, source, data, warnings, profile_revision, facts=()):
        from .schemas import Extracted
        fingerprint = content_fingerprint(source)
        observed = source
        source={key:value for key,value in source.items() if not key.startswith('_')}
        fields = data.model_dump(mode='json') if isinstance(data,Extracted) else data
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT * FROM notices WHERE owner=? AND url=?',(owner,source['url'])).fetchone()
            previous=json.loads(old['body']) if old else None
            last = publication_for(db, owner, previous) if previous else None
            same = previous and same_publication(previous, observed, last, fingerprint)
            if same and previous['source']['sha256']==source['sha256'] and previous['profile_revision']==profile_revision:
                remember_fingerprint(db,owner,previous,fingerprint)
                previous['unread'] = old['read_revision'] < previous['revision']
                previous['last_seen_at']=now();db.execute('UPDATE notices SET body=? WHERE id=?',(dump(previous),old['id']));return previous,False
            critical = ('title','school','department','phase','entry_year','deadline_date','deadline_time','requirements')
            changed = [key for key in critical if previous and previous['data'].get(key)!=fields.get(key)]
            record = dict(id=previous['id'] if previous else str(uuid4()),revision=previous['revision']+1 if previous else 1,created_at=previous['created_at'] if previous else now(),last_seen_at=now(),
                data=fields,source=source,warnings=warnings,changed_fields=changed,matched_facts=[f.model_dump(mode='json') for f in facts if f.id in fields['profile_fact_ids']],unread=True,profile_revision=profile_revision,imported_project=previous.get('imported_project') if previous else None)
            # Keep the full extraction history. Only the publisher's changes
            # should produce new alerts, even when a PDF reader is upgraded.
            origin = record['revision']
            read_revision = old['read_revision'] if old else 0
            if same:
                origin = last['published_revision'] if last else previous['revision']
                if read_revision >= previous['revision']:
                    read_revision = record['revision']
                    record['unread'] = False
            db.execute('''INSERT INTO notices(id,owner,url,revision,read_revision,body) VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,read_revision=excluded.read_revision,body=excluded.body''',
                (record['id'],owner,source['url'],record['revision'],read_revision,dump(record)))
            db.execute('INSERT INTO notice_versions VALUES(?,?,?,?)',(record['id'],owner,record['revision'],dump(record)))
            db.execute('INSERT INTO notice_publications VALUES(?,?,?,?,?)',
                       (owner,record['id'],record['revision'],fingerprint,origin))
        return record,True

    def touch(self, owner, identifier, *, source=None, revision=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT body FROM notices WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if row:
                record=json.loads(row[0])
                if revision is not None and record['revision'] != revision:
                    return False
                fingerprint = content_fingerprint(source or {})
                if source and not same_publication(record, source, publication_for(db,owner,record), fingerprint):
                    return False
                remember_fingerprint(db,owner,record,fingerprint)
                record['last_seen_at']=now();db.execute('UPDATE notices SET body=? WHERE owner=? AND id=?',(dump(record),owner,str(identifier)))
                return True
        return False

    def list(self,owner,*,offset=0,limit=30,entry_year=None,include_unknown=True,query='',unread=False,phase=None):
        with self.db() as db:rows=db.execute('SELECT * FROM notices WHERE owner=? ORDER BY rowid DESC',(owner,)).fetchall()
        items=[]
        for row in rows:
            raw=json.loads(row['body']);raw['unread']=row['read_revision']<row['revision']
            if unread and not raw['unread']:continue
            if phase and raw['data']['phase']!=phase:continue
            if entry_year and raw['data']['entry_year']!=entry_year and not (include_unknown and raw['data']['entry_year'] is None):continue
            if query and query.casefold() not in ' '.join([raw['data'][k] for k in ('title','school','department','summary')]).casefold():continue
            items.append(public_notice(raw))
        return NoticePage(items=items[offset:offset+limit],total=len(items),offset=offset,limit=limit)

    def read_notice(self,owner,identifier):
        with self.db() as db:
            return db.execute('UPDATE notices SET read_revision=revision WHERE owner=? AND id=?',(owner,str(identifier))).rowcount>0

    def versions(self,owner,identifier):
        with self.db() as db:return [public_notice(json.loads(r[0])) for r in db.execute('SELECT body FROM notice_versions WHERE owner=? AND id=? ORDER BY revision DESC LIMIT 30',(owner,str(identifier)))]

    def watches(self,owner=None):
        with self.db() as db:
            rows=db.execute('SELECT owner,body FROM notice_watches'+(' WHERE owner=?' if owner else ''),(owner,) if owner else ()).fetchall()
        return [dict(json.loads(r['body']),_owner=r['owner']) for r in rows]

    def save_watch(self,owner,payload,profile,identifier=None):
        fingerprint=hashlib.sha256(dump({'id':str(identifier or ''),'payload':payload.model_dump(mode='json')}).encode()).hexdigest()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            replay=db.execute('SELECT fingerprint,body FROM watch_requests WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
            if replay:
                if replay['fingerprint']!=fingerprint:raise Conflict('NOTICE_REQUEST_CONFLICT')
                return json.loads(replay['body'])
            row=db.execute('SELECT body FROM notice_watches WHERE owner=? AND id=?',(owner,str(identifier))).fetchone() if identifier else None
            if identifier and not row:return None
            old=json.loads(row[0]) if row else None
            if old and old['revision']!=payload.expected_revision:raise Conflict('WATCH_REVISION_CONFLICT')
            if not old and db.execute('SELECT count(*) FROM notice_watches WHERE owner=?',(owner,)).fetchone()[0]>=5:raise Conflict('WATCH_LIMIT_REACHED')
            record=dict(id=old['id'] if old else str(uuid4()),revision=old['revision']+1 if old else 1,name=payload.name,criteria=payload.criteria.model_dump(mode='json'),interval_hours=payload.interval_hours,enabled=payload.enabled,
                next_run_at=(datetime.now(timezone.utc)+timedelta(hours=payload.interval_hours)).isoformat(),last_job_id=old['last_job_id'] if old else None,last_error=None,_profile=profile)
            db.execute('INSERT INTO notice_watches VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(record['id'],owner,dump(record)))
            db.execute('INSERT INTO watch_requests VALUES(?,?,?,?)',(owner,str(payload.request_id),fingerprint,dump(record)))
        return record

    def due(self,instant=None,only_owner=None):
        instant=instant or datetime.now(timezone.utc);ids=[]
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute('SELECT * FROM notice_watches'+(' WHERE owner=?' if only_owner else ''),(only_owner,) if only_owner else ()).fetchall()
            for row in rows:
                watch=json.loads(row['body'])
                if not watch['enabled'] or datetime.fromisoformat(watch['next_run_at'])>instant:continue
                last=db.execute('SELECT status FROM notice_jobs WHERE id=?',(watch['last_job_id'],)).fetchone()
                if last and last[0] in ('queued','running'):
                    watch['next_run_at']=(instant+timedelta(minutes=5)).isoformat();watch['last_error']='PREVIOUS_CHECK_ACTIVE'
                else:
                    payload=Start(request_id=uuid5(NAMESPACE_URL,watch['id']+':'+watch['next_run_at']),criteria=watch['criteria'])
                    try:
                        job,_=self._create(db,row['owner'],payload,watch.get('_profile'),watch['id']);ids.append(job['id'])
                        watch.update(last_job_id=job['id'],last_error=None,next_run_at=(instant+timedelta(hours=watch['interval_hours'])).isoformat())
                    except Conflict:
                        watch.update(last_error='NOTICE_LIMIT_REACHED',next_run_at=(instant+timedelta(minutes=5)).isoformat())
                db.execute('UPDATE notice_watches SET body=? WHERE id=?',(dump(watch),watch['id']))
        return ids

    def watch_finished(self,job):
        if not job.get('watch_id'):return
        with self.db() as db:
            row=db.execute('SELECT body FROM notice_watches WHERE id=? AND owner=?',(job['watch_id'],job['_owner'])).fetchone()
            if row:
                watch=json.loads(row[0]);watch['last_error']=job.get('error')
                if job.get('error') in ('MODEL_QUOTA_OR_AUTH','MODEL_QUOTA','MODEL_NOT_CONFIGURED') and watch['enabled']:
                    watch['enabled']=False;watch['revision']+=1
                db.execute('UPDATE notice_watches SET body=? WHERE id=?',(dump(watch),watch['id']))


def content_fingerprint(source):
    value = source.get('_content_fingerprint')
    return value if isinstance(value,str) and re.fullmatch(r'[0-9a-f]{64}',value) else None


def publication_for(db,owner,record):
    return db.execute('''SELECT fingerprint,published_revision FROM notice_publications
        WHERE owner=? AND id=? AND revision=?''',(owner,record['id'],record['revision'])).fetchone()


def remember_fingerprint(db,owner,record,fingerprint):
    if fingerprint:
        db.execute('''INSERT INTO notice_publications VALUES(?,?,?,?,?)
            ON CONFLICT(owner,id,revision) DO UPDATE SET fingerprint=excluded.fingerprint
            WHERE notice_publications.fingerprint IS NULL''',
            (owner,record['id'],record['revision'],fingerprint,record['revision']))


def same_publication(previous,source,last,fingerprint):
    if previous['source']['title'] != source['title']:
        # Some sites alternate "notice" and "notice | university" templates.
        # Never infer equivalence for a PDF, truncated page, or changed body.
        old, info = previous['source'], previous['data']
        if (not last or not last['fingerprint'] or not fingerprint
                or source.get('_discovery', {}).get('kind') not in ('detail', 'unknown')
                or old['sha256'] != source['sha256'] or old['text_truncated'] or source['text_truncated']
                or '附件原文（' in source['text'] or '[PDF附件]' in source['text']):
            return False
        school, unit = info['school'], info.get('department') or ''
        labels = '|'.join(re.escape(v) for v in (school, unit, school + unit) if v)
        pattern = re.escape(info['title']) + rf'(?:\s*[-|｜—]\s*(?:{labels}))?'
        return all(re.fullmatch(pattern, page['title']) for page in (old, source))
    # An optional PDF missing from the first extraction is additional
    # evidence, not a new announcement. Require an identical HTML body,
    # including links, and unchanged text for every previously read PDF.
    old = previous['source']
    if ('OFFICIAL_PDF_UNREADABLE' in previous.get('warnings', ()) and old.get('text_truncated')
            and not source.get('text_truncated') and fingerprint):
        old_body, *old_docs = old['text'].split('\n附件原文（')
        body, *docs = source['text'].split('\n附件原文（')
        if old_body == body and len(docs) > len(old_docs) and all(doc in docs for doc in old_docs):
            return True
    # A changed page past the extraction limit is invisible to the text hash.
    if last and last['fingerprint'] and fingerprint:
        return last['fingerprint'] == fingerprint
    return previous['source']['sha256'] == source['sha256']


def _restore_explicit_cutoff(notice, source):
    """Older extractions discarded dates expressed as 请于…前登录. Keep the archive immutable."""
    if ('DEADLINE_DATE_REQUIRES_REVIEW' not in notice.warnings
            or notice.data.deadline_date or notice.data.deadline_time):
        return
    from .service import before_deadline, compact
    quote = compact(notice.data.deadline_quote)
    match = re.match(r'请(?:申请人)?于(\d{4})年(\d{1,2})月(\d{1,2})日'
                     r'(\d{1,2})(?:[:：](\d{2})|[点时]整?)前(?:登录|点击|报名|提交|完成|填报)', quote)
    if not match or re.search(r'\d{1,2}[月日:：时点]', quote[match.end():]):
        return
    try:
        cutoff = datetime(*(int(n or 0) for n in match.groups()))
    except ValueError:
        return
    if before_deadline(cutoff.date(), quote) and quote in compact(source.get('text')):
        notice.data.deadline_date = cutoff.date()
        notice.data.deadline_time = cutoff.strftime('%H:%M')
        notice.warnings.remove('DEADLINE_DATE_REQUIRES_REVIEW')


def public_notice(record):
    notice = Notice(**{key:record.get(key) for key in Notice.model_fields if key not in ('source','imported_project')},source={key:record['source'][key] for key in Source.model_fields},imported_project=record.get('imported_project'))
    _restore_explicit_cutoff(notice, record['source'])
    return notice


def _can_resume(job):
    if job.get('_follow', {}).get('official_only'):
        return False
    # A paused subscription must be re-enabled through its own settings.
    # A stale run has already been finalized and cannot deliver its backlog.
    if (job.get('_follow') or job.get('watch_id')) and job.get('error') in (
            'MODEL_QUOTA', 'MODEL_QUOTA_OR_AUTH', 'MODEL_NOT_CONFIGURED', 'MODEL_INSUFFICIENT_BALANCE',
            'MODEL_RATE_LIMITED'):
        return False
    return (job['status'] in ('failed', 'interrupted')
            and job['usage']['model_requests'] < job['request']['criteria']['max_pages'] * 2)


def public_job(job):
    return Job(**{key:job[key] for key in Job.model_fields if key not in ('source_count','can_resume')},source_count=len(job['_state'].get('sources',{})),can_resume=_can_resume(job))


def public_watch(watch):return Watch(**{key:watch[key] for key in Watch.model_fields})
