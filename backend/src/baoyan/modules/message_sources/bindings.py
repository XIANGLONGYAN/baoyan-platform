"""Persistent binding and status for an operator-approved QQ team bot."""
import hashlib
import json
import os
import re
import secrets
import time
from urllib.parse import urlsplit

CODE_LIFETIME = 600
COMMAND = re.compile(r'/(bind|test) ([A-Za-z0-9_-]{32})')


class BindingError(ValueError):
    pass


def initialize(db):
    from . import qq_subscriptions as subs
    subs.initialize(db)
    db.execute("""CREATE TABLE IF NOT EXISTS qq_group_presence (
        group_id TEXT PRIMARY KEY, event_at INTEGER NOT NULL, departed INTEGER NOT NULL,
        legacy_revoked INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS qq_bindings (
        owner TEXT NOT NULL, group_id TEXT NOT NULL, member_id TEXT NOT NULL,
        paused INTEGER NOT NULL, tested_at INTEGER, PRIMARY KEY(owner, group_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS qq_challenges (
        digest TEXT PRIMARY KEY, owner TEXT NOT NULL, group_id TEXT NOT NULL, kind TEXT NOT NULL,
        expires_at INTEGER NOT NULL, failure TEXT, UNIQUE(owner,group_id,kind))""")


def pilot_groups():
    try:
        config = json.loads(os.environ.get('BAOYAN_QQ_PILOT_GROUPS', '{}'))
    except json.JSONDecodeError as error:
        raise BindingError('QQ_BINDING_CONFIGURATION') from error
    if not isinstance(config, dict) or any(
        not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', group_id)
        or not isinstance(label, str) or not 1 <= len(label.strip()) <= 80
        for group_id, label in config.items()
    ):
        raise BindingError('QQ_BINDING_CONFIGURATION')
    return config


def card_url():
    value = os.environ.get('BAOYAN_QQ_BOT_CARD_URL', '').strip()
    try:
        url = urlsplit(value)
        if (
            url.scheme == 'https' and url.hostname in ('qun.qq.com', 'qm.qq.com', 'q.qq.com', 'bot.q.qq.com')
            and url.port in (None, 443) and not url.username and not url.password
        ):
            return value
    except ValueError:
        pass
    return ''


def group_code(group_id):
    return hashlib.sha256(group_id.encode()).hexdigest()[:20]


def resolve_pilot(code):
    for group_id in pilot_groups():
        if secrets.compare_digest(group_code(group_id), code):
            return group_id
    raise BindingError('QQ_GROUP_UNKNOWN')


def binding_enabled():
    return bool(card_url() and os.environ.get('BAOYAN_QQ_APP_ID') and os.environ.get('BAOYAN_QQ_SECRET'))


def group_presence(db, group_id):
    return db.execute('SELECT * FROM qq_group_presence WHERE group_id=?', (group_id,)).fetchone()


def update_presence(path, group_id, event_at, *, departed):
    from .inbox import database

    with database(path) as db:
        db.execute('BEGIN IMMEDIATE')
        seen = group_presence(db, group_id)
        if seen and (event_at < seen['event_at'] or (event_at == seen['event_at'] and not departed)):
            return
        db.execute("""INSERT INTO qq_group_presence VALUES (?, ?, ?, ?)
            ON CONFLICT(group_id) DO UPDATE SET event_at=excluded.event_at,departed=excluded.departed,
            legacy_revoked=max(qq_group_presence.legacy_revoked,excluded.legacy_revoked)""",
            (group_id, event_at, departed, departed))
        if departed:
            db.execute('DELETE FROM qq_rules WHERE group_id=?', (group_id,))
            db.execute('DELETE FROM qq_full_receipts WHERE group_id=?', (group_id,))
            from .qq_subscriptions import numbers
            try:
                mapped_numbers = numbers()
            except BindingError:
                # Revocation takes effect even while the deployment mapping needs repair.
                mapped_numbers = {}
            for number, mapped in mapped_numbers.items():
                if mapped == group_id:
                    db.execute('UPDATE qq_requests SET digest=NULL,expires_at=NULL WHERE number=?', (number,))
            db.execute('DELETE FROM qq_bindings WHERE group_id=?', (group_id,))
            db.execute('DELETE FROM qq_challenges WHERE group_id=?', (group_id,))
            db.execute('DELETE FROM subscriptions WHERE source=?', ('qq:' + group_id,))
            db.execute('DELETE FROM paused_subscriptions WHERE source=?', ('qq:' + group_id,))


