"""Resolve server-owned discovery candidates for information search."""
from uuid import UUID

from baoyan.modules.mentor_matching.candidate_identity import candidate_slot
from baoyan.modules.mentor_matching.discovery import DiscoveryStore


class ScopeError(ValueError):
    pass


def resolve_scope(discoveries: DiscoveryStore, owner: str, discovery_id, candidate_indices):
    if discovery_id is None and candidate_indices is None:
        return []
    if not owner or not discovery_id or not candidate_indices:
        raise ScopeError('DISCOVERY_SCOPE_INVALID')
    try:
        report_id = UUID(str(discovery_id))
    except ValueError as error:
        raise ScopeError('DISCOVERY_SCOPE_INVALID') from error
    job = discoveries.get(report_id, owner)
    if not job:
        raise ScopeError('DISCOVERY_SCOPE_NOT_FOUND')
    if job['status'] not in ('succeeded', 'partial') or job['stage'] != 'complete':
        raise ScopeError('DISCOVERY_SCOPE_NOT_COMPLETE')
    result = job['result']
    candidates = result['candidates']
    source_ids = {source['id'] for source in result['sources']}
    selected = []
    seen = set()
    slots = [candidate_slot(candidate, position) for position, candidate in enumerate(candidates)]
    for index in candidate_indices:
        if type(index) is not int or index not in slots:
            raise ScopeError('DISCOVERY_SCOPE_INVALID')
        if index in seen:
            continue
        candidate = candidates[slots.index(index)]
        facts = {key: candidate[key] for key in ('name', 'school', 'department')}
        evidence = candidate['identity_evidence']
        if not facts['name'].strip() or not facts['school'].strip() or not any(
            quote['source_id'] in source_ids and quote['quote'].strip() for quote in evidence
        ):
            raise ScopeError('DISCOVERY_SCOPE_INVALID')
        selected.append(facts)
        seen.add(index)
    return selected
