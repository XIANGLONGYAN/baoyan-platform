import asyncio
from uuid import uuid4
import pytest
from baoyan.modules.materials.claims import preference_conflicts
from baoyan.modules.materials.schemas import Evidence,Generated,GenerateWrite
from baoyan.modules.materials import service

PREF=Evidence(id='P1',source='研究方法意向',text='编程与算法',confirmed=True,role='preference',field_path='student_profile.methods.accepted_methods[0]')


def test_method_preference_does_not_support_capability_but_explicit_skill_does():
    assert preference_conflicts('我对编程与算法方法较为熟悉。',[PREF])
    assert preference_conflicts('I am familiar with programming and algorithms.',[PREF])
    assert not preference_conflicts('我愿意学习编程与算法。',[PREF])
    assert not preference_conflicts('我尚未掌握编程与算法。',[PREF])
    skill=Evidence(id='P2',source='本人技能',text='我熟悉编程与算法。',confirmed=True,role='self_report')
    assert not preference_conflicts('我对编程与算法方法较为熟悉。',[PREF,skill])


@pytest.mark.parametrize('repaired',[True,False])
def test_outreach_repairs_once_and_never_persists_repeated_capability_upgrade(monkeypatch,repaired):
    calls=[]
    async def model(*args,**kwargs):
        calls.append(1)
        body='我愿意进一步学习编程与算法。' if len(calls)==2 and repaired else '我对编程与算法方法较为熟悉。'
        return Generated(title='草稿',body=body,evidence_ids=['P1'],missing_information=[]),{'model_requests':1,'total_tokens':10},'synthetic-model'
    monkeypatch.setattr(service,'json_completion',model)
    payload=GenerateWrite(kind='outreach',profile_revision=1,request_id=uuid4())
    if repaired:
        result,usage,_=asyncio.run(service.call_model(None,payload,[PREF]));assert not preference_conflicts(result.body,[PREF]) and usage['model_requests']==2 and usage['total_tokens']==20
    else:
        with pytest.raises(service.MaterialError) as error:asyncio.run(service.call_model(None,payload,[PREF]))
        assert error.value.code=='MODEL_UNSUPPORTED_CAPABILITY'
    assert len(calls)==2
