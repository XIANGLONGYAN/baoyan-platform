from uuid import uuid4

import pytest

from baoyan.modules.information_search.scope import ScopeError, resolve_scope
from baoyan.modules.mentor_matching.discovery import DiscoveryRequest, DiscoveryStore


def test_scope_uses_completed_owner_report_and_requested_candidate_indices(tmp_path):
    store = DiscoveryStore(tmp_path / 'discovery.sqlite3')
    store.init()
    job, _ = store.create(
        'owner-one', DiscoveryRequest(profile_revision=1, request_id=uuid4()), {'private': 'profile'}
    )
    with pytest.raises(ScopeError, match='NOT_COMPLETE'):
        resolve_scope(store, 'owner-one', job['id'], [0])
    with pytest.raises(ScopeError, match='NOT_FOUND'):
        resolve_scope(store, 'owner-two', job['id'], [0])
    assert resolve_scope(store, 'owner-one', None, None) == []
    with pytest.raises(ScopeError, match='SCOPE_INVALID'):
        resolve_scope(store, 'owner-one', None, [])
    job.update(status='partial', stage='complete')
    job['result']['sources'] = [{'id': 'source-one'}]
    job['result']['candidates'] = [
        {'name': name, 'school': '天津大学', 'department': '计算机学院', 'email': 'example@example.invalid',
         'identity_evidence': [{'source_id': source, 'quote': name + ' 天津大学'}]}
        for name, source in [('候选甲', 'source-one'), ('候选乙', 'source-one'), ('候选丙', 'missing')]
    ]
    store.save(job)
    actual = resolve_scope(store, 'owner-one', job['id'], [1, 0, 1])
    assert actual == [{'name': name, 'school': '天津大学', 'department': '计算机学院'} for name in ['候选乙', '候选甲']]
    for indices in ([], [2], [3], [-1], [1, 3]):
        with pytest.raises(ScopeError, match='INVALID'):
            resolve_scope(store, 'owner-one', job['id'], indices)
