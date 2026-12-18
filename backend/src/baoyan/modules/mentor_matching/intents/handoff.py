"""Build a per-preparation copy. Private annotations never become model evidence."""
from copy import deepcopy

from baoyan.web_sources import official_url
from ..discovery_report import address_reader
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


def note_key(note):
    return (str(note.get('kind') or ''), str(note.get('text') or ''), str(note.get('source') or ''), str(note.get('period') or ''))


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
    """The identity under which the current personal homepage value was first seen."""
    owners = {}
    current = ''
    for row in sorted(versions, key=lambda r: r['revision']):
        identity = identity_of(row)
        info = row['preferences'].get('personal_info') or {}
        for value in (row.get('homepage') or '', info.get('homepage') or ''):
            value = str(value or '').strip()
            if value:
                owners.setdefault(value, identity)
        current = str(info.get('homepage') or '').strip()
    return owners.get(current) if current else None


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
        identity = {k: target.get(k) or '' for k in ('name', 'school', 'department')}
        identity['homepage'] = target.get('official_profile') or ''
        for job in networks.listing(owner, row['id']):
            result = job['result']
            if (job['status'] in ('succeeded', 'partial') and job['target'] == identity
                    and result.get('identity') and result.get('papers')):
                snapshot['_network'] = (result['identity'], result['papers'], job['updated_at'])
                break
    return target, sources, snapshot
