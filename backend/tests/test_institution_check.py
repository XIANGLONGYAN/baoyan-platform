import json
from types import SimpleNamespace
from contextlib import asynccontextmanager
import pytest
from baoyan.modules.information_search import institution_check, official
from baoyan.modules.xiaohongshu.connector import model

@pytest.mark.asyncio
@pytest.mark.parametrize('url,school,department,expected',[
 ('https://fake.example/','中国科学技术大学','化学与材料科学学院',False),
 ('https://scms.ustc.edu.cn/','天津大学','化学与材料科学学院',False),
 ('https://scms.ustc.edu.cn/','中国科学技术大学','化学学院',False),
 ('https://scms.ustc.edu.cn/','中国科学技术大学','化学与材料科学学院',True),
])
async def test_candidate_requires_read_official_verbatim_evidence(monkeypatch,url,school,department,expected):
 class Web:
  def __init__(self,*args):pass
  async def search(self,*args):return [{'url':'https://scms.ustc.edu.cn/'}]
 async def read(*args):return {'url':url,'title':'中国科学技术大学 化学与材料科学学院','text':'中国科学技术大学 化学与材料科学学院'},'browser'
 @asynccontextmanager
 async def client(*args,**kwargs):yield object()
 async def run(*args,**kwargs):return SimpleNamespace(answer=json.dumps(dict(school=school,department=department,source_index=0)))
 monkeypatch.setattr(institution_check,'NativeWeb',Web)
 monkeypatch.setattr(institution_check.NativeSettings,'from_env',lambda:None)
 monkeypatch.setattr(official,'read_candidate',read)
 monkeypatch.setattr(model.ModelSettings,'for_choice',lambda _:SimpleNamespace(model='test',thinking_mode=None,uses_responses=False))
 monkeypatch.setattr(model,'create_model_client',client)
 monkeypatch.setattr(model,'run_model',run)
 assert bool(await institution_check.resolve_institution('中科大的化学学院夏令营bg','configured')) is expected
