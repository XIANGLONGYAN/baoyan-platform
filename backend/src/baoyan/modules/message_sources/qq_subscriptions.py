"""QQ group-number requests and owner-scoped notification preferences."""
import hashlib
import json
import os
import re
import secrets
import time

from . import bindings

DEFAULT_TERMS = ('报名', '入营', '复试', '面试', '材料', '截止', '推免', '夏令营', '录取', '预推免', '时间调整')
QUESTION = re.compile(r'请问|有没有|有无|有人知道|有谁知道|怎么报|啥时候|什么时候|[?？]\s*$|[吗么]\s*[。！!]?\s*$')


def initialize(db):
    db.execute('CREATE TABLE IF NOT EXISTS qq_alert_matches(alert_id INTEGER PRIMARY KEY, target TEXT NOT NULL)')
    db.execute('''CREATE TABLE IF NOT EXISTS qq_requests (
        owner TEXT NOT NULL, number TEXT NOT NULL, digest TEXT UNIQUE, expires_at INTEGER, failure TEXT,
        PRIMARY KEY(owner,number))''')
    db.execute("""CREATE TABLE IF NOT EXISTS qq_revoked_handoffs (
        digest TEXT NOT NULL, group_id TEXT NOT NULL, expires_at INTEGER NOT NULL,
        PRIMARY KEY(digest,group_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS qq_handoff_issues (
        serial INTEGER PRIMARY KEY AUTOINCREMENT, digest TEXT NOT NULL UNIQUE)""")
    db.execute("""CREATE TABLE IF NOT EXISTS qq_handoff_departures (
        group_id TEXT PRIMARY KEY, through_serial INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS qq_bound_numbers (
        owner TEXT NOT NULL, group_id TEXT NOT NULL, number TEXT NOT NULL,
        PRIMARY KEY(owner,group_id), UNIQUE(owner,number))""")
    db.execute('''CREATE TABLE IF NOT EXISTS qq_rules (
        owner TEXT NOT NULL, group_id TEXT NOT NULL, mode TEXT NOT NULL,
        includes TEXT NOT NULL, excludes TEXT NOT NULL, targets TEXT NOT NULL,
        PRIMARY KEY(owner,group_id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS qq_full_receipts (
        owner TEXT NOT NULL, group_id TEXT NOT NULL, received_at INTEGER NOT NULL, PRIMARY KEY(owner,group_id))''')


