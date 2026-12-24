"""Network snapshots share the existing private intent database."""
import hashlib
import json
from datetime import datetime, timezone
from uuid import uuid4
from ..discovery import now
from .schemas import Intent
from .collaboration_schemas import NetworkJob
from .store import Conflict, dump
from .handoff import homepage_owner, identity_changed, identity_of, normalize_note_ids


def expire_waiting(db):
    """Release unclaimed jobs even if no queue consumer is running."""
    current = datetime.now(timezone.utc)
    for row in db.execute("SELECT body FROM mentor_collaboration_jobs WHERE status IN ('queued','running')").fetchall():
        job = json.loads(row[0])
        queued = job['status'] == 'queued'
        if (current - datetime.fromisoformat(job['updated_at'])).total_seconds() < (120 if queued else 420):
            continue
        job.pop('_claim', None)
        job.update(status='interrupted', stage='interrupted', error='NETWORK_QUEUE_TIMEOUT' if queued else 'NETWORK_TIMEOUT',
                   updated_at=current.isoformat())
        job.setdefault('result',{})['outcome']='interrupted'
        db.execute("UPDATE mentor_collaboration_jobs SET status='interrupted',body=? "
                   "WHERE id=? AND body=?", (dump(job),job['id'],row[0]))

TERMINAL_ERRORS={'NETWORK_RETRY_LIMIT','NETWORK_METADATA_BUDGET','NETWORK_REVIEW_INVALID'}


def can_resume(job):
    if job['status'] not in ('failed','interrupted') or job.get('error') in TERMINAL_ERRORS:return False
    state=job.get('_state') or {}
    return not any(item.get('attempts',0)>=2 and not ({'data','rows','result'} & set(item))
                   for group in ('metadata','searches','model') for item in (state.get(group) or {}).values())


