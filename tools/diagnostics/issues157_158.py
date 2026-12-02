"""Fixed administrator actions for #157/#158; never export credentials or QR data."""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import subprocess
import sys

CURRENT = Path('/srv/yanluai/current')
CONFIG = Path('/etc/yanluai/workbench.env')
INPUT = Path('/etc/yanluai/zhihu-search.json')
KEY = 'ZHIHU_ACCESS_SECRET'
FIELDS = {'event', 'request_id', 'phase', 'outcome', 'elapsed_ms', 'error_type'}
PHASES = {'request','acquire','collector_ready','qr_lock','qr_cache','mcp_connect','qr_fetch','qr_encode','lease_binding','response','lease_release'}


def emit(**values):
    print(json.dumps(values, sort_keys=True), flush=True)


def run(args, **kwargs):
    return subprocess.run([str(x) for x in args], capture_output=True, text=True, timeout=kwargs.pop('timeout', 30), **kwargs)


def env_values():
    return dict(line.split('=', 1) for line in CONFIG.read_text().splitlines()
                if '=' in line and not line.lstrip().startswith('#'))


def process_metadata(unit):
    output = run(['systemctl','show',unit,'--property=MainPID,ActiveState,ActiveEnterTimestamp'])
    props = dict(line.split('=',1) for line in output.stdout.splitlines() if '=' in line)
    pid = int(props.get('MainPID') or 0)
    values = {}
    inspected = False
    if pid:
        try:
            values = dict(v.split(b'=',1) for v in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in v)
            inspected = True
        except OSError:
            pass
    return {'running':props.get('ActiveState')=='active','pid':pid,'environment_inspected':inspected,
            'zhihu_secret_loaded':bool(values.get(KEY.encode(),b'').strip()),
            'active_since':props.get('ActiveEnterTimestamp','')}


def safe_event(line):
    try:
        value = json.loads(line)
    except ValueError:
        return None
    if not isinstance(value,dict) or value.get('event')!='xhs_session':return None
    if not re.fullmatch('[a-f0-9]{16}',str(value.get('request_id',''))):return None
    if value.get('phase') not in PHASES or value.get('outcome') not in {'started','succeeded','failed','busy','collector_exited'}:return None
    if type(value.get('elapsed_ms')) is not int or not 0<=value['elapsed_ms']<=86400000:return None
    result = {key:value[key] for key in FIELDS-{'error_type'} if key in value}
    if value.get('error_type') in {'ConnectorError','TimeoutError','OSError','KeyError','ValueError','TypeError','OtherError'}:
        result['error_type']=value['error_type']
    return result


def inspect():
    values = env_values()
    supplied = False
    if INPUT.is_file() and not INPUT.is_symlink():
        try:
            data=json.loads(INPUT.read_text())
            supplied=isinstance(data,dict) and isinstance(data.get(KEY),str) and bool(data[KEY].strip())
        except (OSError, ValueError):pass
    output=run(['journalctl','-u','yanluai-xhs-sessions','--since','30 minutes ago','--no-pager','-o','cat','-n','2000'])
    events=[v for line in output.stdout.splitlines() if (v:=safe_event(line))]
    emit(at=datetime.now(timezone.utc).isoformat(),revision=CURRENT.resolve().name,
         zhihu_config_present=bool(values.get(KEY,'').strip()),known_private_install_file_present=INPUT.is_file(),
         known_private_install_file_valid=supplied,
         web=process_metadata('yanluai-web'),worker=process_metadata('yanluai-worker'),
         personal=process_metadata('yanluai-xhs-sessions'),events_last_30_minutes=events[-200:],
         inspected_journal=output.returncode==0,raw_logs_exported=False,
         credential_scope='workbench.env, fixed zhihu-search.json and selected process field only')


