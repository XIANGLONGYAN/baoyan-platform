"""Cookie-authenticated ownership gateway; Node run credentials never reach browsers."""
from collections.abc import Callable
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Literal
import urllib.error
import urllib.request
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from baoyan.modules.profile_intake.store import ProfileStore
from baoyan.modules.profile_intake.store import is_complete


class MentorStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile_revision: int = Field(ge=1, strict=True)


class MentorRunStart(BaseModel):
    id: UUID
    profile_revision: int
    duplicate: bool


class Gateway:
    def __init__(self, profiles: ProfileStore, secret: Callable[[], str]):
        self.profiles, self.secret = profiles, secret
        self.path = profiles.path.parent / "mentor-matching.sqlite3"

    def db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.path.is_symlink():
            raise ValueError("Invalid mentor database path.")
        fd=os.open(self.path,os.O_CREAT|os.O_WRONLY,0o600);os.close(fd)
        self.path.chmod(0o600)
        c=sqlite3.connect(self.path,timeout=15)
        c.row_factory=sqlite3.Row
        c.execute("CREATE TABLE IF NOT EXISTS runs(owner TEXT NOT NULL, id TEXT NOT NULL, node_id TEXT NOT NULL, token TEXT NOT NULL, revision INTEGER NOT NULL, PRIMARY KEY(owner,id), UNIQUE(owner,revision))")
        return c

    def call(self, action: str, body: dict):
        secret=self.secret()
        if not secret:
            raise HTTPException(503,detail={"code":"MENTOR_NOT_CONFIGURED","message":"导师服务尚未配置。"})
        token=hashlib.sha256((secret+":mentor").encode()).hexdigest()
        request=urllib.request.Request("http://127.0.0.1:18787/"+action,data=json.dumps(body,ensure_ascii=False).encode(),method="POST",headers={"Content-Type":"application/json","X-Mentor-Internal":token})
        try:
            with urllib.request.urlopen(request,timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            try: message=json.loads(error.read()).get("error", "导师服务暂不可用。")
            except (ValueError,TypeError): message="导师服务暂不可用。"
            raise HTTPException(error.code if error.code in {400,404,409,413,422,429} else 503,detail={"code":"MENTOR_REQUEST_FAILED","message":message}) from None
        except (OSError,ValueError,TimeoutError):
            raise HTTPException(503,detail={"code":"MENTOR_UNAVAILABLE","message":"导师后端暂不可用，请稍后重试。"}) from None

    def profile(self, owner: str, revision: int):
        record=self.profiles.read(owner,revision)
        if record is None:
            raise HTTPException(404,detail={"code":"PROFILE_NOT_FOUND","message":"请先保存并确认研究画像。"})
        profile=deepcopy(record.original_profile) if record.original_profile else {}
        # The stored questionnaire output can be older than the confirmed profile, and its contact box (phone, email)
        # is not the mentor program's business: send the confirmed profile and the other questionnaire keys only.
        profile.pop("contact",None); profile.pop("questionnaire_contact",None)
        profile["student_profile"]=record.student_profile.model_dump(mode="json")
        # A profile saved section by section may still miss whole sections; the mentor flow then asks for them.
        profile["completion"]={"is_complete":is_complete(record),"portrait_confirmed":True}
        profile["schema_version"]="baoyan_student_profile.v1.0"
        from ..profile_intake.privacy import sanitize, private_values
        profile = sanitize(profile, private_values(record))
        return {"profile":profile,"submission_id":str(record.submission_id),"profile_revision":record.profile_revision,"profile_created_at":record.created_at}

    def authorize(self, owner: str, run_id: str):
        try: UUID(run_id)
        except ValueError: raise HTTPException(404,detail={"code":"MENTOR_NOT_FOUND"}) from None
        c=self.db()
        try: row=c.execute("SELECT * FROM runs WHERE owner=? AND id=?",(owner,run_id)).fetchone()
        finally: c.close()
        if row is None: raise HTTPException(404,detail={"code":"MENTOR_NOT_FOUND","message":"没有找到本账号的推荐记录。"})
        return {"id":row["node_id"],"token":row["token"]}


def create_router(profiles: ProfileStore, owner_dependency: Callable, internal_secret: Callable[[], str] | None = None):
    router=APIRouter(prefix="/web-api/mentor-matching",tags=["mentor-matching"])
    gateway=Gateway(profiles,internal_secret or (lambda:os.environ.get("ACCOUNT_SECRET", "")))

    @router.get("/config",response_model=dict)
    def config(owner: str=Depends(owner_dependency)):
        return gateway.call("config",{})

    @router.get("/profile/{revision}",response_model=dict)
    def preview(revision: int, owner: str=Depends(owner_dependency)):
        return gateway.call("profile",gateway.profile(owner,revision))

    @router.post("/start",response_model=MentorRunStart)
    def start(payload:MentorStart,owner: str=Depends(owner_dependency)):
        profile=gateway.profile(owner,payload.profile_revision)
        c=gateway.db()
        try: existing=c.execute("SELECT id FROM runs WHERE owner=? AND revision=?",(owner,payload.profile_revision)).fetchone()
        finally: c.close()
        if existing:
            return MentorRunStart(id=existing["id"],profile_revision=payload.profile_revision,duplicate=True)
        request_id=str(uuid5(NAMESPACE_URL,owner+":mentor:"+str(payload.profile_revision)))
        owner_token=hashlib.sha256((gateway.secret()+owner+":mentor-owner").encode()).hexdigest()
        result=gateway.call("start",{**profile,"request_id":request_id,"owner_token":owner_token,"mode":"live","refresh":True})
        c=gateway.db()
        try:
            existing=c.execute("SELECT id FROM runs WHERE owner=? AND revision=?",(owner,payload.profile_revision)).fetchone()
            public_id=existing["id"] if existing else str(uuid4())
            c.execute("INSERT OR IGNORE INTO runs VALUES(?,?,?,?,?)",(owner,public_id,result["id"],result["token"],payload.profile_revision));c.commit()
            row=c.execute("SELECT id FROM runs WHERE owner=? AND revision=?",(owner,payload.profile_revision)).fetchone()
        finally:c.close()
        return MentorRunStart(id=row["id"],profile_revision=payload.profile_revision,duplicate=result.get("duplicate",False))

    @router.get("/runs/{run_id}",response_model=dict)
    def run(run_id:str,owner: str=Depends(owner_dependency)):
        result=gateway.call("run",gateway.authorize(owner,run_id));result["id"]=run_id
        result.pop("token",None)
        return result

    @router.get("/runs/{run_id}/chat",response_model=dict)
    def chat_history(run_id:str,owner: str=Depends(owner_dependency)):
        return gateway.call("chat-history",gateway.authorize(owner,run_id))

    @router.get("/runs/{run_id}/careers/{candidate_id}/{direction_id}",response_model=dict)
    def careers(run_id:str,candidate_id:str,direction_id:str,owner: str=Depends(owner_dependency)):
        return gateway.call("careers",{**gateway.authorize(owner,run_id),"candidate_id":candidate_id,"direction_id":direction_id})

    @router.post("/runs/{run_id}/{action}",response_model=dict)
    def action(run_id:str,action:Literal["chat","retry","resume","feedback","candidate-feedback"],payload:dict=Body(default_factory=dict),owner: str=Depends(owner_dependency)):
        identity=gateway.authorize(owner,run_id)
        result=gateway.call(action,{**identity,"payload":{**payload,"id":identity["id"]}})
        result.pop("token",None)
        if result.get("id")==identity["id"]: result["id"]=run_id
        return result

    return router
