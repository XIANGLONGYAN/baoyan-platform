"""Start an isolated, persistent local acceptance workspace (no production data).

Run with backend/.venv/Scripts/python.exe. Optional --with-werss starts the
separately installed upstream clone under var/vendor/we-mp-rss on loopback.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
from uuid import uuid4

import httpx
from fastapi_users.password import PasswordHelper
from baoyan.accounts import Accounts, AccountSettings, User, UserDatabase

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'var/message-digest-local'


def credentials(path, defaults):
    if not path.exists():
        path.write_text(json.dumps(defaults, ensure_ascii=False, indent=2), encoding='utf-8')
    return json.loads(path.read_text(encoding='utf-8'))


async def provision(origin, account):
    accounts = Accounts(AccountSettings(PRIVATE / 'accounts', public_origin=origin,
                                       registration_mode='closed', mail_backend='disabled'))
    await accounts.init()
    try:
        async with accounts.sessions() as session:
            database = UserDatabase(session, User)
            if await database.get_by_email(account['email']) is None:
                session.add(User(id=uuid4(), email=account['email'], display_name='消息速递本地验收',
                                 hashed_password=PasswordHelper().hash(account['password']),
                                 is_verified=True, is_active=True))
                await session.commit()
    finally:
        await accounts.close()


def wait_http(url, process, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError('服务启动失败，请检查 var/message-digest-local 内日志。')
        try:
            with httpx.Client(trust_env=False, timeout=2) as client:
                if client.get(url).status_code < 500:
                    return
        except httpx.HTTPError:
            pass
        time.sleep(.3)
    raise RuntimeError('服务启动超时，请检查本地日志。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18180)
    parser.add_argument('--with-werss', action='store_true')
    parser.add_argument('--werss-port', type=int, default=18081)
    args = parser.parse_args()
    if os.name != 'nt':
        os.umask(0o077)
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != 'nt':
        PRIVATE.chmod(0o700)
        for name in ('login.json', 'werss-operator.json', 'werss-access.json', 'werss.env'):
            secret_file = PRIVATE / name
            if secret_file.exists():
                secret_file.chmod(0o600)
    origin = f'http://127.0.0.1:{args.port}'
    env = os.environ.copy()
    env.update(ACCOUNT_DATA_DIR=str(PRIVATE / 'accounts'), ACCOUNT_PUBLIC_ORIGIN=origin,
               ACCOUNT_REGISTRATION_MODE='closed', ACCOUNT_MAIL_BACKEND='disabled',
               XHS_APP_DATA_DIR=str(PRIVATE / 'state'), XHS_COLLECTION_ENABLED='0',
               PYTHONIOENCODING='utf-8')
    children, logs = [], []

    def launch(command, directory, child_env, log_name):
        log = (PRIVATE / log_name).open('a', encoding='utf-8')
        logs.append(log)
        process = subprocess.Popen(command, cwd=directory, env=child_env, stdout=log,
                                   stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        children.append(process)
        return process

    try:
        if args.with_werss:
            source = ROOT / 'var/vendor/we-mp-rss'
            python = source / ('.venv/Scripts/python.exe' if os.name == 'nt' else '.venv/bin/python')
            if not python.exists():
                raise RuntimeError('请先按 docs/message-digest-local.md 安装 WeRSS。')
            from apply_werss_rate_limit_patch import apply
            apply(source)
            config = source / 'config.yaml'
            if not config.exists():
                shutil.copyfile(source / 'config.example.yaml', config)
            operator = credentials(PRIVATE / 'werss-operator.json', {
                'username': 'local-digest', 'password': secrets.token_urlsafe(32),
                'secret': secrets.token_urlsafe(48)})
            upstream_env = env.copy()
            upstream_env.update(USERNAME=operator['username'], PASSWORD=operator['password'],
                                SECRET_KEY=operator['secret'], REDIS_SERVER_ENABLED='False',
                                REDIS_URL='', ENABLE_JOB='False', MAX_PAGE='0')
            # Registering a source must not launch the upstream's default five-page
            # history crawl (and its queue retries) outside the daily worker batch.
            # Explicit /mps/update still passes end_page=1 for incremental scans.
            upstream_env.update({'GATHER.MODEL': 'web', 'GATHER.CONTENT': 'False',
                                 'GATHER.CONTENT_AUTO_CHECK': 'False'})
            # Workbench Huey owns update requests; the upstream's extra jobs are disabled.
            code = ('import init_sys; init_sys.init(); '
                    'import driver.wx; from functools import partial; '
                    'driver.wx.PlaywrightController=partial(driver.wx.PlaywrightController,apply_anti_crawler=False); '
                    'import uvicorn; '
                    f"uvicorn.run('web:app',host='127.0.0.1',port={args.werss_port},access_log=False)")
            upstream = launch([str(python), '-c', code], source, upstream_env, 'werss.log')
            base = f'http://127.0.0.1:{args.werss_port}/api/v1/wx'
            wait_http(base + '/articles', upstream)
            with httpx.Client(timeout=20, trust_env=False) as client:
                response = client.post(base + '/auth/login', data={
                    'username': operator['username'], 'password': operator['password']})
                response.raise_for_status()
                token = response.json()['data']['access_token']
                key_file = PRIVATE / 'werss-access.json'
                if not key_file.exists():
                    key_response = client.post(base + '/auth/ak/create',
                        headers={'Authorization': 'Bearer ' + token},
                        json={'name': 'message-digest-local', 'description': 'Local workbench source sync'})
                    key_response.raise_for_status()
                    key_file.write_text(json.dumps(key_response.json()['data']), encoding='utf-8')
                access = json.loads(key_file.read_text(encoding='utf-8'))
                env['BAOYAN_WERSS_ACCESS_KEY'] = access['key']
                env['BAOYAN_WERSS_SECRET_KEY'] = access['secret']
                env['BAOYAN_WERSS_URL'] = base
                (PRIVATE / 'werss.env').write_text(''.join(
                    name + '=' + env[name] + '\n' for name in
                    ('BAOYAN_WERSS_URL', 'BAOYAN_WERSS_ACCESS_KEY', 'BAOYAN_WERSS_SECRET_KEY')),
                    encoding='utf-8')
        else:
            private_env = PRIVATE / 'werss.env'
            if private_env.exists():
                for line in private_env.read_text(encoding='utf-8').splitlines():
                    name, sep, value = line.partition('=')
                    if sep and name in {'BAOYAN_WERSS_URL', 'BAOYAN_WERSS_TOKEN',
                                        'BAOYAN_WERSS_ACCESS_KEY', 'BAOYAN_WERSS_SECRET_KEY'}:
                        env[name] = value

        account = credentials(PRIVATE / 'login.json', {
            'email': 'message-digest@example.com', 'password': secrets.token_urlsafe(24)})
        asyncio.run(provision(origin, account))
        web = launch([sys.executable, '-m', 'baoyan.web', 'serve', '--port', str(args.port)],
                     ROOT, env, 'web.log')
        wait_http(origin + '/login', web)
        worker = launch([sys.executable, '-m', 'baoyan.modules.xiaohongshu.worker'],
                        ROOT, env, 'worker.log')
        print(f'本地验收地址：{origin}/research/messages', flush=True)
        print(f'本地账号文件：{PRIVATE / "login.json"}', flush=True)
        print('网页和后台 worker 已启动。Ctrl+C 停止；重新启动保留关注与消息。', flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(1)
        raise RuntimeError('一个服务已退出，请检查本地日志。')
    finally:
        for child in reversed(children):
            child.terminate()
        for child in reversed(children):
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        for log in logs:
            log.close()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
