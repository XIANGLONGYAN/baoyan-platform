"""Exercise the real prompt assembly and output validation without network calls."""
import asyncio
from uuid import uuid4

import pytest

from baoyan.modules.materials import service
from baoyan.modules.materials.schemas import GenerateWrite, Generated, Evidence
from baoyan.modules.materials.outreach_prompt import FIELD_FOCUS, METHOD_FOCUS
from baoyan.modules.mentor_matching.library.vocabulary import questionnaire_catalog


@pytest.mark.parametrize('kind,profile_revision', [('outreach', 1), ('outreach', None), ('statement', 1)])
def test_field_and_method_guidance_reaches_only_outreach_model(monkeypatch, kind, profile_revision):
    evidence = [Evidence(id='P1', source='本人项目', text='负责膜分离实验。', confirmed=True, role='self_report')]
    payload = GenerateWrite(kind=kind, profile_revision=profile_revision, request_id=uuid4())
    async def model(config, instructions, body, schema):
        if kind == 'outreach':
            for field in questionnaire_catalog()['fields']:
                assert FIELD_FOCUS[field['id']] in instructions
            assert all(focus in instructions for focus in METHOD_FOCUS.values())
            assert '模型阅读参考不等于本人读过' in instructions
            assert '不能作为本人项目经历' in instructions
            assert '本次没有选中任何附件' in instructions
            assert ('本次不使用个人画像' in instructions) == (profile_revision is None)
        else:
            assert '【按领域选择关注点】' not in instructions
        # Field guidance must never be added as citable personal evidence.
        assert body['evidence'] == [e.model_dump() for e in evidence]
        return Generated(title='合成邮件', body='老师您好，拟了解膜分离研究机会。',
                         evidence_ids=['P1'], missing_information=[]), {'model_requests': 1}, 'synthetic'
    monkeypatch.setattr(service, 'json_completion', model)
    result, usage, _ = asyncio.run(service.call_model(None, payload, evidence))
    assert result.evidence_ids == ['P1'] and usage['model_requests'] == 1


def test_unprovided_evidence_still_rejected_with_field_guidance(monkeypatch):
    async def model(*args):
        return Generated(title='无依据', body='虚构项目', evidence_ids=['FIELD_CHEMISTRY'], missing_information=[]), {}, 'synthetic'
    monkeypatch.setattr(service, 'json_completion', model)
    with pytest.raises(service.MaterialError, match='MODEL_INVALID_RESULT'):
        asyncio.run(service.call_model(None, GenerateWrite(kind='outreach', request_id=uuid4()), []))
