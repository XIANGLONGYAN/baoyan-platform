"""Atomic answer acceptance, durable commands and immutable context per session."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from .schemas import Session, SessionSettings, Start


def now(): return datetime.now(timezone.utc).isoformat()


def canonical(value): return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


class Conflict(ValueError):
    pass


class InterviewStore:
    def __init__(self, path: Path): self.path = Path(path)

    def init(self):
        if self.path.is_symlink() or self.path.parent.is_symlink(): raise ValueError('Invalid interview private path')
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600); os.close(fd); self.path.chmod(0o600)
        with self.db() as db:
            from .question_bank import init as init_bank
            init_bank(db)
            db.executescript("""CREATE TABLE IF NOT EXISTS interview_practice_links(
                owner TEXT NOT NULL,parent_id TEXT NOT NULL,child_id TEXT PRIMARY KEY);
                CREATE INDEX IF NOT EXISTS interview_practice_parent ON interview_practice_links(owner,parent_id);""")
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS interview_sessions(id TEXT PRIMARY KEY, owner TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS interview_commands(id TEXT PRIMARY KEY, owner TEXT NOT NULL, session_id TEXT NOT NULL,
                    request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,kind TEXT NOT NULL,status TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(owner,request_id));
                CREATE TABLE IF NOT EXISTS interview_video_attempts(
                    command_id TEXT PRIMARY KEY, owner TEXT NOT NULL, session_id TEXT NOT NULL, step INTEGER NOT NULL,
                    attempt INTEGER NOT NULL, payload TEXT NOT NULL, question TEXT, error TEXT,
                    UNIQUE(owner,session_id,step,attempt));''')

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10); db.row_factory = sqlite3.Row
        try:
            with db: yield db
        finally: db.close()

    def _read(self, db, identifier, owner=None):
        row = db.execute('SELECT body FROM interview_sessions WHERE id=?' + (' AND owner=?' if owner else ''),
                         (str(identifier), owner) if owner else (str(identifier),)).fetchone()
        return json.loads(row[0]) if row else None

    def read(self, owner, identifier):
        with self.db() as db: return self._read(db, identifier, owner)

    def list(self, owner, offset=0, limit=50):
        with self.db() as db:
            return [json.loads(row[0]) for row in db.execute('SELECT body FROM interview_sessions WHERE owner=? ORDER BY rowid DESC LIMIT ? OFFSET ?', (owner, limit, offset))]

    def _save(self, db, session):
        session['updated_at'] = now()
        db.execute('UPDATE interview_sessions SET body=? WHERE id=?', (canonical(session), session['id']))

    def _fingerprint(self, kind, payload, identifier=''):
        return self._fingerprints(kind, payload, identifier)[0]

    def _fingerprints(self, kind, payload, identifier=''):
        data = payload.model_dump(mode='json')
        inputs = [data]
        # Receipts written before medium/mentor_context/context_note existed omitted these defaults.
        if (kind == 'start' and isinstance(payload, SessionSettings) and data.get('medium') == 'text'
                and data.get('mentor_context') == '' and data.get('context_note') == ''):
            inputs.append({key: value for key, value in data.items() if key not in ('medium', 'mentor_context', 'context_note')})
        return [hashlib.sha256(canonical({'kind': kind, 'session_id': str(identifier), 'input': value}).encode()).hexdigest() for value in inputs]

    def _replay(self, db, owner, request_id, fingerprints):
        row = db.execute('SELECT * FROM interview_commands WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
        if row:
            if row['fingerprint'] not in fingerprints: raise Conflict('INTERVIEW_REQUEST_CONFLICT')
            return self._read(db, row['session_id'], owner)
        return None

    def replay(self, owner, payload):
        with self.db() as db: return self._replay(db, owner, payload.request_id, self._fingerprints('start', payload))

    def _limit(self, db, owner):
        rows = db.execute("SELECT owner FROM interview_commands WHERE status IN ('queued','running')").fetchall()
        if len(rows) >= 20 or sum(row['owner'] == owner for row in rows) >= 2: raise Conflict('INTERVIEW_LIMIT_REACHED')

    def _command(self, db, owner, session, payload, kind, fingerprint):
        self._limit(db, owner)
        command_id = str(uuid4())
        db.execute('INSERT INTO interview_commands(id,owner,session_id,request_id,fingerprint,kind,status) VALUES(?,?,?,?,?,?,?)',
                   (command_id, owner, session['id'], str(payload.request_id), fingerprint, kind, 'queued'))
        session.update(_command=command_id, status='queued', error=None, can_retry=False)
        return command_id

    def create(self, owner, payload, profile, material=None, *, preparation=None, settings=None, opening=None):
        fingerprint = self._fingerprint('start', payload)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = self._replay(db, owner, payload.request_id, self._fingerprints('start', payload))
            if old: return old, None
            session = dict(id=str(uuid4()), request=(settings or Start.model_validate(payload.model_dump(include=Start.model_fields.keys()))).model_dump(mode='json'), revision=1, status='queued',
                           created_at=now(), updated_at=now(), rounds=[], report=None, error=None, can_retry=False,
                           cancel_requested=False, model_requests=0, total_tokens=0, model=None,
                           material={k: material[k] for k in ('id', 'revision', 'title')} if material else None,
                           _profile=profile, _material=material, _owner=owner)
            if preparation:
                session['preparation'] = preparation
                seed = preparation.get('question')
                parent = preparation.get('parent')
                if not seed and parent and parent.get('round'):
                    seed = parent['round']['question']
                if opening or seed:
                    topic = {'research': 'research', 'foundations': 'foundations', 'english': 'english'}.get(session['request']['track'], 'motivation')
                    question = opening.model_dump() if opening else {
                        'prompt': seed['prompt'], 'topic': topic, 'purpose': '围绕本人选定的题目进行练习，后续追问为AI生成。', 'evidence_ids': []}
                    session['rounds'] = [{'number': 1, 'stage': '自我介绍与动机' if opening and preparation.get('mode')=='structured' else None,
                                          'question': question, 'answer': None, 'answered_at': None, 'feedback': None}]
                    session['status'] = 'ready'
                    command_id = None
                    db.execute('INSERT INTO interview_commands(id,owner,session_id,request_id,fingerprint,kind,status) VALUES(?,?,?,?,?,?,?)',
                               (str(uuid4()), owner, session['id'], str(payload.request_id), fingerprint, 'start', 'receipt'))
                else:
                    command_id = self._command(db, owner, session, payload, 'start', fingerprint)
                if parent:
                    db.execute('INSERT INTO interview_practice_links VALUES(?,?,?)', (owner, parent['session_id'], session['id']))
            else:
                command_id = self._command(db, owner, session, payload, 'start', fingerprint)
            db.execute('INSERT INTO interview_sessions VALUES(?,?,?)', (session['id'], owner, canonical(session)))
        return session, command_id

    def submit(self, owner, identifier, payload, kind):
        fingerprint = self._fingerprint(kind, payload, identifier)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            session = self._read(db, identifier, owner)
            if not session: return None, None
            old = self._replay(db, owner, payload.request_id, self._fingerprints(kind, payload, identifier))
            if old: return old, None
            if session['revision'] != payload.expected_revision: raise Conflict('INTERVIEW_REVISION_CONFLICT')
            if session['status'] not in ('ready', 'paused'): raise Conflict('INTERVIEW_NOT_READY')
            if kind == 'answer':
                round = session['rounds'][-1] if session['rounds'] else None
                if not round or round['number'] != payload.question_number or round['answer'] is not None:
                    raise Conflict('INTERVIEW_QUESTION_CHANGED')
                round.update(answer=payload.text, answered_at=now())
            elif kind == 'finish':
                if not any(r['answer'] is not None for r in session['rounds']): raise Conflict('INTERVIEW_NO_ANSWERS')
            else: raise ValueError('Unsupported operation')
            command_id = self._command(db, owner, session, payload, kind, fingerprint)
            session['revision'] += 1
            self._save(db, session)
        return session, command_id

    def state(self, owner, identifier, payload, action):
        fingerprint = self._fingerprint(action, payload, identifier)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            session = self._read(db, identifier, owner)
            if not session: return None, None
            old = self._replay(db, owner, payload.request_id, self._fingerprints(action, payload, identifier))
            if old: return old, None
            if session['revision'] != payload.expected_revision: raise Conflict('INTERVIEW_REVISION_CONFLICT')
            command = db.execute('SELECT * FROM interview_commands WHERE id=?', (session.get('_command'),)).fetchone()
            if action == 'retry':
                if session['status'] != 'error' or not command or command['status'] != 'failed' or command['attempts'] >= 3:
                    raise Conflict('INTERVIEW_NOT_RETRYABLE')
                self._limit(db, owner)
                # New action has its own durable receipt; the original command keeps its attempt budget.
                db.execute('UPDATE interview_commands SET status=? WHERE id=?', ('queued', command['id']))
                session.update(status='queued', error=None, can_retry=False)
            elif action == 'cancel':
                if session['status'] in ('completed', 'cancelled'): raise Conflict('INTERVIEW_ALREADY_ENDED')
                session['cancel_requested'] = True
                if command and command['status'] == 'queued': db.execute('UPDATE interview_commands SET status=? WHERE id=?', ('cancelled', command['id']))
                if not command or command['status'] != 'running': session['status'] = 'cancelled'
            elif action in ('pause', 'resume'):
                if session['status'] != ('ready' if action == 'pause' else 'paused'): raise Conflict('INTERVIEW_NOT_READY')
                session['status'] = 'paused' if action == 'pause' else 'ready'
            else: raise ValueError('Unsupported action')
            db.execute('INSERT INTO interview_commands(id,owner,session_id,request_id,fingerprint,kind,status) VALUES(?,?,?,?,?,?,?)',
                       (str(uuid4()), owner, str(identifier), str(payload.request_id), fingerprint, action, 'receipt'))
            session['revision'] += 1; self._save(db, session)
            return session, command['id'] if action == 'retry' else None

    def submit_video(self, owner, request):
        session_id = str(request.session_id)
        step = len(request.turns)
        body = canonical(request.model_dump(mode='json', exclude={'request_id', 'session_id', 'attempt'}))
        fingerprint = self._fingerprint('video', request, session_id)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            previous = db.execute('SELECT id,fingerprint FROM interview_commands WHERE owner=? AND request_id=?',
                                  (owner, str(request.request_id))).fetchone()
            if previous:
                if previous['fingerprint'] != fingerprint:
                    raise Conflict('INTERVIEW_REQUEST_CONFLICT')
                return previous['id'], False
            last = db.execute("""SELECT a.*,c.status FROM interview_video_attempts a
                JOIN interview_commands c ON c.id=a.command_id WHERE a.owner=? AND a.session_id=? AND a.step=?
                ORDER BY a.attempt DESC LIMIT 1""", (owner, session_id, step)).fetchone()
            if last:
                if last['payload'] != body:
                    raise Conflict('INTERVIEW_REQUEST_CONFLICT')
                if request.attempt <= last['attempt'] or last['status'] == 'done':
                    return last['command_id'], False
                if last['status'] != 'failed' or request.attempt != last['attempt'] + 1 or last['attempt'] >= 3:
                    raise Conflict('INTERVIEW_NOT_RETRYABLE')
            elif request.attempt != 1:
                raise Conflict('INTERVIEW_NOT_RETRYABLE')
            self._limit(db, owner)
            identifier = str(uuid4())
            db.execute("""INSERT INTO interview_commands(id,owner,session_id,request_id,fingerprint,kind,status)
                        VALUES(?,?,?,?,?,'video','queued')""",
                       (identifier, owner, session_id, str(request.request_id), fingerprint))
            db.execute('INSERT INTO interview_video_attempts(command_id,owner,session_id,step,attempt,payload) VALUES(?,?,?,?,?,?)',
                       (identifier, owner, session_id, step, request.attempt, body))
            return identifier, True

    def video_receipt(self, owner, identifier):
        with self.db() as db:
            row = db.execute("""SELECT c.id,c.status,a.attempt,a.question,a.error FROM interview_commands c
                JOIN interview_video_attempts a ON a.command_id=c.id WHERE c.id=? AND c.owner=?""",
                             (str(identifier), owner)).fetchone()
            return dict(row) if row else None

    def claim(self, identifier):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM interview_commands WHERE id=?', (str(identifier),)).fetchone()
            if not row or row['status'] != 'queued': return None
            if row['kind'] == 'video':
                body = db.execute('SELECT payload FROM interview_video_attempts WHERE command_id=?', (row['id'],)).fetchone()
                db.execute("UPDATE interview_commands SET status='running', attempts=attempts+1 WHERE id=?", (row['id'],))
                return json.loads(body[0]), dict(row)
            session = self._read(db, row['session_id'])
            if not session or session['cancel_requested'] or session.get('_command') != str(identifier):
                db.execute('UPDATE interview_commands SET status=? WHERE id=?', ('cancelled', str(identifier))); return None
            session.update(status='generating', model_requests=session['model_requests'] + 1)
            session['revision'] += 1; self._save(db, session)
            db.execute("UPDATE interview_commands SET status='running', attempts=attempts+1 WHERE id=?", (str(identifier),))
            return session, dict(row)

    def fail_video_dispatch(self, identifier):
        self.finish(identifier, error='QUEUE_UNAVAILABLE', queued_only=True)

    def finish(self, identifier, generated=None, usage=None, model=None, error=None, *, queued_only=False):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            command = db.execute('SELECT * FROM interview_commands WHERE id=?', (str(identifier),)).fetchone()
            if not command or command['status'] not in ('running', 'queued'): return
            if queued_only and command['status'] != 'queued': return
            if command['kind'] == 'video':
                db.execute('UPDATE interview_video_attempts SET question=?,error=? WHERE command_id=?',
                           (None if error else generated.question, error, str(identifier)))
                db.execute('UPDATE interview_commands SET status=? WHERE id=?', ('failed' if error else 'done', str(identifier)))
                return
            session = self._read(db, command['session_id'])
            if not session or session.get('_command') != str(identifier): return
            if usage: session['total_tokens'] += int(usage.get('total_tokens', 0))
            if model: session['model'] = model
            if session['cancel_requested']:
                session.update(status='cancelled', can_retry=False)
                status = 'cancelled'
            elif error:
                session.update(status='error', error=error, can_retry=command['attempts'] < 3)
                status = 'failed'
            else:
                if generated.feedback:
                    session['rounds'][-1]['feedback'] = generated.feedback.model_dump(mode='json')
                if generated.question:
                    from .stages import stage_for
                    stage = stage_for(session, len(session['rounds']) + 1)
                    session['rounds'].append({'stage': stage[0] if stage else None, 'number': len(session['rounds']) + 1, 'question': generated.question.model_dump(mode='json'), 'answer': None, 'answered_at': None, 'feedback': None})
                session.update(report=generated.report.model_dump(mode='json') if generated.report else None,
                               status='completed' if generated.report else 'ready', error=None, can_retry=False, model=model)
                status = 'done'
            session['revision'] += 1; self._save(db, session)
            db.execute('UPDATE interview_commands SET status=? WHERE id=?', (status, str(identifier)))

    def recover(self):
        with self.db() as db: ids = [row[0] for row in db.execute("SELECT id FROM interview_commands WHERE status='running'")]
        for identifier in ids: self.finish(identifier, error='INTERVIEW_INTERRUPTED')
        return len(ids)

    def queued_ids(self):
        with self.db() as db: return [row[0] for row in db.execute("SELECT id FROM interview_commands WHERE status='queued'")]


def public(session):
    from .service import context
    return Session(**{key: session[key] for key in Session.model_fields if key not in ('evidence', 'preparation')}, preparation=session.get('preparation'), evidence=context(session))
