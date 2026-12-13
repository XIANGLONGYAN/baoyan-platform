import asyncio

import pytest

from baoyan.modules.information_search import xhs
from baoyan.modules.information_search.api import Mentor, build_block


def success(**data):
    return {'ok': True, 'data': data}


def failed(code):
    return {'ok': False, 'error': {'code': code}}


def card(note_id, title):
    return {'note_id': note_id, 'title': title, 'note_ref': f'opaque-{note_id}'}


def detail(note_id, text, url=None):
    return success(note_id=note_id, source_url=url or f'https://www.xiaohongshu.com/explore/{note_id}',
                   title=f'笔记 {note_id}', text=text)


class Connector:
    def __init__(self, notes, details, login=None):
        self.notes = notes
        self.details = details
        self.login = login or success(status='logged_in')
        self.calls = []
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        self.closed = True

    async def call_tool(self, tool, params):
        self.calls.append((tool, params))
        if tool == 'xhs_check_login':
            return self.login
        if tool == 'xhs_search':
            return success(notes=self.notes)
        return self.details[params['note_ref']]


@pytest.mark.asyncio
async def test_xhs_prefers_relevant_cards_and_reads_past_three_unique_candidates():
    notes = [card('noise', '校园日常'), card('a', '样例大学 张三 导师评价'),
             card('a', '重复'), card('b', '样例大学 评价'), card('c', '组会'),
             card('d', '校友纪念'), *(card(str(i), '辛苦啦') for i in range(12))]
    connector = Connector(notes, {
        'opaque-a': detail('a', '样例大学张三组会：每周一次。'),
        'opaque-b': detail('b', '这段正文没有对应主题。'),
        'opaque-c': detail('c', '样例大学这条组会原文应保持原句。'),
        'opaque-noise': detail('noise', '没有匹配内容。'),
        'opaque-d': detail('d', '样例大学张三评价：第四篇有效正文。'),
        'opaque-0': detail('0', '没有匹配内容。'),
        'opaque-1': detail('1', '没有匹配内容。'),
    })
    records = await xhs.search_xhs('private-owner', ' 样例大学  张三 评价 ',
                                   connector_factory=lambda: connector)
    assert connector.closed
    assert connector.calls == [
        ('xhs_check_login', {}),
        ('xhs_search', {'keyword': '样例大学 张三 评价', 'limit': 8}),
        ('xhs_read_note', {'note_ref': 'opaque-a'}),
        ('xhs_read_note', {'note_ref': 'opaque-b'}),
        ('xhs_read_note', {'note_ref': 'opaque-c'}),
        ('xhs_read_note', {'note_ref': 'opaque-noise'}),
        ('xhs_read_note', {'note_ref': 'opaque-d'}),
        ('xhs_read_note', {'note_ref': 'opaque-0'}),
        ('xhs_read_note', {'note_ref': 'opaque-1'}),
    ]
    assert [record['url'].rsplit('/', 1)[-1] for record in records] == ['a', 'c', 'd']
    assert records[0]['excerpt'] == '样例大学张三组会：每周一次。'
    assert records[0]['read_status'] == 'readable'


@pytest.mark.asyncio
async def test_xhs_verification_preserves_prior_evidence_and_stops_reads():
    connector = Connector([card('a', '面试'), card('b', '面试'), card('c', '面试')], {
        'opaque-a': detail('a', '面试经验原文。'),
        'opaque-b': failed('VERIFICATION_REQUIRED'),
    })
    with pytest.raises(xhs.XhsSearchUnavailable) as stopped:
        await xhs.search_xhs('owner', '面试', connector_factory=lambda: connector)
    assert connector.closed
    assert connector.calls[-1] == ('xhs_read_note', {'note_ref': 'opaque-b'})
    assert stopped.value.status == 'verification_required'
    assert len(stopped.value.records) == 1


