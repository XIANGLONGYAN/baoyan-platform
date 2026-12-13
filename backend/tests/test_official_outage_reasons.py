"""A missing answer must distinguish an unsupported question from a failed read."""
import pytest

from baoyan.modules.information_search import official, official_direct
from baoyan.web_sources import WebError
from test_workflow_source_recovery import ORIGINAL, request, setup


@pytest.mark.asyncio
@pytest.mark.parametrize(('question', 'reason'), [
    ('厦门大学能源学院 徐文彬老师有没有用机器学习做电催化？', 'separate_person_direction'),
    ('浙江大学化工学院2027年机器学习辅助催化剂设计的导师', 'separate_intake_direction'),
])
async def test_intersection_refusal_does_not_claim_a_search(tmp_path, question, reason):
    runtime, calls = setup(tmp_path)
    result = await runtime.start('student', request(question))
    assert calls == ['interpret'] and result.state == 'failed' and not result.cards
    assert not result.platform_status and result.platform_reasons['official'] == reason


@pytest.mark.asyncio
@pytest.mark.parametrize(('question', 'reason'), [
    ('改成浙江大学的呢？', 'restart_school'),
    ('去年的报名条件是什么？', 'specify_intake'),
])
async def test_rejected_followup_does_not_read_previous_school(tmp_path, question, reason):
    runtime, calls = setup(tmp_path)
    first = await runtime.start('student', request())
    result = await runtime.start('student', request(question, first))
    assert calls == ['interpret', 'direct', 'interpret'] and not result.cards
    assert not result.platform_status and result.platform_reasons['official'] == reason
    assert len(runtime.store.completed('student', first.task_id)) == 1


@pytest.mark.asyncio
async def test_plan_is_not_a_checklist(tmp_path):
    plan = {**ORIGINAL, 'title': '计算机学院2027年硕士研究生招生计划',
            'read_text': '2027年硕士研究生各专业招生人数见下表。'}
    runtime, calls = setup(tmp_path, rows=[plan])
    first = await runtime.start('student', request('南京大学计算机学院研究生招生通知'))
    assert first.cards[0].title == plan['title']
    result = await runtime.start('student', request('申请材料有哪些？', first))
    assert calls.count('direct') == 2 and not result.cards
    assert result.platform_reasons['official'] == 'no_application_checklist'


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', [TimeoutError('private'), WebError('WEB_UNAVAILABLE')])
async def test_failed_reread_is_not_empty_success(tmp_path, failure):
    runtime, _ = setup(tmp_path)
    first = await runtime.start('student', request())

    async def unavailable(*args, **kwargs):
        raise failure

    runtime.fallback_search = unavailable
    again = await runtime.start('student', request('再找一些', first))
    assert not again.platform_status and not again.cards and 'private' not in again.model_dump_json()
    assert again.platform_reasons.get('official') != 'no_additional_originals'
    if isinstance(failure, TimeoutError):
        assert again.platform_reasons['official'] == 'official_read_incomplete'
    assert len(runtime.store.completed('student', first.task_id)) == 1
    assert official_direct.DIRECTORY_READS.get() is None


@pytest.mark.asyncio
@pytest.mark.parametrize(('partial', 'reason'), [
    (False, 'no_matching_direction'), (True, 'official_read_incomplete'),
])
async def test_no_matching_profile_requires_completed_reads(tmp_path, monkeypatch, partial, reason):
    runtime, _ = setup(tmp_path)
    seen = []
    url = 'https://energy.xmu.edu.cn/info/1111/2345.htm'
    monkeypatch.setattr(official_direct, '_links', lambda *args: [(url, '张晓明', None)])

    def detail(target):
        seen.append(target)
        if partial:
            raise OSError('private')
        return dict(url=url, title='张晓明-厦门大学能源学院',
                    text='研究方向为机器学习用于药物设计。' * 5), b''

    monkeypatch.setattr(official_direct, '_html', detail)

    runtime.fallback_search = official.search_official_fallback
    result = await runtime.start('student', request('厦门大学能源学院 有没有用机器学习做电池设计的老师？'))
    assert seen == [url] and not result.cards and not result.platform_status
    assert result.platform_reasons['official'] == reason and 'private' not in result.model_dump_json()
    assert official_direct.DIRECTORY_READS.get() is None


@pytest.mark.asyncio
async def test_actual_reread_skips_only_already_seen_profiles(tmp_path, monkeypatch):
    url = 'https://energy.xmu.edu.cn/info/1111/2345.htm'
    row = {**ORIGINAL, 'url': url, 'title': '张晓明-厦门大学能源学院', 'read_text': '研究方向为电化学。'}
    runtime, _ = setup(tmp_path, rows=[row])
    first = await runtime.start('student', request('厦门大学能源学院导师推荐'))
    assert first.cards[0].url == url
    seen = []

    def listing(directory):
        seen.append(directory)
        return [(url, '张晓明', None)]

    monkeypatch.setattr(official_direct, '_links', listing)
    monkeypatch.setattr(official_direct, '_html', lambda *args: pytest.fail('read prior card'))
    runtime.fallback_search = official.search_official_fallback
    result = await runtime.start('student', request('再找一些', first))
    assert seen and result.platform_reasons['official'] == 'no_additional_originals'
    assert not result.cards and not result.platform_status
    assert official_direct.DIRECTORY_READS.get() is None
