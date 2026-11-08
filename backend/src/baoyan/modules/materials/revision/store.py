from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
import hashlib,json,os,sqlite3
from .schemas import Job

def now():return datetime.now(timezone.utc).isoformat()
def dump(data):return json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':'))
class Conflict(ValueError):pass

class RevisionStore:
    def __init__(self,path):self.path=Path(path)
    def init(self):
        if self.path.is_symlink() or self.path.parent.is_symlink():raise ValueError('Invalid revision path')
        self.path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        fd=os.open(self.path,os.O_CREAT|os.O_WRONLY,0o600);os.close(fd);self.path.chmod(0o600)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS revision_jobs(id TEXT PRIMARY KEY,owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,status TEXT NOT NULL,body TEXT NOT NULL,UNIQUE(owner,request_id))')
            db.execute('CREATE TABLE IF NOT EXISTS revision_applies(owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,job_id TEXT NOT NULL,frozen TEXT NOT NULL,PRIMARY KEY(owner,request_id))')
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=10);db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()
    def fingerprint(self,value):return hashlib.sha256(dump(value).encode()).hexdigest()
    def replay(self,owner,payload):
        with self.db() as db:row=db.execute('SELECT * FROM revision_jobs WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
        if not row:return None
        if row['fingerprint']!=self.fingerprint(payload.model_dump(mode='json')):raise Conflict('REVISION_REQUEST_CONFLICT')
        return json.loads(row['body'])
    def limits(self,db,owner):
        active=db.execute("SELECT owner FROM revision_jobs WHERE status IN ('queued','running')").fetchall()
        if len(active)>=20 or sum(r[0]==owner for r in active)>=2:raise Conflict('REVISION_LIMIT_REACHED')
    def create(self,owner,payload,source,profile,blocks,evidence):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT * FROM revision_jobs WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
            if old:
                if old['fingerprint']!=self.fingerprint(payload.model_dump(mode='json')):raise Conflict('REVISION_REQUEST_CONFLICT')
                return json.loads(old['body']),True
            self.limits(db,owner)
            if db.execute('SELECT count(*) FROM revision_jobs WHERE owner=?',(owner,)).fetchone()[0]>=100:raise Conflict('REVISION_HISTORY_LIMIT')
            job=dict(id=str(uuid4()),_owner=owner,_source=source,_profile=profile,_attempts=0,request=payload.model_dump(mode='json'),revision=1,status='queued',stage='queued',created_at=now(),updated_at=now(),title=source['title'],original_body=source['body'],profile_hash=profile['profile_hash'],source_reviewed=source['reviewed'],blocks=blocks,evidence=evidence,suggestions=[],questions=[],usage={'model_requests':0,'total_tokens':0},error=None,cancel_requested=False)
            db.execute('INSERT INTO revision_jobs VALUES(?,?,?,?,?,?)',(job['id'],owner,str(payload.request_id),self.fingerprint(payload.model_dump(mode='json')),'queued',dump(job)))
        return job,False
    def get(self,identifier,owner=None):
        with self.db() as db:row=db.execute('SELECT body FROM revision_jobs WHERE id=?'+(' AND owner=?' if owner else ''),(str(identifier),owner) if owner else (str(identifier),)).fetchone()
        return json.loads(row[0]) if row else None
    def list(self,owner):
        with self.db() as db:return [json.loads(r[0]) for r in db.execute('SELECT body FROM revision_jobs WHERE owner=? ORDER BY rowid DESC LIMIT 50',(owner,))]
    def _save(self,db,job):
        job['updated_at']=now();db.execute('UPDATE revision_jobs SET status=?,body=? WHERE id=?',(job['status'],dump(job),job['id']))
    def save(self,job):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT body FROM revision_jobs WHERE id=?',(job['id'],)).fetchone()
            if old and json.loads(old[0])['cancel_requested']:job['cancel_requested']=True
            job['revision']+=1;self._save(db,job)
    def claim(self,identifier):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute("SELECT body FROM revision_jobs WHERE id=? AND status='queued'",(str(identifier),)).fetchone()
            if not row:return None
            job=json.loads(row[0]);job.update(status='running',stage='analyzing',error=None);job['revision']+=1;self._save(db,job)
        return job
    def action(self,owner,identifier,resume=False):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT body FROM revision_jobs WHERE id=? AND owner=?',(str(identifier),owner)).fetchone()
            if not row:return None
            job=json.loads(row[0])
            if resume:
                if job['status'] not in ('failed','interrupted','cancelled') or job['_attempts']>=2:raise Conflict('REVISION_NOT_RESUMABLE')
                self.limits(db,owner);job.update(status='queued',stage='queued',error=None,cancel_requested=False)
            elif job['status'] in ('queued','running'):
                job['cancel_requested']=True
                if job['status']=='queued':job.update(status='cancelled',stage='cancelled')
            job['revision']+=1;self._save(db,job)
        return job
    def choice(self,owner,identifier,suggestion_id,payload):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT body FROM revision_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not row:return None
            job=json.loads(row[0])
            if job['status'] in ('queued','running'):raise Conflict('REVISION_BUSY')
            if job['revision']!=payload.expected_revision:raise Conflict('REVISION_VERSION_CONFLICT')
            suggestion=next((s for s in job['suggestions'] if s['id']==str(suggestion_id)),None)
            if not suggestion:return None
            if payload.decision=='accepted' and not payload.facts_confirmed:raise Conflict('REVISION_FACTS_CONFIRM_REQUIRED')
            suggestion.update(decision=payload.decision,edited_replacement=payload.edited_replacement)
            job['revision']+=1;self._save(db,job)
        return job
    def freeze(self,owner,identifier,payload,build):
        fingerprint=self.fingerprint({'job_id':str(identifier),'request':payload.model_dump(mode='json')})
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT * FROM revision_applies WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
            if row:
                if row['fingerprint']!=fingerprint:raise Conflict('REVISION_REQUEST_CONFLICT')
                return json.loads(row['frozen'])
            row=db.execute('SELECT body FROM revision_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not row:return None
            job=json.loads(row[0])
            if job['status'] in ('queued','running'):raise Conflict('REVISION_BUSY')
            if job['revision']!=payload.expected_revision:raise Conflict('REVISION_VERSION_CONFLICT')
            frozen=build(job)
            db.execute('INSERT INTO revision_applies VALUES(?,?,?,?,?)',(owner,str(payload.request_id),fingerprint,str(identifier),dump(frozen)))
        return frozen
    def recover(self):
        with self.db() as db:
            rows=db.execute("SELECT body FROM revision_jobs WHERE status='running'").fetchall()
            for row in rows:
                job=json.loads(row[0]);job.update(status='interrupted',stage='interrupted',error='REVISION_INTERRUPTED');job['revision']+=1;self._save(db,job)
        return len(rows)
    def queued_ids(self):
        with self.db() as db:return [r[0] for r in db.execute("SELECT id FROM revision_jobs WHERE status='queued'")]
    def public(self,job):return Job(**{k:job[k] for k in Job.model_fields if k!='can_resume'},can_resume=job['status'] in ('failed','interrupted','cancelled') and job['_attempts']<2)
    def delete(self,owner,identifier):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT status FROM revision_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not row:return False
            if row[0] in ('queued','running'):raise Conflict('REVISION_BUSY')
            db.execute('DELETE FROM revision_applies WHERE owner=? AND job_id=?',(owner,str(identifier)))
            db.execute('DELETE FROM revision_jobs WHERE owner=? AND id=?',(owner,str(identifier)))
        return True
