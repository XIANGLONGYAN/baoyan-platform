from contextlib import contextmanager
from datetime import datetime,timezone
import calendar,hashlib,json,os,sqlite3
from pathlib import Path
from uuid import uuid4
from .schemas import Job
from baoyan.modules.profile_intake.context import profile_facts
from baoyan.modules.profile_intake.schemas import ProfileRead

def now():return datetime.now(timezone.utc).isoformat()
def dump(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
class Conflict(ValueError):pass

class OutreachStore:
    def __init__(self,path):self.path=Path(path)
    def init(self):
        if self.path.is_symlink() or self.path.parent.is_symlink():raise ValueError('Invalid private outreach path')
        self.path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        fd=os.open(self.path,os.O_CREAT|os.O_WRONLY,0o600);os.close(fd);self.path.chmod(0o600)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS outreach_adoptions(owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,job_id TEXT NOT NULL,prepared TEXT NOT NULL,project_id TEXT,revision INTEGER,PRIMARY KEY(owner,request_id))')
            db.execute('CREATE TABLE IF NOT EXISTS outreach_jobs(id TEXT PRIMARY KEY,owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,status TEXT NOT NULL,body TEXT NOT NULL,UNIQUE(owner,request_id))')
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=10);db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()
    def fingerprint(self,payload):return hashlib.sha256(dump({k:v for k,v in payload.model_dump(mode='json').items() if k!='intent_id' or v is not None}).encode()).hexdigest()
    def replay(self,owner,payload):
        with self.db() as db:row=db.execute('SELECT * FROM outreach_jobs WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
        if not row:return None
        if row['fingerprint']!=self.fingerprint(payload):raise Conflict('OUTREACH_REQUEST_CONFLICT')
        return json.loads(row['body'])
    def limits(self,db,owner):
        active=db.execute("SELECT owner FROM outreach_jobs WHERE status IN ('queued','running')").fetchall()
        if len(active)>=20 or sum(r[0]==owner for r in active)>=2:raise Conflict('OUTREACH_LIMIT_REACHED')
    def create(self,owner,payload,profile,target,sources):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT * FROM outreach_jobs WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
            if old:
                if old['fingerprint']!=self.fingerprint(payload):raise Conflict('OUTREACH_REQUEST_CONFLICT')
                return json.loads(old['body']),True
            self.limits(db,owner)
            if db.execute('SELECT count(*) FROM outreach_jobs WHERE owner=?',(owner,)).fetchone()[0]>=100:raise Conflict('OUTREACH_HISTORY_LIMIT')
            today=datetime.now(timezone.utc).date();year=today.year-3;start=today.replace(year=year,day=min(today.day,calendar.monthrange(year,today.month)[1]))
            job=dict(id=str(uuid4()),_owner=owner,_profile=profile,_state={'searches':{},'fetches':{},'refs':[],'model_attempts':0},request=payload.model_dump(mode='json'),status='queued',stage='queued',created_at=now(),updated_at=now(),target=target,profile_facts=[f.model_dump() for f in profile_facts(ProfileRead.model_validate(profile))] if profile else [],profile_hash=profile['profile_hash'] if profile else '',lookback_start=start.isoformat(),sources=sources,papers=[],gaps=[],warnings=[],usage={'search_requests':0,'fetch_requests':0,'model_requests':0,'total_tokens':0},error=None,cancel_requested=False)
            if payload.intent_id:job['_intent_id']=str(payload.intent_id)
            db.execute('INSERT INTO outreach_jobs VALUES(?,?,?,?,?,?)',(job['id'],owner,str(payload.request_id),self.fingerprint(payload),'queued',dump(job)))
        return job,False
    def get(self,identifier,owner=None):
        with self.db() as db:row=db.execute('SELECT body FROM outreach_jobs WHERE id=?'+(' AND owner=?' if owner else ''),(str(identifier),owner) if owner else (str(identifier),)).fetchone()
        return json.loads(row[0]) if row else None
    def list(self,owner):
        with self.db() as db:return [json.loads(r[0]) for r in db.execute('SELECT body FROM outreach_jobs WHERE owner=? ORDER BY rowid DESC LIMIT 50',(owner,))]
    def _save(self,db,job):
        job['updated_at']=now();db.execute('UPDATE outreach_jobs SET status=?,body=? WHERE id=?',(job['status'],dump(job),job['id']))
    def save(self,job):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT body FROM outreach_jobs WHERE id=?',(job['id'],)).fetchone()
            if row and json.loads(row[0])['cancel_requested']:job['cancel_requested']=True
            self._save(db,job)
    def claim(self,identifier):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute("SELECT body FROM outreach_jobs WHERE id=? AND status='queued'",(str(identifier),)).fetchone()
            if not row:return None
            job=json.loads(row[0]);job.update(status='running',stage='searching',error=None);self._save(db,job)
        return job
    def action(self,owner,identifier,resume=False):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT body FROM outreach_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not row:return None
            job=json.loads(row[0])
            if resume:
                if job['status'] not in ('failed','interrupted','cancelled') or job['_state']['model_attempts']>=2:raise Conflict('OUTREACH_NOT_RESUMABLE')
                self.limits(db,owner);job.update(status='queued',stage='queued',error=None,cancel_requested=False)
            elif job['status'] in ('queued','running'):
                job['cancel_requested']=True
                if job['status']=='queued':job.update(status='cancelled',stage='cancelled')
            self._save(db,job)
        return job
    def recover(self):
        with self.db() as db:
            rows=db.execute("SELECT body FROM outreach_jobs WHERE status='running'").fetchall()
            for row in rows:
                job=json.loads(row[0]);job.update(status='interrupted',stage='interrupted',error='OUTREACH_INTERRUPTED');self._save(db,job)
        return len(rows)
    def queued_ids(self):
        with self.db() as db:return [r[0] for r in db.execute("SELECT id FROM outreach_jobs WHERE status='queued'")]
    def public(self,job):
        return Job(**{k:job[k] for k in Job.model_fields if k not in ('can_resume','sources')},sources=[{k:v for k,v in source.items() if k!='text'} for source in job['sources']],can_resume=job['status'] in ('failed','interrupted','cancelled') and job['_state']['model_attempts']<2)

    def delete(self,owner,identifier):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT status FROM outreach_jobs WHERE id=? AND owner=?',(str(identifier),owner)).fetchone()
            if not row:return False
            if row[0] in ('queued','running'):raise Conflict('OUTREACH_BUSY')
            db.execute('DELETE FROM outreach_adoptions WHERE job_id=? AND owner=?',(str(identifier),owner))
            db.execute('DELETE FROM outreach_jobs WHERE id=? AND owner=?',(str(identifier),owner))
        return True