@pytest.mark.asyncio
async def test_xhs_keeps_the_note_access_query_needed_to_open_the_page():
    token = "ABn7gPN5J4oeAIlgTdlZx3IIhXzM2qsoX_JqbPYCoYYjg="
    url = f"https://www.xiaohongshu.com/explore/a?utm_source=copy&xsec_token={token}&xsec_source=pc_search"
    connector = Connector([card("a", "样例大学 评价")], {
        "opaque-a": detail("a", "样例大学组会评价。", url),
    })
    records = await xhs.search_xhs("owner", "样例大学 评价", connector_factory=lambda: connector)
    assert records[0]["url"] == (
        f"https://www.xiaohongshu.com/explore/a?xsec_token={token}&xsec_source=pc_search"
    )
    assert "utm_source" not in records[0]["url"]

    other = "https://www.xiaohongshu.com/explore/bbbbbbbbbbbbbbbbbbbbbbbb?xsec_token=" + token
    mismatched = Connector([card("a", "导师招生")], {"opaque-a": detail("a", "招收推免生", other)})
    with pytest.raises(xhs.XhsSearchUnavailable) as stopped:
        await xhs.search_xhs("owner", "导师招生", connector_factory=lambda: mismatched)
    assert stopped.value.code == "NOTE_ID_MISMATCH"
    assert stopped.value.records == []


@pytest.mark.asyncio
async def test_xhs_has_no_usable_citation_when_connector_identity_changes():
    connector = Connector([card('a', '导师招生')], {
        'opaque-a': detail('a', '招收推免生', 'https://example.org/other'),
    })
    with pytest.raises(xhs.XhsSearchUnavailable) as stopped:
        await xhs.search_xhs('owner', '导师招生', connector_factory=lambda: connector)
    assert stopped.value.code == 'NOTE_ID_MISMATCH'
    assert stopped.value.records == []


@pytest.mark.asyncio
async def test_exact_search_clues_survive_unreadable_body_and_stop_on_verification():
    ids = [digit * 24 for digit in 'abcd']
    links = ['https://www.xiaohongshu.com/explore/' + note_id for note_id in ids]
    notes = [dict(card(ids[0], '推免面试经验'), source_url=links[0]),
             dict(card(ids[1], ''), source_url=links[1]),
             dict(card(ids[2], '面试经验待验证'), source_url=links[2]),
             dict(card(ids[3], '面试经验'), source_url='https://example.org/incorrect')]
    connector = Connector(notes, {
        'opaque-' + ids[0]: detail(ids[0], ' '),
        'opaque-' + ids[1]: detail(ids[1], None),
        'opaque-' + ids[2]: failed('VERIFICATION_REQUIRED'),
    })
    notes[1]['note_ref'] = None
    connector.notes = [notes[0], notes[1], notes[2]]
    with pytest.raises(xhs.XhsSearchUnavailable, match='VERIFICATION_REQUIRED') as stopped:
        await xhs.search_xhs('owner', '面试', connector_factory=lambda: connector)
    assert [(row['title'], row['url'], row['read_status']) for row in stopped.value.records] == [
        ('推免面试经验', links[0], 'excerpt_only'),
        ('面试经验待验证', links[2], 'excerpt_only'),
    ]
    missing = Connector([notes[1], notes[3]], {
        'opaque-' + ids[3]: detail(ids[3], ''),
    })
    assert await xhs.search_xhs('owner', '面试', connector_factory=lambda: missing) == [
        {'platform': 'xiaohongshu', 'title': '', 'url': links[1],
         'excerpt': '', 'read_status': 'excerpt_only'},
    ]


@pytest.mark.asyncio
async def test_xhs_distinguishes_empty_results_from_login_and_timeout(monkeypatch):
    no_results = Connector([], {})
    assert await xhs.search_xhs('owner', '最新导师招生', connector_factory=lambda: no_results) == []
    assert no_results.calls[-1] == ('xhs_search', {
        'keyword': '最新导师招生', 'limit': 8, 'sort_by': 'latest',
    })

    logged_out = Connector([], {}, success(status='not_logged_in'))
    with pytest.raises(xhs.XhsSearchUnavailable, match='LOGIN_REQUIRED'):
        await xhs.search_xhs('owner', '导师', connector_factory=lambda: logged_out)
    assert len(logged_out.calls) == 1

    class SlowConnector(Connector):
        async def call_tool(self, tool, params):
            await asyncio.sleep(10)

    slow = SlowConnector([], {})
    monkeypatch.setattr(xhs, 'DEADLINE_SECONDS', .01)
    with pytest.raises(xhs.XhsSearchUnavailable, match='UPSTREAM_TIMEOUT'):
        await xhs.search_xhs('owner', '导师', connector_factory=lambda: slow)
    assert slow.closed