def active_group_ids(db, owner, legacy_groups):
    pilots = pilot_groups()
    retired = {row[0] for row in db.execute('SELECT group_id FROM qq_group_presence WHERE legacy_revoked=1')}
    authorized = set(legacy_groups).difference(pilots, retired)
    bindings = db.execute("""
        SELECT b.group_id FROM qq_bindings b LEFT JOIN qq_group_presence p ON b.group_id=p.group_id
        WHERE b.owner=? AND b.paused=0 AND coalesce(p.departed,0)=0
    """, (owner,))
    authorized.update(row['group_id'] for row in bindings if row['group_id'] in pilots)
    return authorized


def connection_details(path, owner):
    from .inbox import database

    from . import qq_subscriptions as subs
    enabled = binding_enabled()
    groups = []
    with database(path) as db:
        db.execute('BEGIN')
        requests = subs.request_status(db, owner)
        for group_id, label in pilot_groups().items():
            seen = group_presence(db, group_id)
            row = db.execute(
                'SELECT paused,tested_at FROM qq_bindings WHERE owner=? AND group_id=?', (owner, group_id),
            ).fetchone()
            pending = db.execute("""SELECT kind,expires_at,failure FROM qq_challenges
                WHERE owner=? AND group_id=? AND expires_at>=? ORDER BY expires_at DESC LIMIT 1""",
                (owner, group_id, int(time.time()))).fetchone()
            state = 'departed' if seen and seen['departed'] else (
                'unbound' if not row else 'paused' if row['paused'] else 'active'
            )
            full = subs.full_enabled(group_id)
            receipt = db.execute('SELECT received_at FROM qq_full_receipts WHERE owner=? AND group_id=?', (owner, group_id)).fetchone() if row and full else None
            source = 'qq:' + group_id
            subscribed = db.execute('SELECT 1 FROM subscriptions WHERE owner=? AND source=?', (owner, source)).fetchone()
            paused = db.execute('SELECT 1 FROM paused_subscriptions WHERE owner=? AND source=?', (owner, source)).fetchone()
            groups.append({
                'full_state': 'verified' if receipt else 'awaiting_event' if full else 'mentions_only',
                'monitoring': bool(state == 'active' and subscribed and not paused),
                'rules': subs.rule_for(db, owner, group_id) if row else None,
                'code': group_code(group_id), 'label': label, 'state': state,
                'last_test_at': row['tested_at'] if row else None,
                'pending': dict(pending) if pending else None,
            })
    return {'enabled': enabled, 'card_url': card_url(), 'groups': groups, 'requests': requests}


def begin_challenge(path, owner, code, kind):
    from .inbox import database

    if not binding_enabled():
        raise BindingError('QQ_BINDING_UNAVAILABLE')
    group_id = resolve_pilot(code)
    token = secrets.token_urlsafe(24)
    now = int(time.time())
    expiry = now + CODE_LIFETIME
    with database(path) as db:
        db.execute('BEGIN IMMEDIATE')
        presence = group_presence(db, group_id)
        if presence and presence['departed']:
            raise BindingError('QQ_BOT_DEPARTED')
        existing = db.execute(
            'SELECT paused FROM qq_bindings WHERE owner=? AND group_id=?', (owner, group_id),
        ).fetchone()
        if kind == 'test' and (not existing or existing['paused']):
            raise BindingError('QQ_BINDING_INACTIVE')
        if kind == 'bind' and existing:
            raise BindingError('QQ_ALREADY_BOUND')
        db.execute('DELETE FROM qq_challenges WHERE expires_at<?', (now,))
        db.execute('DELETE FROM qq_challenges WHERE owner=? AND group_id=? AND kind=?', (owner, group_id, kind))
        db.execute('INSERT INTO qq_challenges VALUES (?, ?, ?, ?, ?, NULL)',
                   (hashlib.sha256(token.encode()).hexdigest(), owner, group_id, kind, expiry))
    return {'command': f'/{kind} {token}', 'expires_at': expiry}


