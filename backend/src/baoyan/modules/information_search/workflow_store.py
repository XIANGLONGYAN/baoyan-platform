"""Workflow state uses the existing private SQLite database, scoped by owner."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import sqlite3
import time
from uuid import uuid4

from fastapi import HTTPException


class WorkflowStore:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('CREATE TABLE IF NOT EXISTS search_tasks(owner TEXT, id TEXT, version INTEGER, scope TEXT, PRIMARY KEY(owner,id))')
            db.execute('''CREATE TABLE IF NOT EXISTS search_turns(owner TEXT, task TEXT, id TEXT, fingerprint TEXT,
                request TEXT, state TEXT, claim TEXT, started REAL, data TEXT, PRIMARY KEY(owner,task,id))''')
            db.execute('''CREATE TABLE IF NOT EXISTS search_terms_memory(owner TEXT, module TEXT, term TEXT,
                context TEXT, meaning TEXT, confirmation TEXT, PRIMARY KEY(owner,module,term,context))''')
            yield db

    def start(self, owner, payload):
        raw = payload.model_dump_json()
        fingerprint = sha256(raw.encode()).hexdigest()
        task, turn = str(payload.task_id), str(payload.turn_id)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self.expire(db,owner,task)
            row = db.execute('SELECT * FROM search_turns WHERE owner=? AND task=? AND id=?', (owner,task,turn)).fetchone()
            if row:
                if row['fingerprint'] != fingerprint:
                    raise HTTPException(409, detail={'code':'SEARCH_TURN_CHANGED'})
                return dict(row), False
            current = db.execute('SELECT * FROM search_tasks WHERE owner=? AND id=?', (owner,task)).fetchone()
            version = current['version'] if current else 0
            if version != payload.expected_scope_version:
                raise HTTPException(409, detail={'code':'SEARCH_SCOPE_CHANGED'})
            if db.execute("SELECT 1 FROM search_turns WHERE owner=? AND task=? AND state NOT IN ('completed','failed','cancelled')", (owner,task)).fetchone():
                raise HTTPException(409, detail={'code':'SEARCH_TASK_BUSY'})
            if current is None:
                db.execute('INSERT INTO search_tasks VALUES(?,?,0,?)', (owner,task,'{"goals":[]}'))
            claim = uuid4().hex
            db.execute('INSERT INTO search_turns VALUES(?,?,?,?,?,?,?,?,?)',
                (owner,task,turn,fingerprint,raw,'interpreting',claim,time.time(),'{}'))
        return self.turn(owner,task,turn), True

    def steer(self, owner, task, previous, payload):
        from .workflow_models import TurnRequest

        task, previous, turn = str(task), str(previous), str(payload.turn_id)
        fingerprint = sha256((previous + payload.model_dump_json()).encode()).hexdigest()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self.expire(db, owner, task)
            def find(identifier):
                return db.execute('SELECT * FROM search_turns WHERE owner=? AND task=? AND id=?',
                                  (owner, task, identifier)).fetchone()

            source = find(previous)
            if not source:
                raise HTTPException(404, detail={'code': 'SEARCH_TURN_NOT_FOUND'})
            existing = find(turn)
            if existing:
                if existing['fingerprint'] != fingerprint:
                    raise HTTPException(409, detail={'code': 'SEARCH_TURN_CHANGED'})
                return dict(existing), False
            if source['state'] in ('completed', 'failed', 'cancelled'):
                raise HTTPException(409, detail={'code': 'SEARCH_TURN_NOT_ACTIVE'})
            version = db.execute('SELECT version FROM search_tasks WHERE owner=? AND id=?',
                                 (owner, task)).fetchone()[0]
            prior_data = json.loads(source['data'])
            old_question = json.loads(source['request'])['question']
            prior_context = prior_data.get('steering_context', {})
            context = {
                'parent_turn_id': previous,
                'original_question': prior_context.get('original_question', old_question),
                'recent_supplements': (prior_context.get('recent_supplements', []) + [old_question])[-4:] if prior_context else [],
                'pending_confirmations': prior_data.get('confirmations', []),
            }
            data = {'steering_context': context}
            if prior_data.get('scope') or prior_data.get('draft_scope'):
                data['draft_scope'] = prior_data.get('scope') or prior_data['draft_scope']
            if prior_data.get('official_evidence'):
                data['official_evidence'] = prior_data['official_evidence']
            request = TurnRequest(task_id=task, turn_id=turn, question=payload.question,
                                  model_choice=payload.model_choice, expected_scope_version=version)
            db.execute("UPDATE search_turns SET state='cancelled',claim=? WHERE owner=? AND task=? AND id=?",
                       (uuid4().hex, owner, task, previous))
            db.execute('INSERT INTO search_turns VALUES(?,?,?,?,?,?,?,?,?)',
                       (owner, task, turn, fingerprint, request.model_dump_json(), 'interpreting',
                        uuid4().hex, time.time(), json.dumps(data, ensure_ascii=False)))
            return dict(find(turn)), True

    @staticmethod
    def expire(db,owner,task):
        rows=db.execute("SELECT id,data FROM search_turns WHERE owner=? AND task=? AND started<? AND state NOT IN ('completed','failed','cancelled','awaiting_user')",(owner,str(task),time.time()-180)).fetchall()
        for row in rows:
            data=json.loads(row['data']);data['error_code']='SEARCH_PROCESS_INTERRUPTED'
            db.execute("UPDATE search_turns SET state='failed',claim=?,data=? WHERE owner=? AND task=? AND id=?",(uuid4().hex,json.dumps(data),owner,str(task),row['id']))

    def completed(self,owner,task):
        with self.db() as db:
            rows=db.execute("SELECT data FROM search_turns WHERE owner=? AND task=? AND state='completed' ORDER BY started",(owner,str(task))).fetchall()
        return [json.loads(r['data']) for r in rows]

    def turn(self, owner, task, turn):
        with self.db() as db:
            self.expire(db,owner,task)
            row = db.execute('SELECT * FROM search_turns WHERE owner=? AND task=? AND id=?', (owner,str(task),str(turn))).fetchone()
        if not row:
            raise HTTPException(404, detail={'code':'SEARCH_TURN_NOT_FOUND'})
        return dict(row)

    def scope(self, owner, task):
        with self.db() as db:
            row = db.execute('SELECT version,scope FROM search_tasks WHERE owner=? AND id=?', (owner,str(task))).fetchone()
        if not row:
            raise HTTPException(404, detail={'code':'SEARCH_TASK_NOT_FOUND'})
        return row['version'], json.loads(row['scope'])

    def write(self, owner, task, turn, claim, state, data):
        with self.db() as db:
            changed = db.execute("UPDATE search_turns SET state=?,data=?,started=? WHERE owner=? AND task=? AND id=? AND claim=? AND state NOT IN ('completed','failed','cancelled')",
                (state,json.dumps(data,ensure_ascii=False),time.time(),owner,str(task),str(turn),claim)).rowcount
        if not changed:
            raise HTTPException(409, detail={'code':'SEARCH_TURN_REPLACED'})

    def commit_scope(self, owner, task, expected, scope):
        with self.db() as db:
            changed = db.execute('UPDATE search_tasks SET version=version+1,scope=? WHERE owner=? AND id=? AND version=?',
                (json.dumps(scope,ensure_ascii=False),owner,str(task),expected)).rowcount
        if not changed:
            raise HTTPException(409, detail={'code':'SEARCH_SCOPE_CHANGED'})
        return expected+1

    def commit_confirmed_scope(self,owner,task,turn,claim,expected,scope,memories):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT claim,state FROM search_turns WHERE owner=? AND task=? AND id=?',(owner,str(task),str(turn))).fetchone()
            if not row or row['claim']!=claim or row['state'] in ('cancelled','failed','completed','awaiting_user'):
                raise HTTPException(409,detail={'code':'SEARCH_TURN_REPLACED'})
            if db.execute('UPDATE search_tasks SET version=version+1,scope=? WHERE owner=? AND id=? AND version=?',
                          (json.dumps(scope,ensure_ascii=False),owner,str(task),expected)).rowcount!=1:
                raise HTTPException(409,detail={'code':'SEARCH_SCOPE_CHANGED'})
            for c in memories:
                db.execute("INSERT OR REPLACE INTO search_terms_memory VALUES(?,'experience',?,?,?,?)",
                           (owner,c['remember_term'],c['context'],c['value'],c['id']))
        return expected+1

    def recent(self, owner, task):
        with self.db() as db:
            rows = db.execute("SELECT id,request,data FROM search_turns WHERE owner=? AND task=? AND state='completed' ORDER BY started DESC LIMIT 3", (owner,str(task))).fetchall()
        return [dict(turn_id=r['id'], question=json.loads(r['request'])['question'],
                     displayed_doc_ids=json.loads(r['data']).get('displayed_doc_ids',[])) for r in reversed(rows)]

    def memories(self, owner, question):
        with self.db() as db:
            rows = db.execute("SELECT term,context,meaning,confirmation FROM search_terms_memory WHERE owner=? AND module='experience'", (owner,)).fetchall()
        return [dict(row) for row in rows if row['term'].casefold() in question.casefold()]

    def reference(self, owner, task, index):
        with self.db() as db:
            row=db.execute("SELECT data FROM search_turns WHERE owner=? AND task=? AND state='completed' ORDER BY started DESC LIMIT 1",(owner,str(task))).fetchone()
        if not row: return None
        data=json.loads(row['data'])
        ids=data.get('displayed_doc_ids',[])
        if not 0 <= index < len(ids): return None
        return next((d for d in data.get('documents',[]) if d['doc_id']==ids[index]),None)

    def remember(self, owner, term, meaning, context, confirmation):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO search_terms_memory VALUES(?,'experience',?,?,?,?)", (owner,term,context,meaning,confirmation))

    def claim_confirmation(self, owner, task, turn):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM search_turns WHERE owner=? AND task=? AND id=?', (owner,str(task),str(turn))).fetchone()
            if not row:
                raise HTTPException(404, detail={'code':'SEARCH_TURN_NOT_FOUND'})
            if row['state'] != 'awaiting_user':
                raise HTTPException(409, detail={'code':'SEARCH_CONFIRMATION_NOT_PENDING'})
            claim = uuid4().hex
            db.execute("UPDATE search_turns SET state='interpreting',claim=?,started=? WHERE owner=? AND task=? AND id=?", (claim,time.time(),owner,str(task),str(turn)))
        return {**dict(row), 'claim':claim, 'state':'interpreting'}

    def cancel(self, owner, task, turn):
        self.turn(owner,task,turn)
        with self.db() as db:
            db.execute("UPDATE search_turns SET state='cancelled',claim=? WHERE owner=? AND task=? AND id=? AND state NOT IN ('completed','failed')", (uuid4().hex,owner,str(task),str(turn)))

    def claim_recovery(self, owner, task, turn):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM search_turns WHERE owner=? AND task=? AND id=?',(owner,str(task),str(turn))).fetchone()
            if not row or row['state']!='completed':
                raise HTTPException(409,detail={'code':'SEARCH_RECOVERY_NOT_READY'})
            claim=uuid4().hex
            db.execute("UPDATE search_turns SET state='assessing',claim=?,started=? WHERE owner=? AND task=? AND id=?",(claim,time.time(),owner,str(task),str(turn)))
        return {**dict(row),'claim':claim,'state':'assessing'}
