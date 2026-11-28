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
 async def read(*args):return {'url':url,'title':'中国科学技术大学 化学与材料科学学院','text':'中国科学技术大学 化学与材料科学学院','site_name':'中国科学技术大学化学与材料科学学院'},'browser'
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

def test_institution_does_not_mix_school_with_another_schools_department():
    page = {
        'url': 'https://yzb.tju.edu.cn/notice/123',
        'title': '天津大学研招办转发通知',
        'text': '天津大学研招办转发：清华大学 计算机科学与技术系开展招生宣讲。',
        'publisher_text': '天津大学 研究生招生办公室',
    }
    assert not institution_check.institution_evidence(page, '天津大学', '计算机科学与技术系')
    assert not institution_check.institution_evidence(page, '清华大学', '计算机科学与技术系')
    own = {
        **page, 'title': '天津大学 智能与计算学部',
        'text': '天津大学智能与计算学部开展招生宣讲。'
    }
    assert institution_check.institution_evidence(own, '天津大学', '智能与计算学部') == '天津大学 智能与计算学部'
    assert not institution_check.institution_evidence({**page, 'title': '招生信息动态',
        'text': '天津大学举办宣讲。清华大学 计算机科学与技术系发布通知。'
    }, '天津大学', '计算机科学与技术系')
