"""Mirror rows must be corroborated by one complete, independently dated article."""
from datetime import timezone

import pytest

from baoyan.modules.official_notices import reader, service, store, title_alerts
from test_notice_title_alerts import ARTICLE, FLAG, SECTION


@pytest.mark.parametrize('case', ['ok', 'unregistered', 'moved', 'date', 'tag', 'publisher', 'third', 'undated', 'conflict'])
def test_verified_desktop_mobile_pair(tmp_path, monkeypatch, case):
    monkeypatch.setenv(FLAG, '1')
    notices = store.NoticeStore(tmp_path / 'alerts.db')
    notices.init()
    day, stamp = '2026-09-01', '2026-09-01T10:00:00Z'
    title = '合成大学合成院系2027年博士招生计划'
    tag = '方案' if case == 'tag' else '计划'
    second = title.replace('合成院系', '其他学院') if case == 'publisher' else title
    second_day = '2026-08-30' if case == 'date' else day
    first = f'<li><a href="{ARTICLE}">{day}<p>{title}</p></a></li>'
    card = f'<li><a href="{ARTICLE}">{second}<p>{tag}</p>{second_day}</a></li>'
    markup = '<title>研究生招生-合成大学合成院系</title>' + first + card + (card if case == 'third' else '')
    page = reader.direct_read(SECTION, service.DOMAINS, downloaded=(SECTION, 'text/html', markup.encode()))
    detail = dict(url=ARTICLE, title=title, text='请在报名截止前提交申请材料并完成报名。' * 5,
                  text_truncated=False, _discovery={'kind': 'detail'})
    if case != 'undated':
        detail['_discovery']['publication_text'] = '发布日期：' + ('2026-08-30' if case == 'conflict' else day)
    index = dict(registered=case != 'unregistered', baseline=[],
                 waiting=[dict(url=ARTICLE, new_listing=True, since=stamp)])
    follow = dict(background=True, school='合成大学', department='合成院系', since=stamp,
                  cutoff=stamp, listings={SECTION: index})
    state = dict(sections={SECTION: {}}, sources={SECTION: page, ARTICLE: detail},
                 quota_detail={ARTICLE: SECTION}, article_redirects={ARTICLE: SECTION})
    job = dict(_owner='student', _follow=follow, _state=state, status='failed', error='MODEL_QUOTA')
    if case == 'moved':
        job.update(status='partial', error=None)
    with notices.db() as db:
        title_alerts.record(db, job, stamp, timezone.utc)
        assert title_alerts.exists(db) == (case == 'ok')