def numbers():
    try:
        value = json.loads(os.environ.get('BAOYAN_QQ_VERIFIED_GROUP_NUMBERS', '{}'))
    except ValueError as exc:
        raise bindings.BindingError('QQ_BINDING_CONFIGURATION') from exc
    if not isinstance(value, dict) or not all(
        re.fullmatch(r'[1-9][0-9]{4,11}', n) and isinstance(g, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', g)
        for n, g in value.items()
    ) or len(set(value.values())) != len(value):
        raise bindings.BindingError('QQ_BINDING_CONFIGURATION')
    pilots = bindings.pilot_groups()
    return {n: g for n, g in value.items() if g in pilots}


def full_enabled(group):
    try:
        groups = json.loads(os.environ.get('BAOYAN_QQ_FULL_MESSAGE_GROUPS', '[]'))
    except ValueError:
        return False
    return isinstance(groups, list) and group in groups


def request_status(db, owner, mapping):
    return [{'number': row['number'], 'code': bindings.group_code(mapping[row['number']]) if row['number'] in mapping else None,
             'failure': row['failure'] if (row['expires_at'] or 0) >= int(time.time()) else None}
            for row in db.execute('SELECT number,failure,expires_at FROM qq_requests WHERE owner=? ORDER BY rowid', (owner,))]


def add_request(path, owner, number):
    from .inbox import database
    with database(path) as db:
        db.execute('INSERT OR IGNORE INTO qq_requests(owner,number) VALUES(?,?)', (owner, number))


def issue_handoff(path, owner, number):
    from .inbox import database
    token = secrets.token_urlsafe(24)
    digest = hashlib.sha256(token.encode()).hexdigest()
    with database(path) as db:
        db.execute('BEGIN IMMEDIATE')
        now = int(time.time())
        expiry = now + bindings.CODE_LIFETIME
        changed = db.execute('UPDATE qq_requests SET digest=?, expires_at=?,failure=NULL WHERE owner=? AND number=?',
                             (digest, expiry, owner, number))
        if not changed.rowcount:
            raise bindings.BindingError('QQ_GROUP_UNKNOWN')
        db.execute("""DELETE FROM qq_handoff_issues WHERE NOT EXISTS (
            SELECT 1 FROM qq_requests WHERE qq_requests.digest=qq_handoff_issues.digest AND expires_at>=?
        )""", (now,))
        db.execute('INSERT INTO qq_handoff_issues(digest) VALUES (?)', (digest,))
    return {'command': '/connect ' + token, 'expires_at': expiry}


def revoke_group_handoffs(db, group):
    # Handoffs can be issued before a number has a configured group. A per-group
    # issuance watermark retires them only for the departed group.
    db.execute("""INSERT INTO qq_handoff_departures
        VALUES (?, coalesce((SELECT seq FROM sqlite_sequence WHERE name='qq_handoff_issues'), 0))
        ON CONFLICT(group_id) DO UPDATE SET through_serial=excluded.through_serial""", (group,))


def accept_handoff(path, group, token, author):
    from .inbox import database
    if not bindings.binding_enabled():
        return
    author = author if isinstance(author, dict) else {}
    member = author.get('member_openid')
    digest = hashlib.sha256(token.encode()).hexdigest()
    with database(path) as db:
        db.execute('BEGIN IMMEDIATE')
        # Older pending commands do not have a verified issuance order. The
        # caller can request a new code; existing bindings remain usable.
        req = db.execute("""SELECT r.owner,r.number FROM qq_requests r
            JOIN qq_handoff_issues i ON i.digest=r.digest
            LEFT JOIN qq_handoff_departures d ON d.group_id=?
            WHERE r.digest=? AND r.expires_at>=? AND i.serial>coalesce(d.through_serial,0)
        """, (group, digest, int(time.time()))).fetchone()
        presence = bindings.group_presence(db, group)
        if not req or db.execute('SELECT 1 FROM qq_revoked_handoffs WHERE digest=? AND group_id=?', (digest, group)).fetchone():
            return
        if numbers().get(req['number']) != group or (presence and presence['departed']):
            return
        if author.get('member_role') not in ('owner', 'admin') or not isinstance(member, str) or not member or author.get('bot'):
            failure = 'role_unavailable' if not author.get('member_role') else 'administrator_required'
            db.execute('UPDATE qq_requests SET failure=? WHERE digest=?', (failure, digest))
            return
        owner = req['owner']
        db.execute('INSERT OR IGNORE INTO qq_bindings VALUES (?,?,?,0,NULL)', (owner, group, member))
        db.execute('INSERT INTO qq_group_presence VALUES (?,0,0,1) ON CONFLICT(group_id) DO UPDATE SET legacy_revoked=1', (group,))
        enable_default(db, owner, group)
        remember_number(db, owner, group, req['number'])


def remember_number(db, owner, group, number):
    # Persist only the association confirmed during an authorized group callback.
    db.execute('INSERT OR REPLACE INTO qq_bound_numbers VALUES (?,?,?)', (owner, group, number))
    db.execute('DELETE FROM qq_handoff_issues WHERE digest=(SELECT digest FROM qq_requests WHERE owner=? AND number=?)',
               (owner, number))
    db.execute('UPDATE qq_requests SET digest=NULL,expires_at=NULL WHERE owner=? AND number=?', (owner, number))


def forget_number(db, owner, group):
    # A pending command has no trusted group until the signed callback arrives.
    # Retire it for this group only, including handoffs created by older versions.
    now = int(time.time())
    db.execute('DELETE FROM qq_revoked_handoffs WHERE expires_at<?', (now,))
    db.execute("""INSERT OR IGNORE INTO qq_revoked_handoffs SELECT digest,?,expires_at FROM qq_requests
                  WHERE owner=? AND digest IS NOT NULL AND expires_at>=?""", (group, owner, now))
    row = db.execute('SELECT number FROM qq_bound_numbers WHERE owner=? AND group_id=?', (owner, group)).fetchone()
    if row:
        db.execute('DELETE FROM qq_requests WHERE owner=? AND number=?', (owner, row['number']))
        db.execute('DELETE FROM qq_bound_numbers WHERE owner=? AND group_id=?', (owner, group))
        return
    # Remove a legacy request when its number can still be resolved.
    try:
        mapping = numbers()
    except bindings.BindingError:
        return
    for number, mapped in mapping.items():
        if mapped == group:
            db.execute('DELETE FROM qq_requests WHERE owner=? AND number=?', (owner, number))


def enable_default(db, owner, group):
    source = 'qq:' + group
    new = db.execute('INSERT OR IGNORE INTO subscriptions VALUES(?,?,?)',
                     (owner, source, json.dumps(DEFAULT_TERMS, ensure_ascii=False))).rowcount
    if new:
        db.execute("INSERT OR IGNORE INTO qq_rules VALUES(?,?,'default','[]','[]','[]')", (owner, group))


def save_rules(path, owner, code, rules):
    from .inbox import database
    group = bindings.resolve_pilot(code)
    with database(path) as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM qq_bindings WHERE owner=? AND group_id=?', (owner, group)).fetchone():
            raise bindings.BindingError('QQ_BINDING_INACTIVE')
        db.execute('INSERT OR REPLACE INTO qq_rules VALUES(?,?,?,?,?,?)',
                   (owner, group, rules.mode, json.dumps(rules.includes), json.dumps(rules.excludes), json.dumps(rules.targets)))
        words = rules.includes if rules.mode == 'custom' else DEFAULT_TERMS
        db.execute('INSERT INTO subscriptions VALUES(?,?,?) ON CONFLICT(owner,source) DO UPDATE SET keywords=excluded.keywords',
                   (owner, 'qq:' + group, json.dumps(words or DEFAULT_TERMS)))


def rule_for(db, owner, group):
    row = db.execute('SELECT * FROM qq_rules WHERE owner=? AND group_id=?', (owner, group)).fetchone()
    if row:
        return {'mode': row['mode'], **{key: json.loads(row[key]) for key in ('includes', 'excludes', 'targets')}}


def matches(rule, text):
    value = text.casefold()
    if any(term.casefold() in value for term in rule['excludes']):
        return False
    if rule['mode'] == 'custom':
        return any(term.casefold() in value for term in rule['includes'])
    if QUESTION.search(value) or not any(term in value for term in DEFAULT_TERMS):
        return False
    return bool(re.search(
        r'通知|公告|名单|请.{0,16}(?:提交|准备|查收|参加|报名)|(?:需|须|务必|要求).{0,8}(?:提交|上传|补交|报名)|'
        r'调整(?:为|至)|延[长迟期]至|提前至|开放|开始接受|公布|截止(?:到|至|时间为)|'
        r'[0-9一二三四五六七八九十]+[月日号点时]|https?://', value,
    ))
