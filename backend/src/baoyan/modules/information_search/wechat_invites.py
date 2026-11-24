import hashlib

from fastapi import APIRouter, Depends, HTTPException
from baoyan.modules.message_sources.wechat_search import selected_ids, university_accounts
from baoyan.modules.official_notices import following
from baoyan.modules.official_notices.store import Conflict

CAMPUS_UNITS = {
    "tju_yz": ("天津大学", "研究生招生办公室"),
    "SJTUME-PG": ("上海交通大学", "机械与动力工程学院"),
    "shsmuyzb": ("上海交通大学", "医学院"),
}


def selected_publisher(publisher):
    return publisher in selected_ids() and publisher not in university_accounts()


class Invitations:
    def __init__(self, store, notices):
        self.notices = notices
        self.store = store

    def prepare(self, owner, sources):
        offers = [source.wechat_invitation for source in sources
                  if source.platform == 'wechat' and source.read_status == 'readable' and source.wechat_invitation]
        if not offers:
            return
        with self.store.database() as db:
            for offer in offers:
                if offer.account in CAMPUS_UNITS and self.notices is None:
                    continue
                offer.id = hashlib.sha256(offer.account.encode()).hexdigest()
                db.execute('INSERT OR REPLACE INTO wechat_invitations VALUES(?,?,?,?)',
                           (owner, offer.id, offer.account, offer.label))
                offer.subscribed = bool(db.execute(
                    "SELECT 1 FROM follows WHERE owner=? AND platform='wechat' AND target=?",
                    (owner, offer.account)).fetchone())
                if offer.account in CAMPUS_UNITS:
                    unit = CAMPUS_UNITS[offer.account]
                    offer.subscribed = any((t['school'], t['department']) == unit
                                           for t in following.read(self.notices, owner)['targets'])

    def router(self, owner_dependency):
        router = APIRouter()

        @router.post('/wechat-source-invitations/{identifier}/confirm', status_code=204)
        def confirm(identifier: str, owner: str = Depends(owner_dependency)):
            with self.store.database() as db:
                row = db.execute('SELECT account,label FROM wechat_invitations WHERE owner=? AND id=?',
                                 (owner, identifier)).fetchone()
            if not row:
                raise HTTPException(404, detail={'code': 'SOURCE_INVITATION_NOT_FOUND'})
            account, label = row
            if account in CAMPUS_UNITS and self.notices is not None:
                school, department = CAMPUS_UNITS[account]
                try:
                    following.add_verified(self.notices, owner, following.FollowTarget(school=school, department=department))
                except Conflict as exc:
                    raise HTTPException(409, detail={'code': str(exc)}) from None
                return
            publisher = account.removeprefix('biz:')
            if not account.startswith('biz:') or not selected_publisher(publisher):
                raise HTTPException(409, detail={'code': 'FOLLOW_TARGET_INVALID'})
            if not self.store.add(owner, 'wechat', account, label,
                                  {'publisher_id': publisher, 'name': label, 'selected_only': True}, enabled=True):
                raise HTTPException(409, detail={'code': 'FOLLOW_LIMIT_REACHED'})

        return router