def accept_command(path, group_id, content, author):
    """Handle a challenge received in an authenticated provider event."""
    from .inbox import database

    match = COMMAND.fullmatch(content.strip())
    if not match or not binding_enabled() or group_id not in pilot_groups():
        return
    kind, token = match.groups()
    digest = hashlib.sha256(token.encode()).hexdigest()
    now = int(time.time())
    with database(path) as db:
        db.execute('BEGIN IMMEDIATE')
        presence = group_presence(db, group_id)
        if presence and presence['departed']:
            return
        challenge = db.execute("""SELECT owner FROM qq_challenges
            WHERE digest=? AND group_id=? AND kind=? AND expires_at>=?""", (digest, group_id, kind, now)).fetchone()
        if not challenge:
            return
        owner = challenge['owner']
        if not isinstance(author, dict):
            author = {}
        role = author.get('member_role')
        member = author.get('member_openid')
        if role not in ('owner', 'admin') or not isinstance(member, str) or not member or author.get('bot'):
            failure = 'role_unavailable' if not role else 'administrator_required'
            db.execute('UPDATE qq_challenges SET failure=? WHERE digest=?', (failure, digest))
            return
        if kind == 'bind':
            from . import qq_subscriptions as subs
            if any(req['code'] == group_code(group_id) for req in subs.request_status(db, owner)):
                subs.enable_default(db, owner, group_id)
                for number, mapped in subs.numbers().items():
                    if mapped == group_id:
                        db.execute('UPDATE qq_requests SET digest=NULL,expires_at=NULL WHERE owner=? AND number=?', (owner, number))
            db.execute('INSERT OR IGNORE INTO qq_bindings VALUES (?, ?, ?, 0, NULL)', (owner, group_id, member))
            db.execute("""INSERT INTO qq_group_presence VALUES (?, 0, 0, 1)
                ON CONFLICT(group_id) DO UPDATE SET legacy_revoked=1""", (group_id,))
        else:
            updated = db.execute("""UPDATE qq_bindings SET tested_at=?
                WHERE owner=? AND group_id=? AND member_id=? AND paused=0""", (now, owner, group_id, member))
            if not updated.rowcount:
                db.execute("UPDATE qq_challenges SET failure='different_administrator' WHERE digest=?", (digest,))
                return
        db.execute('DELETE FROM qq_challenges WHERE digest=?', (digest,))


def set_binding_state(path, owner, code, state):
    from .inbox import database

    group_id = resolve_pilot(code)
    with database(path) as db:
        db.execute('BEGIN IMMEDIATE')
        if state == 'unbound':
            from .qq_subscriptions import numbers
            for number, mapped in numbers().items():
                if mapped == group_id:
                    db.execute('DELETE FROM qq_requests WHERE owner=? AND number=?', (owner, number))
            db.execute('DELETE FROM qq_rules WHERE owner=? AND group_id=?', (owner, group_id))
            db.execute('DELETE FROM qq_full_receipts WHERE owner=? AND group_id=?', (owner, group_id))
            db.execute('DELETE FROM qq_bindings WHERE owner=? AND group_id=?', (owner, group_id))
            fields = (owner, 'qq:' + group_id)
            db.execute('DELETE FROM subscriptions WHERE owner=? AND source=?', fields)
            db.execute('DELETE FROM paused_subscriptions WHERE owner=? AND source=?', fields)
        else:
            changed = db.execute('UPDATE qq_bindings SET paused=? WHERE owner=? AND group_id=?',
                                 (state == 'paused', owner, group_id))
            if not changed.rowcount:
                raise BindingError('QQ_BINDING_INACTIVE')
        db.execute('DELETE FROM qq_challenges WHERE owner=? AND group_id=?', (owner, group_id))