class NetworkStore:
    def __init__(self,intents):self.intents=intents
    def get(self,identifier,owner=None):
        with self.intents.db() as db:
            if owner is not None:
                expire_waiting(db)
            row=db.execute('SELECT body FROM mentor_collaboration_jobs WHERE id=?'+(' AND owner=?' if owner else ''),
                           (str(identifier),owner) if owner else (str(identifier),)).fetchone()
        return json.loads(row[0]) if row else None
    def listing(self,owner,intent):
        with self.intents.db() as db:
            expire_waiting(db)
            return [json.loads(r[0]) for r in db.execute('SELECT body FROM mentor_collaboration_jobs WHERE owner=? AND intent_id=? ORDER BY rowid DESC LIMIT 8',(owner,str(intent)))]
    def create(self,owner,intent_id,payload):
        fingerprint=hashlib.sha256(dump([str(intent_id),payload.model_dump(mode='json')]).encode()).hexdigest()
        with self.intents.db() as db:
            db.execute('BEGIN IMMEDIATE')
            expire_waiting(db)
            old=db.execute('SELECT * FROM mentor_collaboration_jobs WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
            if old:
                if old['fingerprint']!=fingerprint:raise Conflict('NETWORK_REQUEST_CONFLICT')
                return json.loads(old['body']),True
            record=db.execute('SELECT body FROM mentor_intents WHERE owner=? AND id=?',(owner,str(intent_id))).fetchone()
            if not record:return None,False
            intent=json.loads(record[0])
            if intent['revision']!=payload.expected_revision:raise Conflict('INTENT_REVISION_CONFLICT')
            if intent['preferences']['archived']:raise Conflict('INTENT_ARCHIVED')
            active=db.execute("SELECT owner,intent_id FROM mentor_collaboration_jobs WHERE status IN ('queued','running')").fetchall()
            if any(r['owner']==owner and r['intent_id']==str(intent_id) for r in active):raise Conflict('NETWORK_ALREADY_RUNNING')
            if len(active)>=20 or sum(r['owner']==owner for r in active)>=2:raise Conflict('NETWORK_LIMIT_REACHED')
            if db.execute('SELECT count(*) FROM mentor_collaboration_jobs WHERE owner=?',(owner,)).fetchone()[0]>=200:raise Conflict('NETWORK_HISTORY_LIMIT')
            personal=intent['preferences'].get('personal_info') or {}
            changed=identity_changed(intent)
            target={k:str(personal.get(k) or intent['target'].get(k) or '') for k in ('name','school','department','orcid','representative_doi')}
            homepage=str(personal.get('homepage') or '')
            versions=[normalize_note_ids(json.loads(r[0])) for r in db.execute('SELECT body FROM mentor_intent_versions WHERE owner=? AND id=? ORDER BY revision',(owner,str(intent_id)))]
            if homepage and versions and homepage_owner(versions)!=identity_of(intent):
                # A homepage first saved under another identity never follows a rename, including a round trip.
                homepage=''
            if changed:
                # The edit form pre-fills the previous teacher's homepage; never carry it to a new identity.
                from ..provenance import same_page
                previous=[intent.get('homepage'),intent['target'].get('official_profile'),*[s.get('url') for s in intent.get('sources',[])]]
                if homepage and any(p and same_page(homepage,p) for p in previous):homepage=''
            else:
                homepage=homepage or str(intent.get('homepage') or '')
            target['homepage']=homepage
            job=dict(id=str(uuid4()),intent_id=str(intent_id),intent_revision=intent['revision'],_owner=owner,
                     request=payload.model_dump(mode='json'),target=target,status='queued',stage='queued',created_at=now(),updated_at=now(),
                     sources=[] if changed else intent.get('sources',[]),result={'identity':None,'papers':[],'collaborators':[],'indexed_works':0,'sampled_works':0,'has_more':False,'warnings':[]},
                     usage={'search_requests':0,'fetch_requests':0,'metadata_requests':0,'model_requests':0},
                     _state={'searches':{},'reads':{},'metadata':{},'model':{}},error=None,cancel_requested=False)
            db.execute('INSERT INTO mentor_collaboration_jobs VALUES(?,?,?,?,?,?,?)',
                (job['id'],owner,str(intent_id),str(payload.request_id),fingerprint,'queued',dump(job)))
            return job,False
    def save(self,job):
        with self.intents.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT body FROM mentor_collaboration_jobs WHERE id=?',(job['id'],)).fetchone()
            if not old:
                return
            previous = json.loads(old[0])
            if previous.get('_claim') != job.get('_claim') or previous['status'] not in ('queued','running'):
                return
            if previous.get('cancel_requested'):job['cancel_requested']=True
            job['updated_at']=now()
            db.execute('UPDATE mentor_collaboration_jobs SET status=?,body=? WHERE id=?',(job['status'],dump(job),job['id']))
    def claim(self,identifier):
        with self.intents.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT body FROM mentor_collaboration_jobs WHERE id=?',(str(identifier),)).fetchone()
            job=json.loads(row[0]) if row else None
            if not job or job['status']!='queued' or job['cancel_requested']:return None
            job['_claim'] = str(uuid4())
            job.update(status='running',stage='identity',updated_at=now());db.execute('UPDATE mentor_collaboration_jobs SET status=?,body=? WHERE id=?',('running',dump(job),job['id']));return job
    def action(self,owner,identifier,resume=False):
        with self.intents.db() as db:
            db.execute('BEGIN IMMEDIATE');record=db.execute('SELECT body FROM mentor_collaboration_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not record:return None
            job=json.loads(record[0])
            if resume:
                if not can_resume(job):raise Conflict('NETWORK_NOT_RESUMABLE')
                row=db.execute('SELECT body FROM mentor_intents WHERE id=? AND owner=?',(job['intent_id'],owner)).fetchone()
                if not row or json.loads(row[0])['preferences']['archived']:raise Conflict('INTENT_ARCHIVED')
                expire_waiting(db)
                active=db.execute("SELECT owner,intent_id FROM mentor_collaboration_jobs WHERE status IN ('queued','running')").fetchall()
                if any(r['owner']==owner and r['intent_id']==job['intent_id'] for r in active):
                    raise Conflict('NETWORK_ALREADY_RUNNING')
                if len(active)>=20 or sum(r[0]==owner for r in active)>=2:raise Conflict('NETWORK_LIMIT_REACHED')
                job.update(status='queued',stage='queued',error=None,cancel_requested=False,updated_at=now())
                job.pop('_claim', None)
            elif job['status'] in ('queued','running'):
                job['cancel_requested']=True
                if job['status']=='queued':job.update(status='cancelled',stage='cancelled')
            db.execute('UPDATE mentor_collaboration_jobs SET status=?,body=? WHERE id=?',(job['status'],dump(job),job['id']));return job
    def confirm(self,owner,identifier,decision,author_id=None):
        with self.intents.db() as db:
            db.execute('BEGIN IMMEDIATE')
            record=db.execute('SELECT body FROM mentor_collaboration_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()
            if not record:return None
            job=json.loads(record[0])
            if job['status'] in ('queued','running'):raise Conflict('NETWORK_ALREADY_RUNNING')
            candidates={c['id']:c for c in (job['result'].get('identity_candidates') or [])}
            if decision=='confirm':
                if not author_id or author_id not in candidates:raise Conflict('NETWORK_CANDIDATE_NOT_FOUND')
                job.setdefault('_state',{})['user_confirmed_author']=author_id
                (job.get('_state',{}).get('model') or {}).pop('review',None)
                job['result'].update(user_decision='confirmed',user_author_id=author_id)
                job.update(status='queued',stage='queued',error=None,cancel_requested=False,updated_at=now())
                job.pop('_claim',None)
            elif decision in ('reject','unsure'):
                job['result'].update(user_decision='rejected' if decision=='reject' else 'unsure',user_author_id=None,
                                     outcome='identity_unconfirmed',identity_reason='user_rejected' if decision=='reject' else 'user_unsure')
            else:raise Conflict('NETWORK_INVALID_DECISION')
            db.execute('UPDATE mentor_collaboration_jobs SET status=?,body=? WHERE id=?',(job['status'],dump(job),job['id']));return job
    def recover(self):
        with self.intents.db() as db:
            rows=db.execute("SELECT body FROM mentor_collaboration_jobs WHERE status='running'").fetchall()
            for r in rows:
                job=json.loads(r[0]);job.update(status='interrupted',stage='interrupted',error='NETWORK_INTERRUPTED')
                job.setdefault('result',{})['outcome']='interrupted'
                db.execute('UPDATE mentor_collaboration_jobs SET status=?,body=? WHERE id=?',(job['status'],dump(job),job['id']))
            return len(rows)
    def queued_ids(self):
        with self.intents.db() as db:return [r[0] for r in db.execute("SELECT id FROM mentor_collaboration_jobs WHERE status='queued'")]
    @staticmethod
    def public(job):
        return NetworkJob(**{k:v for k,v in job.items() if not k.startswith('_') and k!='sources'},
                          sources=[{k:v for k,v in s.items() if k!='text'} for s in job['sources']],
                          can_resume=can_resume(job))
