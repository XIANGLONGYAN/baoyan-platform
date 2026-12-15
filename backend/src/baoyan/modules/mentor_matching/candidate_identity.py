"""Keep report positions separate from persisted discovery candidate IDs."""

import unicodedata

from .provenance import personal_homepage, same_page


def normalized(value):
    return ''.join(unicodedata.normalize('NFKC', value or '').split()).casefold()


def excerpt(q):
    return q['source_id'], ''.join(q['quote'].split())


def same_teacher(a, b):
    if any(not normalized(a.get(k)) or normalized(a[k]) != normalized(b.get(k))
           for k in ('name', 'school')):
        return False
    emails = [normalized(c.get('email')) for c in (a, b)]
    pages = [c.get('official_profile') for c in (a, b)]
    if all(emails) and emails[0] != emails[1]:
        return False
    if all(pages):
        return same_page(*pages)
    if normalized(a.get('department')) != normalized(b.get('department')):
        return False
    if all(emails):
        return True
    # A shared page alone might be a whole department's directory.
    left, right = ({excerpt(q) for q in c['identity_evidence'] if q['quote'].strip()}
                   for c in (a, b))
    return bool(left and left == right)


def combine(first, other):
    merged = dict(first)
    for key in ('official_profile', 'email', 'fit_reason', 'preparation'):
        if not merged.get(key) and other.get(key):
            merged[key] = other[key]
    for key in ('profile_fact_ids', 'unknowns'):
        merged[key] = list(dict.fromkeys([*first.get(key, ()), *other.get(key, ())]))
    for key in ('identity_evidence', 'research_evidence'):
        quotes = {}
        for q in [*first.get(key, ()), *other.get(key, ())]:
            quotes.setdefault(excerpt(q), q)
        merged[key] = list(quotes.values())
    return merged


def group_candidates(rows, sources):
    people, groups = [], []
    for index, original in enumerate(rows):
        row = dict(original, official_profile=personal_homepage(original, sources) or None)
        matches = [i for i, person in enumerate(people) if same_teacher(person, row)]
        if len(matches) == 1:
            i = matches[0]
            people[i] = combine(people[i], row)
            groups[i].append(index)
        else:
            people.append(row)
            groups.append([index])
    return people, groups


def saved_candidate(result, index):
    """Old bookmarks and saved selections still refer to the original position."""
    people, groups = group_candidates(result['candidates'], result.get('sources', ()))
    return next(person for person, ids in zip(people, groups) if index in ids)


def report_view(result):
    people, groups = group_candidates(result['candidates'], result.get('sources', ()))
    if len(people) != len(result['candidates']):
        result['candidate_groups'] = groups
        positions = {old: new for new, group in enumerate(groups) for old in group}
        order = result.get('recommended_order') or []
        valid = sorted(order) == list(range(len(positions)))
        result['recommended_order'] = list(dict.fromkeys(positions[i] for i in order)) if valid else []
        sequence = '按推荐顺序展示' if valid else '按审核顺序展示'
        result['summary'] = f'已核实{len(people)}位不同的导师，以下{sequence}。'
    result['candidates'] = people
