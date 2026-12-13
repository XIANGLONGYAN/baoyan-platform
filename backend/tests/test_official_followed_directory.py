"""Quota fallback can use one live, verified admission listing of the current user."""
from functools import partial

import pytest

from baoyan.modules.information_search import api, official, official_direct as direct, workflow_api
from baoyan.modules.official_notices import following as follows, store
from baoyan.web_sources import WebError
from test_official_direct import html, site
from test_workflow_source_recovery import request, setup

SCHOOL, UNIT = '天津大学', '计算机学院'
ISSUER = SCHOOL + UNIT
QUESTION = ISSUER + '2027推免报名通知'
INDEX = 'https://test.tju.edu.cn/yjszs/list.htm'
DETAIL = 'https://test.tju.edu.cn/info/1024/125.htm'
TITLE = ISSUER + '2027年接收推荐免试研究生报名通知'
TEXT = ('所有报名考生须于9月12日前登录学校报名系统提交推荐免试研究生申请材料。'
        '申请材料包括成绩单和个人陈述，学院通过报名系统通知考生，考核安排另行公布。')


def listing(url=DETAIL, title=TITLE, issuer=ISSUER):
    return html('通知公告-' + issuer, f'<li><a href="{url}">{title}</a></li>')


def watch(folder, url=INDEX, verified=True, explicit=True):
    db = store.NoticeStore(folder / 'notice.sqlite3')
    db.init()
    target = follows.FollowTarget(school=SCHOOL, department=UNIT, source_url=url if explicit else '')
    follows.add_verified(db, 'student', target)
    _, job_id = follows.start(db, 'student')
    job = db.get(job_id, 'student')
    section = dict(url=url, title='旧标题不可用', checked_at=store.now())
    job['_state'] = dict(sources={url: {'text': '旧正文不可用'}}, sections={url: section} if verified else {})
    job.update(status='succeeded', stage='completed')
    db.save(job)
    follows.finish(db, job)
    assert follows.read(db, 'student')['targets'][0]['last_success_at']
    return db


@pytest.mark.asyncio
@pytest.mark.parametrize('explicit', [True, False])
async def test_owner_directory_is_reread_without_model_or_archive(tmp_path, site, explicit, monkeypatch):
    db = watch(tmp_path, explicit=explicit)
    if not explicit:
        # An issuing college may be new to us while another verified college
        # already binds the institution to one unique official domain.
        monkeypatch.delitem(official.SCHOOL_DOMAINS, SCHOOL)
        monkeypatch.setitem(direct._ADMISSIONS, (SCHOOL, '材料学院'), INDEX.replace('test.', 'another.'))
    docs, visits = site
    runtime, calls = setup(tmp_path)
    monkeypatch.setattr(workflow_api, 'install', lambda *args, **kwargs: runtime)
    api.create_router(tmp_path / 'messages.db', None, lambda: 'student', source_stores=(None, db, None))
    for url in (DETAIL, DETAIL.replace('125', '126')):
        docs[INDEX] = listing(url)
        docs[url] = html(TITLE + '-' + ISSUER, f'<article>{TEXT}</article>')
        result = await runtime.start('student', request(QUESTION))
        assert [(c.url, c.read_text) for c in result.cards] == [(url, TEXT)]
        assert visits[-2:] == [INDEX, url]
        assert '不可用' not in str(result.cards) and INDEX not in str(result.cards)
    assert calls == ['interpret', 'interpret']
    other = await runtime.start('other', request(QUESTION))
    assert not other.cards and INDEX not in other.model_dump_json()
    assert len(visits) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['owner', 'scope', 'unverified', 'paused', 'wrong_domain', 'query', 'failed',
                                  'teacher', 'unknown', 'private', 'disabled', 'foreign_job', 'renamed', 'redirect', 'offsite'])
async def test_no_subscription_or_unsafe_entry_cannot_supply_articles(tmp_path, site, case):
    docs, visits = site
    url = {'wrong_domain': INDEX.replace('tju', 'nju'), 'query': INDEX+'?x=123'}.get(case, INDEX)
    db = watch(tmp_path, url=url, verified=case != 'unverified')
    if case in ('paused', 'disabled', 'failed', 'foreign_job'):
        state = follows.read(db, 'student')
        target = state['targets'][0]
        with db.db() as sql:
            if case == 'paused':
                state['periodic'] = False
            elif case == 'disabled':
                state['enabled'] = False
            elif case == 'failed':
                target['last_error'] = 'SECTION_IDENTITY_UNVERIFIED'
            else:
                sql.execute('UPDATE notice_jobs SET owner=? WHERE id=?', ('other', target['last_job_id']))
            follows.save_db(sql, 'student', state)
    docs[INDEX] = {'redirect': b'redirect', 'renamed': listing(issuer=SCHOOL+'化学学院'),
                   'offsite': listing(url=DETAIL.replace('test.', 'other.'))}.get(case, listing())
    owner = 'other' if case == 'owner' else 'student'
    question = {'scope': SCHOOL+'化学学院2027推免报名通知', 'unknown': '合成大学计算机学院招生',
                'teacher': ISSUER+'导师推荐', 'private': ISSUER+'推免名单'}.get(case, QUESTION)
    with pytest.raises(WebError):
        await official.search_official_fallback(owner, question, original_query=True, notice_store=db)
    assert visits == ([INDEX] if case in ('renamed', 'redirect', 'offsite') else [])


@pytest.mark.asyncio
async def test_owner_can_exclude_official_search(tmp_path, site):
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = partial(official.search_official_fallback, notice_store=watch(tmp_path))
    for text in ('只看小红书，' + QUESTION, QUESTION + '，排除官网'):
        result = await runtime.start('student', request(text))
        assert not result.cards and INDEX not in result.model_dump_json()
    assert not site[1]


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['private', 'year', 'other_unit', 'wrong_publisher', 'expired'])
async def test_followed_listing_still_requires_an_admissible_current_body(tmp_path, site, case):
    docs, visits = site
    db = watch(tmp_path)
    title = {'private': TITLE + '名单', 'year': TITLE.replace('2027', '2026'),
             'other_unit': TITLE.replace(UNIT, '电气学院')}.get(case, TITLE)
    docs[INDEX] = listing(title=title)
    article_title = title.replace(UNIT, '电气学院') if case == 'wrong_publisher' else title
    docs[DETAIL] = b'redirect' if case == 'expired' else html(article_title, f'<article>{TEXT}</article>')
    with pytest.raises(WebError):
        await official.search_official_fallback('student', QUESTION, original_query=True, notice_store=db)
    assert visits == ([INDEX, DETAIL] if case in ('wrong_publisher', 'expired') else [INDEX])
