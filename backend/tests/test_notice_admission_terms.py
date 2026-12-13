"""Require an explicit graduate-admission action in both discovery and body evidence."""
import pytest

from baoyan.modules.official_notices import discovery, service
from baoyan.modules.official_notices.schemas import PageExtraction
from test_official_notices import data, source


@pytest.mark.parametrize('action,expected', [
    ('博士研究生“申请-考核”选拔办法', True),
    ('硕士研究生申请—考核选拔办法', True),
    ('专业学位博士研究生报考条件及申请材料要求', True),
    ('学术博士研究生（专项）报名通知', True),
    ('博士研究生（联合培养专项）报名通知', True),
    ('博士研究生专项计划报名通知', True),
    ('研究生申请-考核结果公示', False),
    ('博士研究生（校内竞赛）报名通知', False),
    ('本科生（创新专项）报名通知', False),
    ('研究生奖学金申请材料要求', False),
])
def test_application_terms_reach_body_verification(action, expected):
    title = '合成大学合成院系2027年' + action
    section = 'https://synthetic.edu.cn/zs/list.htm'
    html = ('<title>研究生招生</title><header>合成大学合成院系</header>'
            f'<li>2026-09-01<a href="/info/1/234.htm">{title}</a></li>')
    meta = discovery.inspect_html(section, html)
    assert any(row['role'] == 'detail' for row in meta['links']) is expected
    notice = data().model_copy(update=dict(title=title, year_quote=title, identity_evidence=[title]))
    result = PageExtraction(notice=notice, follow_refs=[])
    assert bool(service.validate(result, source(title), [])[0]) is expected
    assert service.validate(result, source('合成大学合成院系其他文件'), [])[0] is None
