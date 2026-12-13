"""Discover monitoring columns from just a school and unit, without pre-seeded URLs."""

from datetime import datetime, timedelta, timezone

import pytest

from baoyan.modules.official_notices import following, service
from baoyan.modules.official_notices.follow_index import balance_listings, other_column
from baoyan.modules.official_notices.schemas import PageExtraction
from baoyan.modules.official_notices.store import NoticeStore
from test_official_notices import TEXT, data, source

SCHOOL = '合成大学'
UNIT = '合成院系'
SECTION = 'https://test.synthetic.edu.cn/graduate/list.htm'
DETAIL = 'https://test.synthetic.edu.cn/graduate/page.htm'


def create_job(tmp_path, monkeypatch, url=''):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'offline')
    store = NoticeStore(tmp_path / 'trial.sqlite3')
    store.init()
    following.add_verified(store, 'trial', following.FollowTarget(
        school=SCHOOL, department=UNIT, source_url=url))
    _, identifier = following.start(store, 'trial')
    return store, identifier


class OfficialWeb:
    def __init__(self, hits):
        self.queries, self.reads = [], []
        self.hits = iter(hits)

    async def search(self, query):
        self.queries.append(query)
        return next(self.hits)

    async def read(self, url):
        self.reads.append(url)
        if url == SECTION:
            return source(SCHOOL + UNIT + '研究生通知') | dict(
                url=SECTION, title='研究生通知',
                _discovery={'kind': 'section', 'identity_text': SCHOOL + UNIT,
                            'links': [{'url': DETAIL, 'label': '推免通知', 'role': 'detail'}]})
        assert url == DETAIL
        return source(TEXT + '\n' + UNIT) | dict(url=DETAIL)


async def extract(*_):
    return PageExtraction(notice=data(), follow_refs=[]), {}, 'offline'


def collect(store, identifier, web):
    service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=web, model=extract))
    job = store.get(identifier)
    assert job['status'] == 'succeeded', job.get('error')
    assert len(job['notice_ids']) == 1
    assert list(job['_state']['sections']) == [SECTION]
    assert job['usage']['fetch_requests'] == 2
    assert len(store.sections('trial', job['request']['criteria'])) == 1
    assert not store.sections('another-owner', job['request']['criteria'])
    following.finish(store, job)


def test_follow_queries_keep_unit_names_and_respect_limits():
    target = {'school': SCHOOL, 'department': '研究生招生办公室'}
    assert service.follow_queries({'max_searches': 1}, target) == [
        '合成大学 研究生招生办公室 研究生招生 通知公告']
    # Searching for an individual notice keeps its original strategy.
    assert service.queries({'schools': [SCHOOL], 'entry_year': 2027, 'topic': '推免'})[0].endswith('预推免 通知')


def test_explicit_source_uses_no_search(tmp_path, monkeypatch):
    store, identifier = create_job(tmp_path, monkeypatch, SECTION)
    web = OfficialWeb([])
    collect(store, identifier, web)
    assert web.queries == [] and web.reads == [SECTION, DETAIL]


def test_one_old_article_does_not_stop_column_discovery(tmp_path, monkeypatch):
    store, identifier = create_job(tmp_path, monkeypatch)
    web = OfficialWeb([[{'url': DETAIL, 'title': '推免招生通知'}],
                       [{'url': DETAIL + '#1', 'title': '旧通知'},
                        {'url': SECTION, 'title': '研究生招生'}]])
    collect(store, identifier, web)
    assert web.reads == [DETAIL, SECTION]
    assert len(web.queries) == 2 and web.queries[1].endswith('官网 通知公告')
    # A subsequent run re-reads the real listing and avoids fresh web search.
    _, identifier = following.start(store, 'trial', instant=datetime.now(timezone.utc) + timedelta(minutes=11))
    web = OfficialWeb([])
    collect(store, identifier, web)
    assert web.reads == [SECTION, DETAIL] and web.queries == []


@pytest.mark.parametrize('label', ['研究生通知', '硕士招生', '研究生招生', '博士招生'])
def test_first_query_prioritises_reusable_college_section(label):
    target = dict(school='示例大学', department='材料学院')
    entries = [
        dict(title='示例大学材料科学与工程学院', url='https://other.synthetic.edu.cn/'),
        dict(title='示例大学材料学院推免通知', url='https://example.synthetic.edu.cn/old.pdf#1'),
        dict(title='通知公告 | 示例大学材料学院', url='https://example.synthetic.edu.cn/news'),
        dict(title=label, url=SECTION),
    ]
    assert [entry['url'] for entry in sorted(entries, key=lambda h: service.follow_hit_rank(h, target))] == [
        SECTION, entries[2]['url'], entries[0]['url'], entries[1]['url']]


