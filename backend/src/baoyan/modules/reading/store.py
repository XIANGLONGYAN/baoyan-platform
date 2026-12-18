from contextlib import contextmanager
from datetime import datetime,timezone
import hashlib,json,os,shutil,sqlite3,tempfile
from pathlib import Path
from uuid import uuid4
from .schemas import Job,Unit
from baoyan.storage import artifact_lock


def now():return datetime.now(timezone.utc).isoformat()
def dump(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
class Conflict(ValueError):pass


class ReadingStore:
    def __init__(self,root):self.root=Path(root);self.path=self.root/'reading.sqlite3'
    def init(self):
        if self.root.is_symlink() or self.path.is_symlink():raise ValueError('Invalid reading path')
        self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        deleted=self.root/'.deleted';deleted.mkdir(mode=0o700,exist_ok=True)
        if deleted.is_symlink():raise ValueError('Invalid reading path')
        fd=os.open(self.path,os.O_CREAT|os.O_WRONLY,0o600);os.close(fd);self.path.chmod(0o600)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS reading_jobs(id TEXT PRIMARY KEY,owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,status TEXT NOT NULL,body TEXT NOT NULL,UNIQUE(owner,request_id));
            CREATE TABLE IF NOT EXISTS reading_units(id TEXT PRIMARY KEY,owner TEXT NOT NULL,job_id TEXT NOT NULL,body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reading_actions(owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,kind TEXT NOT NULL,job_id TEXT NOT NULL,result_id TEXT,PRIMARY KEY(owner,request_id));''')
            for row in db.execute('SELECT id FROM reading_jobs').fetchall():
                folder=self.root/row['id']
                if folder.exists() or folder.is_symlink():continue
                candidates=sorted(deleted.glob(row['id']+'-*'),key=lambda item:item.stat().st_mtime_ns,reverse=True)
                if candidates and candidates[0].is_dir() and not candidates[0].is_symlink():os.replace(candidates[0],folder)
            for candidate in deleted.iterdir():
                if candidate.is_dir() and not candidate.is_symlink():shutil.rmtree(candidate)
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=10);db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()
    def _fingerprint(self,payload,identifier=''):return hashlib.sha256(dump({'id':str(identifier),'body':payload.model_dump(mode='json')}).encode()).hexdigest()
    def replay(self,owner,payload):
        with self.db() as db:
            row=db.execute('SELECT * FROM reading_jobs WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
        if not row:return None
        if row['fingerprint']!=self._fingerprint(payload):raise Conflict('READING_REQUEST_CONFLICT')
        return self.get(row['id'],owner)
    def create(self,owner,payload,source):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT * FROM reading_jobs WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
            if old:
                if old['fingerprint']!=self._fingerprint(payload):raise Conflict('READING_REQUEST_CONFLICT')
                return json.loads(old['body']),True
            if db.execute('SELECT count(*) FROM reading_jobs WHERE owner=?',(owner,)).fetchone()[0]>=100:raise Conflict('READING_HISTORY_LIMIT')
            active=db.execute("SELECT owner FROM reading_jobs WHERE status IN ('queued','running')").fetchall()
            if len(active)>=20 or sum(r['owner']==owner for r in active)>=2:raise Conflict('READING_LIMIT_REACHED')
            job=dict(id=str(uuid4()),_owner=owner,_source=source,_phase='ocr',_summary_request=None,_summary_attempts=0,title=source['title'],source_url=source.get('source_url'),total_units=source['total_units'],request=payload.model_dump(mode='json'),revision=1,status='queued',stage='queued',created_at=now(),updated_at=now(),summary=None,usage={'model_requests':0,'total_tokens':0},error=None,cancel_requested=False)
            db.execute('INSERT INTO reading_jobs VALUES(?,?,?,?,?,?)',(job['id'],owner,str(payload.request_id),self._fingerprint(payload),job['status'],dump(job)))
            for index in payload.indices:
                unit=dict(id=str(uuid4()),index=index,label=(f"第{index}页" if source.get("media_type")=="application/pdf" else f"{source['unit_name']} {index}"),revision=1,status='pending',attempts=0,text='',corrected_text=None,reviewed=False,uncertainties=[],layout_description='',error=None,image_ready=False,width=None,height=None,tiles=0,image_sha256=None)
                db.execute('INSERT INTO reading_units VALUES(?,?,?,?)',(unit['id'],owner,job['id'],dump(unit)))
        return job,False
    def get(self,identifier,owner=None):
        with self.db() as db:
            row=db.execute('SELECT body FROM reading_jobs WHERE id=?'+(' AND owner=?' if owner else ''),(str(identifier),owner) if owner else (str(identifier),)).fetchone()
        return json.loads(row[0]) if row else None
    def list(self,owner):
        with self.db() as db:return [json.loads(r[0]) for r in db.execute('SELECT body FROM reading_jobs WHERE owner=? ORDER BY rowid DESC LIMIT 50',(owner,))]
    def units(self,identifier,owner):
        with self.db() as db:return [json.loads(r[0]) for r in db.execute('SELECT body FROM reading_units WHERE job_id=? AND owner=? ORDER BY rowid',(str(identifier),owner))]
    def unit(self,owner,identifier):
        with self.db() as db:
            row=db.execute('SELECT job_id,body FROM reading_units WHERE id=? AND owner=?',(str(identifier),owner)).fetchone()
        return (row['job_id'],json.loads(row['body'])) if row else None
    def _save(self,db,job):
        job['updated_at']=now();db.execute('UPDATE reading_jobs SET status=?,body=? WHERE id=?',(job['status'],dump(job),job['id']))
    def progress(self,identifier,*,stage=None,status=None,error=None,usage=None,summary=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');job=json.loads(db.execute('SELECT body FROM reading_jobs WHERE id=?',(str(identifier),)).fetchone()[0])
            if stage is not None:job['stage']=stage
            if status is not None:job['status']=status
            if error is not None:job['error']=error
            if usage:
                for key,value in usage.items():job['usage'][key]=job['usage'].get(key,0)+int(value)
            if summary is not None:job['summary']=summary
            job['revision']+=1;self._save(db,job)
        return job
    def update_unit(self,owner,identifier,**values):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT job_id,body FROM reading_units WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not row:return None
            unit=json.loads(row['body']);unit.update(values);unit['revision']+=1
            db.execute('UPDATE reading_units SET body=? WHERE owner=? AND id=?',(dump(unit),owner,str(identifier)))
            job=json.loads(db.execute('SELECT body FROM reading_jobs WHERE owner=? AND id=?',(owner,row['job_id'])).fetchone()[0]);job['revision']+=1;self._save(db,job)
        return unit
    def claim(self,identifier):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute("SELECT body FROM reading_jobs WHERE id=? AND status='queued'",(str(identifier),)).fetchone()
            if not row:return None
            job=json.loads(row[0]);job.update(status='running',stage=job['_phase'],error=None);job['revision']+=1;self._save(db,job)
        return job
    def action(self,owner,identifier,resume=False,ocr=False):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT body FROM reading_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not row:return None
            job=json.loads(row[0])
            if resume:
                if ocr:
                    units=[json.loads(r[0]) for r in db.execute('SELECT body FROM reading_units WHERE owner=? AND job_id=?',(owner,str(identifier)))]
                    if job['status'] in ('queued','running') or not any(u['status']!='succeeded' and u['attempts']<2 for u in units):raise Conflict('READING_NOT_RESUMABLE')
                    job['_phase']='ocr';job['summary']=None
                elif job['status'] not in ('failed','interrupted','partial','cancelled'):raise Conflict('READING_NOT_RESUMABLE')
                if job['_phase']=='summary' and job['_summary_attempts']>=3:raise Conflict('READING_ATTEMPT_LIMIT')
                active=db.execute("SELECT owner FROM reading_jobs WHERE status IN ('queued','running')").fetchall()
                if len(active)>=20 or sum(r['owner']==owner for r in active)>=2:raise Conflict('READING_LIMIT_REACHED')
                job.update(status='queued',stage='queued',error=None,cancel_requested=False)
            elif job['status'] in ('queued','running'):
                job['cancel_requested']=True
                if job['status']=='queued':job.update(status='cancelled',stage='cancelled')
            job['revision']+=1;self._save(db,job)
        return job
    def review(self,owner,identifier,payload):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT job_id,body FROM reading_units WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not row:return None
            unit=json.loads(row['body'])
            if unit['revision']!=payload.expected_revision:raise Conflict('READING_REVISION_CONFLICT')
            job=json.loads(db.execute('SELECT body FROM reading_jobs WHERE owner=? AND id=?',(owner,row['job_id'])).fetchone()[0])
            if job['status'] in ('queued','running'):raise Conflict('READING_BUSY')
            unit.update(corrected_text=payload.corrected_text,reviewed=payload.reviewed,revision=unit['revision']+1)
            db.execute('UPDATE reading_units SET body=? WHERE id=?',(dump(unit),str(identifier)))
            job['summary']=None;job['revision']+=1;self._save(db,job)
        return {key: unit[key] for key in Unit.model_fields}
    def summarize(self,owner,identifier,payload):
        fingerprint=self._fingerprint(payload,identifier)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT body FROM reading_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not row:return None,False
            job=json.loads(row[0]);old=db.execute('SELECT * FROM reading_actions WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
            if old:
                if old['fingerprint']!=fingerprint:raise Conflict('READING_REQUEST_CONFLICT')
                return job,True
            if job['revision']!=payload.expected_revision:raise Conflict('READING_REVISION_CONFLICT')
            if job['status'] in ('queued','running'):raise Conflict('READING_BUSY')
            if job['_summary_attempts']>=3:raise Conflict('READING_ATTEMPT_LIMIT')
            units=[json.loads(r[0]) for r in db.execute('SELECT body FROM reading_units WHERE owner=? AND job_id=?',(owner,str(identifier)))]
            if not any((u['corrected_text'] if u['corrected_text'] is not None else u['text']).strip() for u in units):raise Conflict('READING_NO_TEXT')
            active=db.execute("SELECT owner FROM reading_jobs WHERE status IN ('queued','running')").fetchall()
            if len(active)>=20 or sum(r['owner']==owner for r in active)>=2:raise Conflict('READING_LIMIT_REACHED')
            job.update(status='queued',stage='queued',error=None,cancel_requested=False,_phase='summary',_summary_request=payload.model_dump(mode='json'));job['revision']+=1;self._save(db,job)
            db.execute('INSERT INTO reading_actions VALUES(?,?,?,?,?,?)',(owner,str(payload.request_id),fingerprint,'summary',str(identifier),None))
        return job,False
    def summary_attempt(self,identifier):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');job=json.loads(db.execute('SELECT body FROM reading_jobs WHERE id=?',(str(identifier),)).fetchone()[0]);job['_summary_attempts']+=1;job['usage']['model_requests']+=1;self._save(db,job)
    def recover(self):
        with self.db() as db:
            rows=db.execute("SELECT id,body FROM reading_jobs WHERE status='running'").fetchall()
            for row in rows:
                job=json.loads(row['body']);job.update(status='interrupted',stage='interrupted',error='READING_INTERRUPTED');job['revision']+=1;self._save(db,job)
        return len(rows)
    def queued_ids(self):
        with self.db() as db:return [r[0] for r in db.execute("SELECT id FROM reading_jobs WHERE status='queued'")]
    def delete(self,owner,identifier):
        recovery=self.root/'.deleted'/f'{identifier}-{uuid4().hex}';moved=False;deleted=False
        guard=artifact_lock(self.root);guard.__enter__()
        try:
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT status FROM reading_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
                if not row:return False
                if row[0] in ('queued','running'):raise Conflict('READING_BUSY')
                folder=self.root/str(identifier)
                if folder.is_symlink():raise ValueError('Invalid artifact path')
                if folder.is_dir():os.replace(folder,recovery);moved=True
                try:
                    db.execute('DELETE FROM reading_units WHERE owner=? AND job_id=?',(owner,str(identifier)))
                    db.execute('DELETE FROM reading_actions WHERE owner=? AND job_id=?',(owner,str(identifier)))
                    db.execute('DELETE FROM reading_jobs WHERE owner=? AND id=?',(owner,str(identifier)))
                except Exception:
                    if moved and recovery.exists() and not folder.exists():os.replace(recovery,folder)
                    raise
                deleted = True
            if moved:
                shutil.rmtree(recovery, ignore_errors=True)
            return deleted
        except Exception:
            if moved and recovery.exists() and not folder.exists():os.replace(recovery,folder)
            raise
        finally:
            guard.__exit__(None,None,None)
    def folder(self,identifier):
        path=self.root/str(identifier)
        if path.is_symlink():raise ValueError('Invalid artifact path')
        path.mkdir(mode=0o700,exist_ok=True);return path
    def save_artifact(self,identifier,name,data):
        guard=artifact_lock(self.root);guard.__enter__()
        try:
            folder=self.folder(identifier);path=folder/name
            if sum(p.stat().st_size for p in folder.iterdir() if p.is_file() and p.name!=name)+len(data)>20*1024*1024:raise Conflict('READING_CACHE_LIMIT')
            if path.is_symlink():raise ValueError('Invalid artifact path')
            descriptor,temporary_name=tempfile.mkstemp(prefix=f'.{path.name}.',dir=folder)
            temporary=Path(temporary_name)
            try:
                os.fchmod(descriptor,0o600)
                with os.fdopen(descriptor,'wb') as file:
                    descriptor=None;file.write(data);file.flush();os.fsync(file.fileno())
                os.replace(temporary,path);path.chmod(0o600)
            except Exception:
                if descriptor is not None:os.close(descriptor)
                temporary.unlink(missing_ok=True);raise
            return path
        finally:
            guard.__exit__(None,None,None)
    def public(self,job):
        units=self.units(job['id'],job['_owner']);remaining=any(u['status']!='succeeded' and u['attempts']<2 for u in units)
        return Job(**{key:job[key] for key in Job.model_fields if key not in ('units','can_resume','operation')},operation=job['_phase'],units=[Unit(**{k:u[k] for k in Unit.model_fields}) for u in units],can_resume=job['status'] in ('failed','interrupted','partial','cancelled') and (job['_summary_attempts']<3 if job['_phase']=='summary' else remaining))
