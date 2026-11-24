"""Structured resume content per document revision, and replayable extraction results.

Content lives in its own table keyed by (document_id, revision), never inside the document JSON,
so code without this module still reads every document (the derived `body` stays a full text copy)
and a revision written by such code simply has no structured content.
"""
from .model import ResumeContent

SCHEMA = '''
  CREATE TABLE IF NOT EXISTS resume_contents(document_id TEXT NOT NULL, owner TEXT NOT NULL,
    revision INTEGER NOT NULL, template TEXT NOT NULL, content TEXT NOT NULL, PRIMARY KEY(document_id, revision));
  CREATE INDEX IF NOT EXISTS resume_contents_owner ON resume_contents(owner);
  CREATE TABLE IF NOT EXISTS resume_extractions(owner TEXT NOT NULL, request_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL, state TEXT NOT NULL, created_at TEXT NOT NULL, result TEXT, error TEXT,
    PRIMARY KEY(owner, request_id));
'''
EXCLUDED = {'content', 'template'}


def init_resume(db):
    db.executescript(SCHEMA)


def attach(db, owner, record):
    """Fill `content`/`template` of a document revision read from its JSON body."""
    row = db.execute('SELECT template, content FROM resume_contents WHERE document_id=? AND owner=? AND revision=?',
                     (str(record.id), owner, record.revision)).fetchone()
    record.content = ResumeContent.model_validate_json(row['content']) if row else None
    record.template = row['template'] if row else None
    return record


def write_version(db, owner, record):
    """Structured content of a new revision; a revision without content clears any stale row."""
    db.execute('DELETE FROM resume_contents WHERE document_id=? AND revision=?', (str(record.id), record.revision))
    if record.content is not None:
        db.execute('INSERT INTO resume_contents VALUES(?,?,?,?,?)', (str(record.id), owner, record.revision,
                   record.template or 'classic', record.content.model_dump_json()))


def remove(db, owner, identifier):
    db.execute('DELETE FROM resume_contents WHERE document_id=? AND owner=?', (str(identifier), owner))
