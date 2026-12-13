"""Capacity pressure from displaced links cannot discard the next live title."""
from baoyan.modules.official_notices import follow_index, official_only
from test_notice_title_alerts import SECTION, listing
from test_notice_quota import DATE, STOP, TITLE


def test_new_visible_title_keeps_a_slot_before_retired_links():
    cutoff = '2026-09-02T04:00:00+00:00'
    previous = '2026-08-29T04:00:00+00:00'
    page = listing([(STOP, TITLE+'三', DATE)])
    old = [dict(url=STOP.replace('102.html', f'{n}.html'), since=previous, new_listing=True, attempts=3)
           for n in range(500, 750)]
    index = dict(registered=True, known=[], baseline=[], waiting=old)
    follow = dict(official_only=True, background=True, since=previous, cutoff=cutoff,
                  school='合成大学', department='合成院系', listings={SECTION: index})
    job = dict(_follow=follow, _state={'sources': {SECTION: page}}, warnings=[])
    links = follow_index.prioritize(job, SECTION, page['_discovery']['links'])
    assert [i['url'] for i in official_only.candidates(page, follow, links)] == [STOP]
    assert len(index['waiting']) == 250 and index['waiting'][0]['url'] == STOP
    assert 'DISCOVERY_LINKS_TRUNCATED' in job['warnings']
