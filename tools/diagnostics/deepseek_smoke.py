"""Bounded production diagnosis with one disposable synthetic identity and redacted output."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import secrets
from uuid import uuid4

import httpx2 as httpx
from fastapi_users.password import PasswordHelper
from sqlalchemy import delete

from baoyan.accounts import Accounts, AccountSettings, User, AccessToken
from baoyan.modules.profile_intake.assist import DeepSeekSettings
from baoyan.modules.profile_intake.store import ProfileStore


def safe_code(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', value) else None


async def provider_probe(config):
    """One small synthetic call only after the application check fails; never print response text."""
    async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
        try:
            response = await client.post(config.base + '/chat/completions',
                headers={'Authorization': 'Bearer ' + config.key},
                json={'model': config.model, 'max_tokens': 64, 'stream': False,
                      'response_format': {'type': 'json_object'}, 'thinking': {'type': 'disabled'},
                      'messages': [{'role': 'user', 'content': 'Synthetic connection test. Return JSON: {"ok":true}'}]})
            try:
                body = response.json()
            except ValueError:
                body = {}
            error = body.get('error') or {}
            message = str(error.get('message') or '').lower() if isinstance(error, dict) else ''
            categories = {'balance': ('balance', 'credit', 'quota'), 'authentication': ('authentication', 'api key', 'unauthorized'),
                          'model': ('model',), 'rate_limit': ('rate limit', 'too many'), 'parameter': ('parameter', 'invalid request')}
            print(json.dumps({'provider_http_status': response.status_code,
                'provider_error_type': safe_code(error.get('type')) if isinstance(error, dict) else None,
                'provider_error_code': safe_code(error.get('code')) if isinstance(error, dict) else None,
                'error_categories': [name for name, words in categories.items() if any(word in message for word in words)],
                'returned_model': safe_code(body.get('model')), 'usage': body.get('usage') if response.is_success else None,
                'raw_response_logged': False}), flush=True)
        except Exception as error:
            print(json.dumps({'provider_transport_error_type': type(error).__name__, 'raw_exception_logged': False}), flush=True)


async def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run as the authorized deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            name, value = line.split('=', 1)
            os.environ[name.strip()] = value
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    config = DeepSeekSettings.from_env()
    profiles = ProfileStore(Path(os.environ['XHS_APP_DATA_DIR']) / 'profile-intake.sqlite3')
    day = (datetime.now(timezone.utc) + timedelta(hours=8)).date().isoformat()
    with profiles.connection() as connection:
        count = connection.execute('SELECT count(*) FROM assist_calls WHERE day=?', (day,)).fetchone()[0]
    print(json.dumps({'configuration': {'requested_model': config.model, 'endpoint': config.base,
        'key_present': bool(config.key), 'profile_ai_enabled': os.environ.get('PROFILE_AI_ENABLED', '1') != '0',
        'daily_limit': os.environ.get('DAILY_AI_CALL_LIMIT', '200'), 'calls_reserved_today': count},
        'secrets_logged': False}), flush=True)
    identifier = uuid4()
    owner = str(identifier)
    email = f'deepseek-diagnostic-{uuid4().hex}@example.com'
    password = secrets.token_urlsafe(32)
    accounts = Accounts(AccountSettings.from_env())
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                session.add(User(id=identifier, email=email, display_name='合成诊断账号',
                    hashed_password=PasswordHelper().hash(password), is_active=True, is_verified=True, is_superuser=False))
                await session.commit()
            headers = {'Origin': 'https://yanluai.cn', 'X-Workspace-Client': 'web'}
            async with httpx.AsyncClient(base_url='https://yanluai.cn', headers=headers, timeout=85) as client:
                login = await client.post('/web-api/auth/login', data={'username': email, 'password': password})
                print(json.dumps({'synthetic_login_status': login.status_code}), flush=True)
                if login.status_code != 204:
                    return
                response = await client.post('/web-api/profile-intake/assist/suggest-fields',
                    json={'payload': {'major': '计算机科学与技术'}, 'consent': True, 'request_id': str(uuid4())})
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                detail = body.get('detail') or {}
                fields = body.get('field_ids')
                good = response.status_code == 200 and isinstance(fields, list) and bool(fields)
                print(json.dumps({'application_status': response.status_code,
                    'application_error_code': safe_code(detail.get('code')) if isinstance(detail, dict) else None,
                    'valid_field_count': len(fields) if isinstance(fields, list) else 0,
                    'live_deepseek_passed': good, 'usage': body.get('model_usage', {}).get('token_usage') if good else None,
                    'response_text_logged': False}), flush=True)
                if not good:
                    await provider_probe(config)
        finally:
            with profiles.connection() as connection:
                for table in ('profiles', 'drafts', 'questionnaire_drafts', 'assist_calls'):
                    connection.execute(f'DELETE FROM {table} WHERE owner=?', (owner,))
            async with accounts.sessions() as session:
                await session.execute(delete(AccessToken).where(AccessToken.user_id == identifier))
                await session.execute(delete(User).where(User.id == identifier))
                await session.commit()
            print(json.dumps({'synthetic_identity_and_records_removed': True}), flush=True)


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except Exception as error:
        # Exception strings can include URLs, headers or private configuration.
        print(json.dumps({'diagnostic_error_type': type(error).__name__, 'raw_exception_logged': False}), flush=True)
        raise SystemExit(1)
