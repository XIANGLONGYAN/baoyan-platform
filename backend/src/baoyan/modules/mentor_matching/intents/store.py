import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from ..discovery import now
from ..discovery_report import address_candidate
from ..provenance import repair_intent_homepage, same_page
from .handoff import identity_changed, inherit_note_ids, matches, normalize_note_ids
from .schemas import Intent


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


class Conflict(ValueError):
    pass


def same_mentor(row, snapshot):
    if identity_changed(row) or row['origin']=='manual' or snapshot['origin']=='manual':
        return False
    if row.get('library_id') and snapshot.get('library_id') and row['library_id']!=snapshot['library_id']:
        return False
    a,b=row['target'],snapshot['target']
    if any(a.get(key) and b.get(key) and a[key].strip()!=b[key].strip() for key in ('name','school','department')):
        return False
    home=row.get('homepage')
    other=snapshot.get('homepage')
    if home and other:
        return same_page(home,other)
    return bool(a.get('email') and a['email']==b.get('email') and a.get('department') and a['department']==b.get('department'))


def attach_report(row, snapshot):
    reports = matches(row)
    # Each investigation numbers pages independently. Keep earlier references immutable.
    mapping = {}
    used = {s['id'] for s in row['sources']}
    for source in snapshot['sources']:
        existing = next((s for s in row['sources'] if s['url']==source['url'] and
                         s['sha256']==source['sha256'] and s['fetched_at']==source['fetched_at']),None)
        if existing:
            mapping[source['id']]=existing['id']
            continue
        index=len(used)+1
        while f'S{index}' in used:
            index+=1
        ref=f'S{index}'
        mapping[source['id']]=ref
        used.add(ref)
        row['sources'].append(dict(source,id=ref))
    report=matches(snapshot)[0]
    for key in ('identity_evidence','research_evidence'):
        for quote in report['target'][key]:
            quote['source_id']=mapping[quote['source_id']]
    row['matches']=[*reports,report]
    if not reports:
        row.update(report, _profile=snapshot.get('_profile'), origin='discovery')
    row['homepage']=row.get('homepage') or snapshot['homepage']


