import pytest

from baoyan.modules.information_search import workflow_fallback as fallback
from baoyan.modules.official_notices import reader


@pytest.mark.asyncio
@pytest.mark.parametrize('label,accepted', [
    ('材料学院2027年招收推荐免试研究生工作实施细则', True),
    ('材料学院2026年招收推荐免试研究生工作实施细则', False),
    ('材料学院2027年推荐免试拟录取名单公示', False),
    ('其他学院2027年推免实施细则', False),
    ('材料学院2027年博士推免实施细则', False),
])
async def test_plan_from_same_school_column(monkeypatch, label, accepted):
    base = 'https://mse.example.edu.cn/'
    old = dict(platform='official', title='材料学院2026年推免实施细则-示例大学',
               read_status='readable', url=base+'old')
    goal = dict(school=dict(value='示例大学'), department=dict(value='材料学院'))
    calls = []

    def download(url, domains, *, check_redirect):
        calls.append(url)
        pages = {'old': '<a href="https://other.edu.cn/">通知公告</a><a href="/list">通知公告</a>',
                 'list': f'<a href="/current">{label}</a>', 'current': 'content'}
        return url, 'text/html', ('<meta charset="utf-8">'+pages[url.removeprefix(base)]).encode()

    monkeypatch.setattr(reader, 'download', download)
    monkeypatch.setattr(reader, 'direct_read', lambda url, *args, **kwargs: dict(
        title=label, url=url, text='示例大学线上复试', text_truncated=False))
    result = await fallback._current_plan([old], goal, '2027年推免复试', fallback.model.Budget())
    assert bool(result) == accepted
    assert calls == [base+'old', base+'list'] + ([base+'current'] if accepted else [])
