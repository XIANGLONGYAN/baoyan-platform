"""Run a loopback-only video interview with a temporary account and database."""
import argparse
from email import policy
from email.parser import BytesParser
from getpass import getpass
import os
from pathlib import Path
import re
import secrets
import shutil
from multiprocessing import get_context
from baoyan.jobs import build_queue
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from fastapi.testclient import TestClient
import uvicorn

from baoyan.accounts import AccountSettings
from baoyan.model_api import ModelConfig
from baoyan.modules.interview import video
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app


async def sample_followup(config, instructions, payload, schema, **kwargs):
    previous = payload['turns'][-1]['answer'].strip()[:45]
    if payload['track'] == 'english':
        question = f'You mentioned “{previous}”. How did you test that approach?'
    elif len(payload['turns']) == 1:
        question = f'你刚才说“{previous}”。请挑一个具体步骤，说说你为什么这样做？'
    else:
        question = f'关于“{previous}”，你会用什么证据检验这个判断？'
    return schema(question=question), {}, 'local-scripted-demo'


def consume_preview(state, demo, control, stopped):
    """Run the same serialized Huey command in a separate preview worker process."""
    queue, _ = build_queue(Settings(state, 'local-preview-interview-queue', collection_enabled=False))
    if demo:
        video.json_completion = sample_followup
    try:
        while not stopped.is_set():
            while control.poll():
                os.environ.update(control.recv())
            task = queue.dequeue()
            if task is None:
                stopped.wait(.1)
            else:
                queue.execute(task)
    finally:
        control.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--demo', action='store_true', help='use a clearly labelled scripted adapter')
    mode.add_argument('--prompt-key', action='store_true', help='read a DeepSeek key privately in this terminal')
    mode.add_argument('--local-setup', action='store_true', help='connect an official DeepSeek key from an authenticated localhost page')
    parser.add_argument('--port', type=int, default=18085)
    args = parser.parse_args()
    if args.demo:
        os.environ['MODEL_API_KEY'] = 'offline-demo'
    elif args.prompt_key:
        os.environ['MODEL_API_KEY'] = getpass('DeepSeek API Key（仅当前进程）：').strip()
    if not args.local_setup:
        ModelConfig.from_env()
    origin = f'http://127.0.0.1:{args.port}'
    with TemporaryDirectory(prefix='yanlu-video-') as folder:
        root = Path(folder)
        dist = root/'frontend'
        shutil.copytree(Path(__file__).resolve().parents[1]/'frontend/dist', dist)
        if args.demo:
            index = dist/'index.html'
            index.write_text(index.read_text().replace('<body>', '<body><div role="note" style="background:#f4e6c9;padding:7px;text-align:center;color:#503d1a">本地演练 · 追问使用示例规则，未调用 DeepSeek</div>'))
        app = create_web_app(Settings(root/'state', secrets.token_urlsafe(32), collection_enabled=False),
                             account_settings=AccountSettings(root/'accounts',public_origin=origin),
                             enqueue=lambda _:None,frontend_dir=dist)
        email = 'video-preview@example.com'
        password = 'video-interview-demo' if args.demo else (os.environ.pop('YANLU_LOCAL_PREVIEW_PASSWORD', '') or secrets.token_urlsafe(16))
        headers = {'X-Workspace-Client':'web','Origin':origin}
        with TestClient(app,base_url=origin,client=('127.0.0.1',12345)) as client:
            client.post('/web-api/auth/register', headers=headers, json={'email':email,'password':password,'display_name':'本地面试体验'}).raise_for_status()
            mail = next((root/'accounts/outbox').glob('*.eml'))
            body = BytesParser(policy=policy.default).parsebytes(mail.read_bytes()).get_body(preferencelist=('plain',)).get_content()
            token = unquote(re.search(r'#token=([^\s<>]+)',body).group(1))
            client.post('/web-api/auth/verify',headers=headers,json={'token':token}).raise_for_status()
        processes = get_context('spawn')
        reader, sender = processes.Pipe(duplex=False)
        if args.local_setup:
            # Only the seeded preview account can use this billable process.
            from dataclasses import replace
            from video_preview_key import install
            app = create_web_app(Settings(root/'state', secrets.token_urlsafe(32), collection_enabled=False),
                account_settings=replace(app.state.accounts.settings,registration_mode='closed'),
                enqueue=lambda _:None,frontend_dir=dist)
            install(app,email, on_connected=sender.send)
            index=dist/'index.html'
            index.write_text(index.read_text().replace('<body>', '<body><aside style="background:#edf3e8;padding:.45rem;text-align:center"><a href="/preview/deepseek" target="_blank" rel="noreferrer">连接本机 DeepSeek</a> · 配置后可提交回答进行真实追问</aside>'))
        print(f'{origin}/interview/video\n本次预览账号 {email}\n密码 {password}', flush=True)
        stop = processes.Event()
        worker = processes.Process(target=consume_preview,args=(root/'state',args.demo,reader,stop))
        worker.start()
        reader.close()
        try:
            uvicorn.run(app,host='127.0.0.1',port=args.port,access_log=False)
        finally:
            stop.set()
            worker.join()
            sender.close()


if __name__ == '__main__':
    main()
