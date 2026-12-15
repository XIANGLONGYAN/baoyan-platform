import asyncio
from types import SimpleNamespace

import pytest
from baoyan.modules.mentor_matching.intents import homepage as service


URL = 'https://faculty.example.edu.cn/person'
PAGE = dict(url=URL, id='S1', title='张老师', fetched_at='2026-12-10T08:00:00Z',
            sha256='a' * 64, text='甲大学 材料学院\n姓名：张老师\n职称：副教授\n【研究方向】\n高分子材料')


def draft(monkeypatch, content, *, offline=False, source=PAGE):
    async def read(self, url):
        if offline:
            raise service.WebError('WEB_PAGE_UNAVAILABLE')
        return source

    async def model(*args, **kwargs):
        assert not offline
        if isinstance(content, Exception):
            raise content
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setattr(service.NativeWeb, 'read', read)
    monkeypatch.setattr(service.NativeSettings, 'from_env', lambda: None)
    monkeypatch.setattr(service, 'model_response', model)
    row = dict(homepage=URL, preferences={}, target=dict(name='张老师', school='甲大学'), sources=[source])
    return asyncio.run(service.read_homepage(row, service.HomepageRead(expected_revision=1)))


@pytest.mark.parametrize('content', [None, '', '[]', 'null', '{', '{"fields":[]}', TimeoutError(),
                                     service.WebError('MODEL_INVALID_RESULT'),
                                     '{"title":{"value":"院士","quote":"不在原文"}}'])
def test_verified_labels_survive_model_failure(monkeypatch, content):
    result = draft(monkeypatch, content)
    assert result.info.title == '副教授' and result.info.research == '高分子材料'
    assert not result.from_snapshot


@pytest.mark.parametrize('content', [
    '```json\n{"department":{"value":"材料学院","quote":"甲大学 材料学院"}}\n```',
    '{"fields":{"department":{"value":"材料学院","quote":"甲大学 材料学院"},"phone":{"value":"12',
])
def test_complete_facts_survive_nonstandard_result(monkeypatch, content):
    info = draft(monkeypatch, content).info
    assert info.department == '材料学院' and not info.phone


def test_saved_copy_requires_same_url_and_identity(monkeypatch):
    result = draft(monkeypatch, None, offline=True)
    assert result.from_snapshot and result.info.title == '副教授'
    with pytest.raises(service.WebError, match='WEB_PAGE_UNAVAILABLE'):
        draft(monkeypatch, None, offline=True, source=dict(PAGE, url=URL+'2'))
    with pytest.raises(service.WebError, match='INTENT_HOMEPAGE_IDENTITY'):
        draft(monkeypatch, None, offline=True, source=dict(PAGE, text='乙大学'))


def test_no_guess_on_directory(monkeypatch):
    directory = dict(PAGE, text=PAGE['text']+'\n姓名：李老师\n电话：12345')
    result = draft(monkeypatch, None, source=directory)
    assert result.source.text == directory['text']
    assert not result.info.phone and not result.info.title