@contextmanager
def deployment_lock():
    # Same file as scripts/deploy.py, prevent concurrent service changes.
    with open('/run/lock/yanluai-deploy.lock','a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX)
        yield


def restart_xhs():
    with deployment_lock():
        spec=importlib.util.spec_from_file_location('deployed_session',CURRENT/'backend/src/baoyan/modules/xiaohongshu/session_service.py')
        if 'class SessionDiagnostics' not in Path(spec.origin).read_text():
            raise RuntimeError('Deployed release does not contain PR161 diagnostics')
        values=env_values();root=Path(values.get('XHS_APP_DATA_DIR','/var/lib/yanluai/xhs-app'))
        databases=[root/'tasks.sqlite3']
        active=0
        for path in set(databases):
            if not path.is_file():continue
            with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='research_tasks'").fetchone():
                    active+=db.execute("SELECT count(*) FROM research_tasks WHERE status IN ('queued','running')").fetchone()[0]
        if active:raise RuntimeError('Active collector tasks exist; defer personal service restart')
        result=run(['systemctl','restart','yanluai-xhs-sessions'],timeout=60)
        if result.returncode:raise RuntimeError('Personal service restart failed')
        emit(restarted=True,active_tasks=active,diagnostic_code_present=True,personal=process_metadata('yanluai-xhs-sessions'))


def install_zhihu():
    if not INPUT.is_file() or INPUT.is_symlink():
        emit(installed=False,reason='missing_existing_credential');return
    try:data=json.loads(INPUT.read_text())
    except ValueError:raise RuntimeError('Private installation JSON is invalid') from None
    if not isinstance(data,dict) or not isinstance(data.get(KEY),str) or not data[KEY].strip():
        emit(installed=False,reason='missing_existing_credential');return
    result=run([sys.executable,CURRENT/'scripts/deploy.py','configure-zhihu-search','--file',INPUT])
    if result.returncode:raise RuntimeError('Private configuration command failed; details withheld')
    with deployment_lock():
        result=run(['systemctl','restart','yanluai-web','yanluai-worker'],timeout=60)
        if result.returncode:raise RuntimeError('Web/worker restart failed')
    inspect()


OFFICE = r'''
import json,os,subprocess,tempfile
from pathlib import Path
from docx import Document
from pptx import Presentation
with tempfile.TemporaryDirectory() as folder:
 p=Path(folder);d=Document();d.add_paragraph('合成自检');d.save(p/'writer.docx')
 deck=Presentation();deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text='合成自检';deck.save(p/'impress.pptx')
 for name,extra in [('default',{}),('gen',{'SAL_USE_VCLPLUGIN':'gen'}),('svp',{'SAL_USE_VCLPLUGIN':'svp'})]:
  out=p/name;out.mkdir()
  r=subprocess.run(['soffice','--headless','--norestore','--nolockcheck','-env:UserInstallation='+(out/'profile').as_uri(),'--convert-to','pdf','--outdir',str(out),str(p/'writer.docx'),str(p/'impress.pptx')],env={**os.environ,**extra},cwd=p,capture_output=True,text=True,timeout=60)
  # Only this synthetic command's bounded stderr; minimal environment contains no secrets.
  print(json.dumps({'mode':name,'returncode':r.returncode,'pdfs':sum(x.is_file() for x in [out/'writer.pdf',out/'impress.pdf']),'stderr':r.stderr[-1500:],'stdout':r.stdout[-800:]}),flush=True)
'''


def office():
    import tempfile, shutil
    user=pwd.getpwnam('yanluai');base=Path('/var/lib/yanluai/ops-office-diagnosis')
    base.mkdir(mode=0o700,exist_ok=True);os.chown(base,user.pw_uid,user.pw_gid)
    for path in ('/var/lib/yanluai','/srv/yanluai'):
        output=run(['findmnt','-T',path,'--noheadings','-o','TARGET,FSTYPE']);emit(storage=path,mount=output.stdout.strip())
    env={'PATH':'/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin','TMPDIR':str(base),'TMP':str(base),'TEMP':str(base),
         'XDG_CACHE_HOME':str(base/'cache'),'XDG_CONFIG_HOME':str(base/'config'),'XDG_DATA_HOME':str(base/'data'),'PYTHONDONTWRITEBYTECODE':'1'}
    result=run(['runuser','-u','yanluai','--',CURRENT/'backend/.venv/bin/python','-B','-c',OFFICE],env=env,timeout=210)
    for line in result.stdout.splitlines():
        try:emit(office=json.loads(line))
        except ValueError:pass
    emit(probe_returncode=result.returncode)
    shutil.rmtree(base)



def probe_qr(extended=False):
    # No production account is involved. The service has explicit cleanup for
    # this reserved deployment-only owner when the short lease closes.
    user=pwd.getpwnam('yanluai')
    os.environ['XHS_SESSION_SOCKET']='/run/yanluai-xhs-sessions/service.sock'
    os.initgroups(user.pw_name,user.pw_gid);os.setgid(user.pw_gid);os.setuid(user.pw_uid)
    import asyncio,time
    from baoyan.modules.xiaohongshu.sessions import session_request, owner_client
    async def probe():
        started=time.monotonic()
        try:
            if extended:
                async with asyncio.timeout(60):
                    async with owner_client('deployment-health-check') as client:
                        image=await client.login_qr_image()
                        emit(synthetic_owner=True,qr_available=bool(image),qr_payload_exported=False,
                             direct_mcp_control=True,elapsed_ms=int((time.monotonic()-started)*1000))
                return
            async with session_request('deployment-health-check','qr') as value:
                emit(synthetic_owner=True,qr_available=bool(value.get('image')),qr_payload_exported=False,
                     elapsed_ms=int((time.monotonic()-started)*1000))
        except Exception as error:
            emit(synthetic_owner=True,qr_available=False,qr_payload_exported=False,
                 error_type=type(error).__name__,elapsed_ms=int((time.monotonic()-started)*1000))
    asyncio.run(probe())


def main():
    if os.geteuid()!=0:raise RuntimeError('Operator required')
    parser=argparse.ArgumentParser();parser.add_argument('operation',choices=['inspect','restart-xhs','install-zhihu','office','probe-qr','probe-qr-extended'])
    operation=parser.parse_args().operation
    {'inspect':inspect,'restart-xhs':restart_xhs,'install-zhihu':install_zhihu,'office':office,'probe-qr':probe_qr,'probe-qr-extended':lambda:probe_qr(True)}[operation]()


if __name__=='__main__':main()
