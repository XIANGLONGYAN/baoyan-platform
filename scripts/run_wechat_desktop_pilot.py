"""Run an isolated loopback workbench for desktop-link acceptance, without collectors."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from uuid import uuid4

import httpx
from fastapi_users.password import PasswordHelper
from baoyan.accounts import Accounts, AccountSettings, User, UserDatabase

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'var/wechat-desktop-pilot'


async def provision(origin, login):
    accounts = Accounts(AccountSettings(PRIVATE / 'accounts', public_origin=origin,
                        registration_mode='closed', mail_backend='disabled'))
    await accounts.init()
    try:
        async with accounts.sessions() as session:
            if await UserDatabase(session, User).get_by_email(login['email']) is None:
                session.add(User(id=uuid4(), email=login['email'], display_name='公众号轻量联调',
                            hashed_password=PasswordHelper().hash(login['password']),
                            is_verified=True, is_active=True))
                await session.commit()
    finally:
        await accounts.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18441)
    parser.add_argument('--tick', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.tick:
        from baoyan.accounts import can_run_background_job
        from baoyan.modules.information_search.follow_runner import run_daily_wechat
        from baoyan.modules.information_search.follows import Store
        from baoyan.modules.message_sources.scheduled_sources import run
        from baoyan.modules.xiaohongshu.settings import Settings
        expected = {'XHS_APP_DATA_DIR':PRIVATE/'state', 'ACCOUNT_DATA_DIR':PRIVATE/'accounts',
                    'BAOYAN_MESSAGE_DB':PRIVATE/'state/message-sources.sqlite3'}
        if any(Path(os.environ.get(name,'')).resolve()!=target.resolve() for name,target in expected.items()):
            raise RuntimeError('Pilot scheduler requires the matching isolated web/account/database paths')
        settings = Settings.from_env()
        run_daily_wechat(Store(settings.data_dir / 'information-follows.sqlite3'),
                         now=int(time.time()), owner_active=can_run_background_job, clock=time.time)
        run(settings)
        return
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    login_file = PRIVATE / 'login.json'
    if not login_file.exists():
        login_file.write_text(json.dumps({'email':'desktop-pilot@example.com',
                             'password':secrets.token_urlsafe(32)}), encoding='utf-8')
    if os.name != 'nt':
        PRIVATE.chmod(0o700)
        login_file.chmod(0o600)
    origin = f'http://localhost:{args.port}'
    asyncio.run(provision(origin, json.loads(login_file.read_text(encoding='utf-8'))))
    env = dict(os.environ, ACCOUNT_DATA_DIR=str(PRIVATE / 'accounts'),
               ACCOUNT_PUBLIC_ORIGIN=origin, ACCOUNT_REGISTRATION_MODE='closed',
               ACCOUNT_MAIL_BACKEND='disabled', XHS_APP_DATA_DIR=str(PRIVATE / 'state'),
               XHS_COLLECTION_ENABLED='0', BAOYAN_WERSS_URL='',
               BAOYAN_MESSAGE_DB=str(PRIVATE / 'state/message-sources.sqlite3'),
               MODEL_API_KEY='', DEEPSEEK_API_KEY='', PYTHONIOENCODING='utf-8')
    if os.name == 'nt':
        sys.path.insert(0, str(ROOT / 'backend/examples'))
        from local_model_credentials import load_config

        model = load_config()
        if model:
            env.update(MODEL_PROVIDER='api', MODEL_API_BASE=model['base_url'],
                       MODEL_NAME=model['model'], MODEL_API_KEY=model['api_key'])
    with (PRIVATE / 'web.log').open('a', encoding='utf-8') as log:
        child = subprocess.Popen([sys.executable, '-m', 'baoyan.web', 'serve', '--port', str(args.port)],
                    cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        try:
            with httpx.Client(trust_env=False, timeout=2) as client:
                for _ in range(100):
                    if child.poll() is not None:
                        raise RuntimeError('Pilot exited; inspect private web.log')
                    try:
                        if client.get(origin + '/login').status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(.2)
                else:
                    raise RuntimeError('Pilot startup timed out')
            print(origin + '/research/messages', flush=True)
            # Both schedules use the same isolated account/state paths as the web process.
            command = [sys.executable, str(Path(__file__).resolve()), '--tick']
            tick = None
            next_tick = time.monotonic()
            try:
                while child.poll() is None:
                    if time.monotonic() >= next_tick and (tick is None or tick.poll() is not None):
                        tick = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                        next_tick = time.monotonic() + 60
                    time.sleep(1)
            finally:
                if tick is not None and tick.poll() is None:
                    tick.terminate()
                    tick.wait(timeout=10)
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