def test_sibling_discovery_keeps_one_real_neighbor_not_unrelated_hits():
    host = 'https://test.synthetic.edu.cn'
    general = host + '/general.htm'
    state = {'sections': {general: {}}, 'pending': ['r0', 'r1', 'r2', 'r3', 'r4', 'r5'], 'refs': {
        'r0': {'title': '通知公告', 'url': general},
        'r1': {'title': UNIT + '博士招生', 'url': host + '/info/1111/42.htm'},
        'r2': {'title': '历史学院硕士招生', 'url': host + '/info/1075/34.htm'},
        'r3': {'title': UNIT + '硕士招生', 'url': 'https://other.edu.cn/info/1075/44.htm'},
        'r4': {'title': UNIT + '硕士招生', 'url': host + '/info/1075/96.htm'},
        'r5': {'title': UNIT + '博士招生', 'url': host + '/info/1111/43.htm',
               'from_url': general, 'role': 'detail'},
    }}
    page = {'title': '通知公告', 'url': general,
            '_discovery': {'links': [{'url': state['refs']['r5']['url'], 'role': 'detail'}]}}
    hit = other_column(state, page, UNIT)
    assert hit == state['refs']['r4']
    hit['role'] = 'related_hit'
    balance_listings(state, [])
    assert state['pending'] == ['r0', 'r4', 'r5']


def test_two_saved_columns_share_the_first_batch_without_reversing_their_priorities():
    seeds = [SECTION, SECTION.replace('graduate', 'master')]
    state = {'sections': {url: {} for url in seeds}, 'pending': ['current'], 'refs': {}}
    for group, origin in enumerate(seeds):
        for index in range(7):
            ref = f'{group}-{index}'
            state['pending'].append(ref)
            state['refs'][ref] = dict(role='detail', url=origin + '?post=' + ref, from_url=origin)
    balance_listings(state, seeds)
    assert state['pending'][1:7] == ['0-0', '1-0', '0-1', '1-1', '0-2', '1-2']


@pytest.mark.parametrize('mode', [
    'matching', 'not-listed', 'host-changed', 'other-school', 'other-unit',
    'other-title', 'absent-listing', 'no-parent-proof', 'other-department',
])
def test_only_same_host_observed_listing_can_supply_a_missing_school_name(mode):
    follow = dict(school=SCHOOL, department='化工学院')
    title = '2027年化工学院接收推荐免试研究生通知'
    article = source(title + '\n化工学院本年度接收推免生。') | {'url': DETAIL, 'title': title}
    link = dict(role='detail', url=DETAIL, from_url=SECTION, label=title)
    meta = dict(identity_text='合成大学化工学院', links=[dict(link)])
    state = {'sections': {SECTION: {}}, 'sources': {SECTION: dict(url=SECTION, _discovery=meta)}}
    event = data().model_copy(update=dict(title=title, identity_evidence=[title], department='化工学院'))
    if mode == 'not-listed':
        meta['links'].clear()
    if mode == 'host-changed':
        article['url'] = DETAIL.replace('test.', 'another.')
    if mode == 'other-school':
        event.school = '另一大学'
    if mode == 'other-unit':
        event.department = '其他学院'
    if mode == 'other-title':
        article['title'] = '另一大学化工学院推免工作安排'
    if mode == 'absent-listing':
        state['sections'].clear()
    if mode == 'no-parent-proof':
        meta['identity_text'] = '合成大学电气学院开学通知 化工学院'
    if mode == 'other-department':
        meta['links'][0]['label'] = '2027年石油化工学院博士招生'
    listing = service.verified_listing(follow, state, link, article)
    extracted = PageExtraction(notice=event, follow_refs=[])
    result, errors = service.validate(extracted, article, [], expected_school=SCHOOL, listing=listing)
    if mode == 'matching':
        assert result and not service.follow_mismatch(follow, result.model_dump(), article['text'])
        assert result.identity_evidence == [title] and result.school == SCHOOL
    else:
        assert not result and 'IDENTITY_EVIDENCE_INSUFFICIENT' in errors
