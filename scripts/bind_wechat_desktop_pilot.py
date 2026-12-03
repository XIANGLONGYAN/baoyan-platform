"""Bind the loopback desktop companion to a follow belonging to the pilot's web login."""
import argparse
import json
import os
from pathlib import Path
import sqlite3

import httpx
from wechat_desktop_companion import Workbench, save_ledger, validate_config

PRIVATE = Path(__file__).resolve().parents[1] / 'var/wechat-desktop-pilot'


def bind(port, follow_id=None, account="web"):
    origin = f'http://localhost:{port}'
    filename = {'web':'login.json','companion':'companion-login.json'}[account]
    login = json.loads((PRIVATE/filename).read_text(encoding='utf-8'))
    headers = {'Origin':origin, 'X-Workspace-Client':'web'}
    with httpx.Client(base_url=origin, headers=headers, trust_env=False, timeout=15) as api:
        api.post('/web-api/auth/login',data={'username':login['email'],'password':login['password']}).raise_for_status()
        me = api.get('/web-api/auth/me')
        me.raise_for_status()
        owner = me.json()['id']
        state = api.get('/web-api/information-search/follows')
        state.raise_for_status()
        allowed = {f['id'] for f in state.json()['follows']
                   if f['platform']=='wechat' and f['enabled'] and f['recurring_enabled']}
        cookie = '; '.join(c.name+'='+c.value for c in api.cookies.jar)
    path = (PRIVATE/'state/information-follows.sqlite3').resolve()
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        candidates = [(fid,label,json.loads(criteria)) for fid,label,criteria in db.execute(
            "SELECT id,label,criteria FROM follows WHERE owner=? AND json_extract(criteria,'$.collector')='desktop'",(owner,))
            if fid in allowed and (follow_id is None or fid==follow_id)]
    if len(candidates)!=1 or not cookie:
        raise ValueError('请选择当前账号已开启更新的一个桌面来源。')
    identifier,label,criteria = candidates[0]
    directory = PRIVATE/'bound-companions'/owner/identifier
    directory.mkdir(parents=True,mode=0o700,exist_ok=True)
    auth = directory/'auth.json'
    config = validate_config(dict(workbench_origin=origin,owner_id=owner,account_name=label,
                                  boundfollow_id=identifier,expected_biz=criteria['werss_biz'],
                                  profile_username=criteria['desktop_profile_id'],login_file=str(auth)))
    save_ledger(auth,dict(owner_id=owner,cookie=cookie))
    if os.name!='nt':
        auth.chmod(0o600)
    Workbench(config).verify_owner()
    save_ledger(directory/'config.json',config)
    print('已核验网页当前账号、关注权限与桌面绑定，配置保存在本地 pilot 的 bound-companions 目录。')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=18441)
    parser.add_argument('--account',choices=['web','companion'],default='web',
                        help='Use the selected pilot account’s own workbench login.')
    parser.add_argument('--follow-id')
    args=parser.parse_args()
    bind(args.port,args.follow_id,args.account)
