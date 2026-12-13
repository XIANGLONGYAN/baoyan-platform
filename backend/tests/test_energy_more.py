"""No additional staff is a bounded observation, never a substitute for a failed check."""

from uuid import UUID

import pytest

from baoyan.modules.information_search import faculty_energy, official, official_direct
from test_faculty_energy import INITIAL, NEXT, PERSON, OTHER, PROJECT, PROFILE, listing, profile, page
from test_workflow_source_recovery import setup, request


@pytest.mark.asyncio
@pytest.mark.parametrize('condition,reason', [
    ('unsupported-project', 'official_read_incomplete'),
    ('unread-candidate', 'official_read_incomplete'),
    ('missing-project-body', 'official_read_incomplete'),
    ('timeout', 'official_read_incomplete'),
    ('only-seen', 'no_additional_originals'),
    ('unrelated', 'no_additional_originals'),
    ('matching', ''), ('partial-with-evidence', ''), ('blank-spacer', 'no_additional_originals'),
])
async def test_recheck_only_unseen_cvs_and_do_not_overstate_coverage(tmp_path, monkeypatch, condition, reason):
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    candidates = [PERSON]
    reads = []

    def campus(url):
        reads.append(url)
        if url == faculty_energy._ROSTER:
            links = ''.join(f'<a class="people" href="/index/ziyoushizi/{index}.html">{name}</a>'
                            for index, name in enumerate(candidates, 20))
            return page(url, '全职师资', listing(links))
        idx = int(url.rsplit('/', 1)[1].split('.')[0]) - 20
        name = candidates[idx]
        if idx and condition == 'timeout':
            raise TimeoutError()
        # One genuine match sits beyond the scan bound in unread-candidate.
        unrelated = condition in ('unrelated', 'unread-candidate', 'blank-spacer')
        project = OTHER if unrelated and 0 < idx < 4 else PROJECT
        data = profile(name, project)
        if idx and condition == 'unsupported-project':
            data = data.replace(PROJECT, '<a href="/other">' + PROJECT + '</a>')
        if idx and condition == 'partial-with-evidence':
            data = data.replace(PROJECT, PROJECT + '</span></p><p><span><a href="/other">另一条项目</a>')
        if idx and condition == 'blank-spacer':
            data = data.replace(OTHER, OTHER + '</span></p><p><span>  ')
        if idx and condition == 'missing-project-body':
            data = data.replace(PROJECT, '')
        return page(url, name, data)

    monkeypatch.setattr(official_direct, '_html', campus)
    first = await runtime.start('student', request(INITIAL))
    focused = await runtime.start('student', request(NEXT, first))
    assert [c.url for c in focused.cards] == [PROFILE]
    if condition != 'only-seen':
        candidates.append('许甲')
    if condition == 'unread-candidate':
        candidates.extend(['王丙', '李丁', '陈乙'])
    reads.clear()
    more = await runtime.start('student', request('再找一些', focused))
    assert reads[0] == faculty_energy._ROSTER and PROFILE not in reads
    assert len(reads) == min(len(candidates), 4)
    if reason:
        assert not more.cards and not more.answer_blocks
        assert more.platform_reasons['official'] == reason
    else:
        assert [c.title for c in more.cards] == ['许甲']
        assert more.cards[0].summary == PROJECT
    assert official_direct.DIRECTORY_READS.get() is None
    if condition in ('unrelated', 'only-seen'):
        assert more.state == 'failed' and not more.platform_status
        ask = request('给我详细的研究方向。', more).model_copy(update={
            'displayed_turn_id': UUID(str(focused.turn_id)), 'displayed_doc_ids': [focused.cards[0].doc_id],
        })
        detail = await runtime.start('student', ask)
        assert [c.url for c in detail.cards] == [PROFILE]
        assert detail.cards[0].summary == PROJECT
