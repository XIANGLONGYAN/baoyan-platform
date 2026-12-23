"""Build a per-preparation copy. Private annotations never become model evidence."""
from copy import deepcopy
import hashlib

from baoyan.web_sources import official_url
from ..discovery_report import address_reader
from ..provenance import same_page
from .schemas import PersonalInfo, SavedMatch


def identity_changed(row):
    info = row['preferences'].get('personal_info') or {}
    return any(info.get(key) and info[key].strip() != row['target'][key].strip()
               for key in ('name', 'school', 'department'))


def identity_of(row):
    """The teacher a saved version refers to: owner edits override the original target."""
    info = row['preferences'].get('personal_info') or {}
    return tuple((info.get(key) or '').strip() or (row['target'].get(key) or '').strip()
                 for key in ('name', 'school', 'department'))


def legacy_note_key(note):
    return (str(note.get('kind') or ''), str(note.get('text') or ''), str(note.get('source') or ''), str(note.get('period') or ''))


def note_key(note):
    """Prefer the stable note id; legacy notes without one keep their content key."""
    stable = str(note.get('id') or '').strip()
    if stable:
        return ('id', stable)
    return ('legacy', *legacy_note_key(note))


def normalize_note_ids(row):
    """Give legacy notes a stable id derived from their recorded content."""
    info = ((row.get('preferences') or {}).get('personal_info') or {})
    notes = info.get('research_notes')
    if not isinstance(notes, list):
        return row
    seen = {}
    normalized = []
    for note in notes:
        if not isinstance(note, dict):
            normalized.append(note)
            continue
        if not str(note.get('id') or '').strip():
            key = '\x1f'.join(legacy_note_key(note))
            count = seen.get(key, 0)
            seen[key] = count + 1
            note = {**note, 'id': 'legacy-' + hashlib.sha256(f'{key}\x1f{count}'.encode()).hexdigest()[:40]}
        normalized.append(note)
    info['research_notes'] = normalized
    return row


def _note_match_key(note):
    # Period and other editable labels are excluded so editing them keeps the note's identity.
    return (str(note.get('kind') or ''), str(note.get('text') or ''), str(note.get('source') or ''))


def inherit_note_ids(notes, previous):
    """Keep a note's id across edits; new or replaced notes receive a fresh id.

    A submitted id is honoured only when the previous version recorded the same
    kind, text and source under it. Replacing a note's content in place therefore
    starts a new identity instead of returning to the previous teacher.
    """
    from uuid import uuid4
    by_id = {}
    available = {}
    for before in previous or []:
        if not isinstance(before, dict):
            continue
        identifier = str(before.get('id') or '').strip()
        if not identifier or identifier in by_id:
            continue
        key = _note_match_key(before)
        by_id[identifier] = key
        available.setdefault(key, []).append(identifier)
    used = set()
    assigned = [None] * len(notes or [])
    entries = list(notes or [])
    # Reserve every still-valid explicit id first so a replaced note cannot
    # claim an id that another unchanged note is about to keep.
    for index, note in enumerate(entries):
        if not isinstance(note, dict):
            continue
        value = str(note.get('id') or '').strip()
        if value and by_id.get(value) == _note_match_key(note) and value not in used:
            assigned[index] = value
            used.add(value)
    for index, note in enumerate(entries):
        if not isinstance(note, dict) or assigned[index]:
            continue
        key = _note_match_key(note)
        value = str(note.get('id') or '').strip()
        if value:
            # A note whose content changed in place is a new identity, never
            # a chance to borrow another old note's id.
            value = str(uuid4())
        else:
            candidates = [identifier for identifier in available.get(key, []) if identifier not in used]
            value = candidates[0] if candidates else str(uuid4())
        assigned[index] = value
        used.add(value)
    result = []
    for index, note in enumerate(entries):
        result.append(note if not isinstance(note, dict) else {**note, 'id': assigned[index]})
    return result


def owned_notes(versions):
    """Each saved note belongs to the identity it was first recorded under, even after renames."""
    owners = {}
    for row in sorted(versions, key=lambda r: r['revision']):
        identity = identity_of(row)
        for note in (row['preferences'].get('personal_info') or {}).get('research_notes') or []:
            if isinstance(note, dict):
                owners.setdefault(note_key(note), identity)
    return owners