# Synthetic labeled records. These cases measure deterministic filtering and
# citation traceability against known inputs, independent of live search rank.
CONTENT_CASES = [
    pytest.param(
        '小红书 示例大学 2026 预推免招生',
        None,
        [
            ('admission-current', '示例大学 2026 预推免招生', '示例大学2026年预推免招生通知公布报名材料。'),
            ('admission-old', '示例大学 2026 招生备考', '示例大学2025年预推免招生报名材料汇总。'),
            ('admission-foreign', '示例大学 2026 预推免招生转发', '对照大学2026年预推免招生通知公布报名材料。'),
        ],
        ['admission-current'], {'招生'}, id='admission-current-year-and-school',
    ),
    pytest.param(
        '小红书 查老师的评价',
        Mentor(name='陈某', school='示例大学', department='化学学院'),
        [
            ('review-target', '示例大学 陈某 化学学院 评价', '我在示例大学化学学院跟陈某做项目时的亲历评价。'),
            ('review-namesake', '示例大学 陈某 化学学院 评价转帖', '我在示例大学材料学院跟陈某做项目时的亲历评价。'),
            ('review-other', '陈某 化学学院 评价', '我在对照大学化学学院跟陈某做项目时的亲历评价。'),
        ],
        ['review-target'], {'评价'}, id='review-same-name-and-wrong-department',
    ),
    pytest.param(
        '小红书 示例大学 2025 夏令营 面经',
        None,
        [
            ('interview-current', '示例大学 2025 夏令营 面经', '示例大学2025年夏令营面经记录了英语问答和专业面试。'),
            ('interview-title-only', '示例大学 2025 夏令营 面经合集', '示例大学2025年校内食堂营业时间已公布。'),
            ('interview-old', '示例大学 2025 夏令营 面经更新', '示例大学2024年夏令营面试有英文自我介绍。'),
        ],
        ['interview-current'], {'招生', '面经'}, id='camp-interview-and-title-only-negative',
    ),
    pytest.param(
        '小红书 示例大学 2026 BG',
        None,
        [
            ('background-current', '示例大学 2026 BG', '示例大学2026年申请背景记录包括绩点和专业排名。'),
            ('background-foreign', '2026 BG 经验', '对照大学2026年申请背景分享谈到英语与排名。'),
            ('background-old', '示例大学 2026 BG 资料', '示例大学2025年申请背景经验包含英语、绩点和排名。'),
        ],
        ['background-current'], {'申请背景'}, id='application-background-school-and-year',
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize('query, mentor, corpus, expected_ids, expected_topics', CONTENT_CASES)
async def test_synthetic_xhs_quality_regression(query, mentor, corpus, expected_ids, expected_topics):
    connector = Connector([card(note_id, title) for note_id, title, _ in corpus], {
        f'opaque-{note_id}': detail(note_id, body) for note_id, _, body in corpus
    })

    async def read(owner, search_term):
        return await xhs.search_xhs(owner, search_term, connector_factory=lambda: connector)

    block = await build_block('synthetic-user', read, query, mentor)
    reads = [params['note_ref'] for action, params in connector.calls if action == 'xhs_read_note']
    ids = [source.url.rsplit('/', 1)[-1] for source in block.sources]
    assert block.status == 'evidence'
    assert ids == expected_ids, {'published_source_ids': ids, 'read_source_refs': reads}
    assert len(reads) == len(corpus), {'read_source_refs': reads}
    assert {point.topic for point in block.points} == expected_topics
    for point in block.points:
        note_id = point.source_url.rsplit('/', 1)[-1]
        assert any(record_id == note_id and point.excerpt in body for record_id, _, body in corpus)


@pytest.mark.asyncio
@pytest.mark.parametrize("detail_result", ["failed", "mismatch", "bare", "signed"])
async def test_signed_search_card_survives_until_detail_is_verified(detail_result):
    note_id = "ab" * 12
    bare = "https://www.xiaohongshu.com/explore/" + note_id
    signed = bare + "?xsec_token=fixture_search&xsec_source=pc_feed"
    note = dict(card(note_id, "面试"), source_url=signed)
    for url in (bare, signed):
        candidate = xhs._search_candidate(dict(note, source_url=url), (), (), set())
        assert candidate["url"] == url
    for bad in (signed.replace(note_id, "cd" * 12), signed.replace("www.xiaohongshu.com", "example.test")):
        assert xhs._search_candidate(dict(note, source_url=bad), (), (), set()) is None
    short = dict(note, note_id="short", source_url=signed.replace(note_id, "short"))
    assert xhs._search_candidate(short, (), (), set()) is None
    fresh = signed.replace("fixture_search", "fixture_detail")
    responses = {"failed": failed("NOTE_SHARE_EXPIRED"), "mismatch": detail(note_id, "面试", bare + "1"),
                 "bare": detail(note_id, "面试", bare), "signed": detail(note_id, "面试", fresh)}
    connector = Connector([note], {note["note_ref"]: responses[detail_result]})
    if detail_result in {"failed", "mismatch"}:
        with pytest.raises(xhs.XhsSearchUnavailable) as caught:
            await xhs.search_xhs("owner", "面试", connector_factory=lambda: connector)
        assert caught.value.records == ([candidate] if detail_result == "failed" else [])
    else:
        records = await xhs.search_xhs("owner", "面试", connector_factory=lambda: connector)
        assert [(r["read_status"], r["url"]) for r in records] == [
            ("readable", fresh if detail_result == "signed" else signed)
        ]


@pytest.mark.asyncio
async def test_worker_persists_the_note_id_separately_from_the_signed_link(monkeypatch):
    from baoyan.modules.information_search import xhs_queue
    from baoyan.modules.xiaohongshu.schemas import ResearchRequest

    note_id = "ab" * 12
    signed = f"https://www.xiaohongshu.com/explore/{note_id}?xsec_token=fixture_worker&xsec_source=pc_feed"

    async def found(owner, query):
        return [{"title": "面试", "url": signed, "match_text": "正文"}]

    async def progress(stage, result):
        assert result.sources[0].note_id == note_id

    monkeypatch.setattr(xhs_queue, "search_xhs", found)
    result = await xhs_queue.run_evidence_task(
        ResearchRequest(mode="collect", keywords=["面试"]), owner="owner", on_progress=progress,
    )
    assert result.result.sources[0].source_url == signed

@pytest.mark.asyncio
async def test_slow_first_read_preserves_unread_relevant_search_links(monkeypatch):
    notes = [dict(card(char * 24, title), source_url=f'https://www.xiaohongshu.com/explore/{char * 24}')
             for char, title in [('a', '样例大学面试'), ('b', '样例大学面试题'), ('c', '其他大学露营')]]

    class SlowFirstRead(Connector):
        async def call_tool(self, tool, params):
            if tool == 'xhs_read_note':
                await asyncio.sleep(2)
            return await super().call_tool(tool, params)

    monkeypatch.setattr(xhs, 'DEADLINE_SECONDS', .02)
    with pytest.raises(xhs.XhsSearchUnavailable) as stopped:
        await xhs.search_xhs('owner', '样例大学 面试', connector_factory=lambda: SlowFirstRead(notes, {}))
    assert stopped.value.code == 'UPSTREAM_TIMEOUT'
    assert [(r['title'], r['read_status']) for r in stopped.value.records] == [
        ('样例大学面试', 'excerpt_only'), ('样例大学面试题', 'excerpt_only')]
