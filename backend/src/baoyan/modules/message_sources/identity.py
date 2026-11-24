"""Bind an app-scoped identity through a provider's website OAuth flow."""
import asyncio
import hashlib
from http.client import HTTPSConnection, HTTPException as HTTPClientError
import json
import os
import secrets
import sqlite3
import time
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .inbox import database

Provider = Literal['qq', 'wechat']
PREFIX = {'qq': 'BAOYAN_QQ_CONNECT', 'wechat': 'BAOYAN_WECHAT_OPEN'}
AUTHORIZE = {'qq': 'https://graph.qq.com/oauth2.0/authorize',
             'wechat': 'https://open.weixin.qq.com/connect/qrconnect'}


class IdentityStatus(BaseModel):
    provider: Provider
    configured: bool
    linked: bool


class Authorization(BaseModel):
    url: str


class ReturnCode(BaseModel):
    state: str = Field(min_length=32, max_length=128)
    code: str = Field(min_length=1, max_length=512)


def settings(provider):
    prefix = PREFIX[provider]
    return (os.environ.get(prefix + '_APP_ID', '').strip(),
            os.environ.get(prefix + '_APP_SECRET', '').strip())


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS message_identities(
        owner TEXT NOT NULL, provider TEXT NOT NULL, app TEXT NOT NULL, subject TEXT NOT NULL,
        PRIMARY KEY(owner,provider), UNIQUE(provider,app,subject))""")
    db.execute("""CREATE TABLE IF NOT EXISTS message_authorizations(
        owner TEXT NOT NULL, provider TEXT NOT NULL, app TEXT NOT NULL, digest TEXT NOT NULL,
        expires INTEGER NOT NULL, claimed INTEGER NOT NULL, PRIMARY KEY(owner,provider))""")


def failure(code, status=409):
    return HTTPException(status, detail={'code': code})


def provider_json(host, path, params):
    # Fixed TLS hosts. Provider secrets never enter request logs or redirect targets.
    connection = HTTPSConnection(host, timeout=10)
    try:
        connection.request('GET', path + '?' + urlencode(params), headers={'Accept': 'application/json'})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError('Authorization service unavailable')
        data = response.read(65_537)
        if len(data) > 65_536:
            raise ValueError('Authorization response too large')
        return json.loads(data)
    finally:
        connection.close()


def subject_from_code(provider, app, secret, redirect_uri, code):
    if provider == 'wechat':
        reply = provider_json('api.weixin.qq.com', '/sns/oauth2/access_token', {
            'appid': app, 'secret': secret, 'code': code, 'grant_type': 'authorization_code'})
        if not reply.get('access_token'):
            raise ValueError('Missing authorization')
    else:
        token = provider_json('graph.qq.com', '/oauth2.0/token', {
            'client_id': app, 'client_secret': secret, 'code': code, 'redirect_uri': redirect_uri,
            'grant_type': 'authorization_code', 'fmt': 'json'})['access_token']
        reply = provider_json('graph.qq.com', '/oauth2.0/me', {'access_token': token, 'fmt': 'json'})
        if str(reply.get('client_id')) != app:
            raise ValueError('QQ application mismatch')
    subject = reply['openid']
    if not isinstance(subject, str) or not 1 <= len(subject.strip()) <= 256:
        raise ValueError('Invalid account identifier')
    return hashlib.sha256(subject.encode()).hexdigest()


def create_router(path, owner_dependency, public_origin):
    router = APIRouter(prefix='/web-api/message-identities', tags=['message-identities'])

    @router.get('', response_model=list[IdentityStatus])
    def list_identities(owner: str = Depends(owner_dependency)):
        with database(path) as db:
            initialize(db)
            rows = dict(db.execute('SELECT provider,app FROM message_identities WHERE owner=?', (owner,)))
        return [IdentityStatus(provider=p, linked=p in rows and rows[p] == settings(p)[0],
                               configured=all(settings(p)) and public_origin.startswith('https://'))
                for p in PREFIX]

    def configuration(provider):
        app, secret = settings(provider)
        if not app or not secret or not public_origin.startswith('https://'):
            raise failure('IDENTITY_NOT_CONFIGURED', 503)
        return app, secret, f'{public_origin}/connect-source/{provider}'

    @router.post('/{provider}/start', response_model=Authorization)
    def start(provider: Provider, owner: str = Depends(owner_dependency)):
        app, _, redirect = configuration(provider)
        state = secrets.token_hex(24)
        now = int(time.time())
        with database(path) as db:
            initialize(db)
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM message_authorizations WHERE expires<=?', (now,))
            db.execute('INSERT OR REPLACE INTO message_authorizations VALUES(?,?,?,?,?,0)',
                       (owner, provider, app, hashlib.sha256(state.encode()).hexdigest(), now + 600))
        params = {'response_type': 'code', 'redirect_uri': redirect, 'state': state}
        if provider == 'wechat':
            params.update(appid=app, scope='snsapi_login')
        else:
            params.update(client_id=app, scope='get_user_info')
        return Authorization(url=AUTHORIZE[provider] + '?' + urlencode(params)
                             + ('#wechat_redirect' if provider == 'wechat' else ''))

    @router.post('/{provider}/finish', response_model=IdentityStatus)
    async def finish(provider: Provider, payload: ReturnCode, owner: str = Depends(owner_dependency)):
        app, secret, redirect = configuration(provider)
        key = (owner, provider, app, hashlib.sha256(payload.state.encode()).hexdigest())
        where = 'owner=? AND provider=? AND app=? AND digest=? AND expires>?'
        with database(path) as db:
            initialize(db)
            if not db.execute('UPDATE message_authorizations SET claimed=1 WHERE claimed=0 AND ' + where,
                              (*key, int(time.time()))).rowcount:
                raise failure('IDENTITY_REQUEST_EXPIRED')
        try:
            subject = await asyncio.to_thread(subject_from_code, provider, app, secret, redirect, payload.code)
        except (OSError, HTTPClientError, KeyError, TypeError, ValueError, AttributeError):
            raise failure('IDENTITY_EXCHANGE_FAILED', 502) from None
        with database(path) as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('DELETE FROM message_authorizations WHERE claimed=1 AND ' + where,
                              (*key, int(time.time()))).rowcount:
                raise failure('IDENTITY_REQUEST_EXPIRED')
            previous = db.execute('SELECT app,subject FROM message_identities WHERE owner=? AND provider=?',
                                  (owner, provider)).fetchone()
            if previous and previous["app"] == app and previous["subject"] != subject:
                raise failure('IDENTITY_ALREADY_LINKED')
            if not previous or previous["app"] != app:
                try:
                    db.execute("""INSERT INTO message_identities VALUES(?,?,?,?)
                        ON CONFLICT(owner,provider) DO UPDATE SET app=excluded.app,subject=excluded.subject""",
                               (owner, provider, app, subject))
                except sqlite3.IntegrityError:
                    raise failure('IDENTITY_ALREADY_LINKED') from None
        return IdentityStatus(provider=provider, configured=True, linked=True)

    @router.delete('/{provider}', status_code=204)
    def unlink(provider: Provider, owner: str = Depends(owner_dependency)):
        with database(path) as db:
            initialize(db)
            db.execute('DELETE FROM message_authorizations WHERE owner=? AND provider=?', (owner, provider))
            db.execute('DELETE FROM message_identities WHERE owner=? AND provider=?', (owner, provider))
    return router