def homepage_owner(versions):
    """The identity under which the current personal homepage page was first seen."""
    seen = []
    current = ''
    for row in sorted(versions, key=lambda r: r['revision']):
        identity = identity_of(row)
        info = row['preferences'].get('personal_info') or {}
        for value in (row.get('homepage') or '', info.get('homepage') or ''):
            value = str(value or '').strip()
            if value:
                seen.append((value, identity))
        current = str(info.get('homepage') or '').strip()
    if not current:
        return None
    # Compare with the same URL rules as reading: a fragment or trailing slash
    # is the same page and belongs to whoever saved it first.
    for value, identity in seen:
        if same_page(value, current):
            return identity
    return None


IDENTITY_FIELDS = ('name', 'school', 'department')
ISOLATED_FIELDS = tuple(field for field in PersonalInfo.model_fields
                        if field not in (*IDENTITY_FIELDS, 'homepage', 'research_notes'))


def _field_value(value):
    if value is None or value == '' or (isinstance(value, (dict, list)) and not value):
        return ''
    if isinstance(value, (dict, list)):
        import json
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return str(value).strip()


def field_owner(versions, field, value):
    """Identity under which a non-empty personal field value was first recorded."""
    key = _field_value(value)
    if not key:
        return None
    for row in sorted(versions, key=lambda r: r['revision']):
        info = row['preferences'].get('personal_info') or {}
        if _field_value(info.get(field)) == key:
            return identity_of(row)
    return None


def matches(row):
    if row.get('matches'):
        return row['matches']
    if not row.get('discovery_id'):
        return []
    match = SavedMatch.model_validate({k: row[k] for k in SavedMatch.model_fields if k in row})
    match.profile_facts = [f for f in match.profile_facts if f.id in match.target.profile_fact_ids]
    return [match.model_dump(mode='json')]


def for_outreach(row, profile_revision, *, networks=None, owner=None, versions=None):
    info = PersonalInfo.model_validate(row['preferences'].get('personal_info') or {})
    target = deepcopy(row['target'])
    sources = deepcopy(row['sources'])
    changed_identity = identity_changed(row)
    if changed_identity:
        # Never attribute a previous person's quotes or email to an edited identity.
        for key in ('name', 'school', 'department'):
            target[key] = getattr(info, key) or target[key]
        target.update(identity_evidence=[], research_evidence=[], official_profile=None, email=None,
                      unknowns=['已修改导师身份，请重新核实研究资料。'])
        sources = []
        info = PersonalInfo()
    elif versions:
        # A round trip back to the original name must not revive the other teacher's notes or homepage.
        current = identity_of(row)
        owners = owned_notes(versions)
        info.research_notes = [note for note in info.research_notes
                               if owners.get(note_key(note.model_dump()), current) == current]
        if info.homepage and homepage_owner(versions) != current:
            info.homepage = ''
        # Email, research interests and personal match notes follow the same rule:
        # values first entered under another teacher never return after a rename round trip.
        defaults = PersonalInfo().model_dump()
        resets = {}
        for field in ISOLATED_FIELDS:
            value_owner = field_owner(versions, field, getattr(info, field))
            if value_owner is not None and value_owner != current:
                resets[field] = defaults[field]
        if resets:
            info = info.model_copy(update=resets)
    if info.homepage:
        target['official_profile'] = official_url(info.homepage)
    if not changed_identity and not target.get('official_profile'):
        target['official_profile'] = official_url(row.get('homepage') or '') or None
    if changed_identity or row.get('profile_revision') != profile_revision:
        target.update(fit_reason='', preparation='', profile_fact_ids=[])
    reports = [] if changed_identity else deepcopy(matches(row))
    for report in reports:
        for key in ('identity_evidence','research_evidence'):
            for quote in report['target'][key]:
                quote['source_id'] = 'D' + quote['source_id']
    snapshot = {
        'revision': row['revision'],
        'matches': reports,
        'identity_changed': bool(changed_identity),
        'my_reason': '' if info.match_explanation in (row['target']['fit_reason'], address_reader(row['target']['fit_reason'])) else info.match_explanation,
        'research': info.research,
        'notes': [note.model_dump() for note in info.research_notes if note.kind in ('paper', 'project')],
        'contact_email': info.email,
    }
    if networks and owner and not changed_identity:
        identity = {k: str(getattr(info, k) or target.get(k) or '')
                    for k in ('name', 'school', 'department', 'orcid', 'representative_doi')}
        identity['homepage'] = target.get('official_profile') or ''
        for job in networks.listing(owner, row['id']):
            result = job['result']
            if (job['status'] in ('succeeded', 'partial') and job['target'] == identity
                    and result.get('identity') and result.get('papers')):
                snapshot['_network'] = (result['identity'], result['papers'], job['updated_at'])
                break
    return target, sources, snapshot