class IntentStore:
    def __init__(self, path: Path):
        self.path = path

    def init(self):
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('Invalid intent private path')
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        self.path.chmod(0o600)
        with self.db() as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS mentor_collaboration_jobs(
                    id TEXT PRIMARY KEY,owner TEXT NOT NULL,intent_id TEXT NOT NULL,request_id TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,status TEXT NOT NULL,body TEXT NOT NULL,UNIQUE(owner,request_id));
                CREATE INDEX IF NOT EXISTS mentor_collaboration_owner ON mentor_collaboration_jobs(owner,intent_id);
                CREATE TABLE IF NOT EXISTS mentor_intents(
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, source_key TEXT NOT NULL,
                    body TEXT NOT NULL, UNIQUE(owner,source_key));
                CREATE TABLE IF NOT EXISTS mentor_intent_versions(
                    id TEXT NOT NULL,owner TEXT NOT NULL,revision INTEGER NOT NULL,
                    body TEXT NOT NULL,PRIMARY KEY(owner,id,revision));
                CREATE TABLE IF NOT EXISTS mentor_intent_reorders(
                    owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,
                    result TEXT NOT NULL,PRIMARY KEY(owner,request_id));
                CREATE TABLE IF NOT EXISTS mentor_intent_requests(
                    owner TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,
                    id TEXT NOT NULL,revision INTEGER NOT NULL,PRIMARY KEY(owner,request_id));
            ''')

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, owner, identifier):
        with self.db() as db:
            row = db.execute('SELECT body FROM mentor_intents WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
        return normalize_note_ids(json.loads(row[0])) if row else None

    def all(self, owner):
        with self.db() as db:
            return [normalize_note_ids(json.loads(r[0])) for r in db.execute('SELECT body FROM mentor_intents WHERE owner=? ORDER BY rowid DESC', (owner,))]

    def versions(self, owner, identifier):
        with self.db() as db:
            return [normalize_note_ids(json.loads(r[0])) for r in db.execute('SELECT body FROM mentor_intent_versions WHERE owner=? AND id=? ORDER BY revision DESC', (owner, str(identifier)))]

    def fingerprint(self, operation, payload, identifier=''):
        return hashlib.sha256(dump([operation, str(identifier), payload.model_dump(mode='json')]).encode()).hexdigest()

    def fingerprints(self, operation, payload, identifier=''):
        """Current fingerprint plus pre-upgrade forms written before research_notes existed."""
        current = payload.model_dump(mode='json')
        values = [current]
        legacy = json.loads(json.dumps(current))
        info = (legacy.get('preferences') or {}).get('personal_info')
        if isinstance(info, dict) and info.get('research_notes') == []:
            info.pop('research_notes')
            values.append(legacy)
        return {hashlib.sha256(dump([operation, str(identifier), value]).encode()).hexdigest() for value in values}

    def _replay(self, db, owner, request_id, fingerprints):
        if isinstance(fingerprints, str):
            fingerprints = {fingerprints}
        if db.execute('SELECT 1 FROM mentor_intent_reorders WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone():
            raise Conflict('INTENT_REQUEST_CONFLICT')
        receipt = db.execute('SELECT * FROM mentor_intent_requests WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
        if not receipt:
            return None
        if receipt['fingerprint'] not in fingerprints:
            raise Conflict('INTENT_REQUEST_CONFLICT')
        row = db.execute('SELECT body FROM mentor_intent_versions WHERE owner=? AND id=? AND revision=?', (owner, receipt['id'], receipt['revision'])).fetchone()
        return json.loads(row[0])

    def replay(self, owner, operation, payload, identifier=''):
        with self.db() as db:
            return self._replay(db, owner, payload.request_id, self.fingerprints(operation, payload, identifier))

    def _receipt(self, db, owner, payload, fingerprint, row):
        db.execute('INSERT INTO mentor_intent_requests VALUES(?,?,?,?,?)', (owner, str(payload.request_id), fingerprint, row['id'], row['revision']))

    def _version(self, db, owner, row):
        db.execute('INSERT INTO mentor_intent_versions VALUES(?,?,?,?)', (row['id'], owner, row['revision'], dump(row)))

    def create(self, owner, payload, snapshot):
        fingerprint = self.fingerprint('create', payload)
        accepted = self.fingerprints('create', payload)
        source_key = f"library:{payload.library_id}" if payload.library_id else (f"discovery:{payload.discovery_id}:{payload.candidate_index}" if payload.discovery_id else f"manual:{payload.request_id}")
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = self._replay(db, owner, payload.request_id, accepted)
            if old:
                return old
            existing = db.execute('SELECT body FROM mentor_intents WHERE owner=? AND source_key=?', (owner, source_key)).fetchone()
            row = json.loads(existing[0]) if existing else None
            if not row and not payload.manual:
                rows = [json.loads(r[0]) for r in db.execute('SELECT body FROM mentor_intents WHERE owner=?',(owner,))]
                row = next((r for r in rows if (payload.library_id and payload.library_id==r.get('library_id'))
                    or (payload.discovery_id and any(m['discovery_id']==str(payload.discovery_id) and
                        m['candidate_index']==payload.candidate_index for m in matches(r)))),None)
                if not row:
                    candidates = [r for r in rows if same_mentor(r,snapshot)]
                    if len(candidates)==1:
                        row=candidates[0]
                        if payload.library_id:
                            row.update(library_id=payload.library_id,dataset_version=snapshot['dataset_version'])
                        else:
                            attach_report(row,snapshot)
                        row['preferences']['archived']=False
                        row.update(revision=row['revision']+1,updated_at=now())
                        db.execute('UPDATE mentor_intents SET body=? WHERE owner=? AND id=?',(dump(row),owner,row['id']))
                        self._version(db,owner,row)
            if row:
                if payload.library_id and row['preferences']['archived']:
                    row['preferences']['archived'] = False
                    row.update(revision=row['revision'] + 1, updated_at=now())
                    db.execute('UPDATE mentor_intents SET body=? WHERE owner=? AND id=?', (dump(row), owner, row['id']))
                    self._version(db, owner, row)
            else:
                count = db.execute('SELECT count(*) FROM mentor_intents WHERE owner=?', (owner,)).fetchone()[0]
                if count >= 1000:
                    raise Conflict('INTENT_LIMIT_REACHED')
                row = dict(snapshot, id=str(uuid4()), revision=1, created_at=now(), updated_at=now(), preferences=payload.preferences.model_dump(mode='json'))
                if snapshot.get('origin') == 'discovery':
                    row['preferences']['personal_info']['match_explanation'] = snapshot['target']['fit_reason']
                normalize_note_ids(row)
                db.execute('INSERT INTO mentor_intents VALUES(?,?,?,?)', (row['id'], owner, source_key, dump(row)))
                self._version(db, owner, row)
            self._receipt(db, owner, payload, fingerprint, row)
            return row

    def edit(self, owner, identifier, payload):
        fingerprint = self.fingerprint('edit', payload, identifier)
        accepted = self.fingerprints('edit', payload, identifier)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old = self._replay(db, owner, payload.request_id, accepted)
            if old:
                return old
            record = db.execute('SELECT body FROM mentor_intents WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
            if not record:
                return None
            row = normalize_note_ids(json.loads(record[0]))
            if row['revision'] != payload.expected_revision:
                raise Conflict('INTENT_REVISION_CONFLICT')
            info = ((row.get('preferences') or {}).get('personal_info') or {})
            previous = info.get('research_notes') if isinstance(info.get('research_notes'), list) else []
            preferences = payload.preferences.model_dump(mode='json')
            new_info = preferences.get('personal_info') or {}
            if isinstance(new_info.get('research_notes'), list):
                new_info['research_notes'] = inherit_note_ids(new_info['research_notes'], previous)
            row.update(revision=row['revision'] + 1, updated_at=now(), preferences=preferences)
            db.execute('UPDATE mentor_intents SET body=? WHERE owner=? AND id=?', (dump(row), owner, str(identifier)))
            self._version(db, owner, row)
            self._receipt(db, owner, payload, fingerprint, row)
            return row

    def reorder(self, owner, payload):
        fingerprint = self.fingerprint('reorder', payload)
        ids = [str(i) for i in payload.ids]
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            receipt = db.execute('SELECT fingerprint,result FROM mentor_intent_reorders WHERE owner=? AND request_id=?', (owner, str(payload.request_id))).fetchone()
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise Conflict('INTENT_REQUEST_CONFLICT')
                return json.loads(receipt['result'])
            if db.execute('SELECT 1 FROM mentor_intent_requests WHERE owner=? AND request_id=?', (owner, str(payload.request_id))).fetchone():
                raise Conflict('INTENT_REQUEST_CONFLICT')
            rows = {r['id']: normalize_note_ids(json.loads(r['body'])) for r in db.execute('SELECT id,body FROM mentor_intents WHERE owner=?', (owner,))}
            active = {i for i, r in rows.items() if not r['preferences']['archived']}
            if len(set(ids)) != len(ids) or set(ids) != active or set(payload.revisions) != active:
                raise Conflict('INTENT_ORDER_CONFLICT')
            if any(rows[i]['revision'] != payload.revisions[i] for i in ids):
                raise Conflict('INTENT_REVISION_CONFLICT')
            for position, identifier in enumerate(ids):
                row = rows[identifier]
                row['preferences']['position'] = position
                row.update(revision=row['revision'] + 1, updated_at=now())
                db.execute('UPDATE mentor_intents SET body=? WHERE owner=? AND id=?', (dump(row), owner, identifier))
                self._version(db, owner, row)
            result = [rows[i] for i in ids]
            db.execute('INSERT INTO mentor_intent_reorders VALUES(?,?,?,?)', (owner, str(payload.request_id), fingerprint, dump(result)))
            return result

    @staticmethod
    def public(row):
        data={k: v for k, v in repair_intent_homepage(row).items() if not k.startswith('_')}
        data['matches']=matches(data)
        item = Intent(**data)
        if item.origin == 'discovery':
            original = item.target.fit_reason
            address_candidate(item.target)
            info = item.preferences.personal_info
            if info.match_explanation == original:
                info.match_explanation = item.target.fit_reason
        for match in item.matches:
            address_candidate(match.target)
        return item
