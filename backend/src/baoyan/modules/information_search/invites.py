"""Bind a result invitation to verified server evidence and its viewer."""
import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException
from baoyan.modules.official_notices import following
from baoyan.modules.official_notices.store import Conflict
from baoyan.modules.message_sources.wechat_search import selected_ids


CAMPUS_UNITS = {
    'tju_yz': ('天津大学', '研究生招生办公室'),
    'SJTUME-PG': ('上海交通大学', '机械与动力工程学院'),
    'shsmuyzb': ('上海交通大学', '医学院'),
}


class Invitations:
    def __init__(self, follows, notices):
        self.follows = follows
        self.notices = notices

    def prepare(self, owner, sources):
        actionable = [s for s in sources if s.invitation and s.read_status == 'readable']
        if not actionable:
            return
        state = following.read(self.notices, owner) if self.notices else {'targets': []}
        with self.follows.database() as db:
            for source in actionable:
                invite = source.invitation
                if invite.kind == 'notice' and self.notices is None:
                    source.invitation = None
                    continue
                body = invite.model_dump(exclude={'id','subscribed'})
                data = json.dumps(body, ensure_ascii=False, sort_keys=True)
                key = hashlib.sha256(data.encode()).hexdigest()
                db.execute('INSERT OR IGNORE INTO source_invitations VALUES(?,?,?)', (owner,key,data))
                invite.id = key
                if invite.kind == 'notice':
                    invite.subscribed = any(t['school']==invite.school and t['department']==invite.department
                                            for t in state['targets'])
                else:
                    invite.subscribed = bool(db.execute(
                        "SELECT 1 FROM follows WHERE owner=? AND platform='wechat' AND target=?",
                        (owner, 'biz:'+invite.account)).fetchone())

    def router(self, owner_dependency):
        router = APIRouter()

        @router.post('/source-invitations/{identifier}/confirm',status_code=204)
        def confirm(identifier: str, owner: str = Depends(owner_dependency)):
            with self.follows.database() as db:
                row = db.execute('SELECT body FROM source_invitations WHERE owner=? AND id=?',
                                 (owner,identifier)).fetchone()
            if not row:
                raise HTTPException(404,detail={'code':'SOURCE_INVITATION_NOT_FOUND'})
            item = json.loads(row[0])
            if item['kind']=='notice' and self.notices:
                try:
                    following.add_verified(self.notices,owner,following.FollowTarget(
                        school=item['school'],department=item['department'],source_url=item['source_url']))
                except Conflict as error:
                    raise HTTPException(409,detail={'code':str(error)}) from None
            elif item['kind']=='wechat' and item['account'] in selected_ids():
                identifier = self.follows.add(owner,'wechat','biz:'+item['account'],item['label'],
                    {'publisher_id':item['account'],'name':item['label']}, enabled=True)
                if not identifier:
                    raise HTTPException(409,detail={'code':'FOLLOW_LIMIT_REACHED'})
            else:
                raise HTTPException(409,detail={'code':'FOLLOW_TARGET_INVALID'})
        return router
