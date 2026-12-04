"""Pinned discipline vocabulary. Hierarchies are never expanded into synonyms.

The official taxonomy is a complete snapshot of the 2022 edition. Project-curated
research terms and translations are an extensible baseline, not official names.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import unicodedata


ROOT = Path(__file__).parent
VERSION = 'discipline-vocabulary-20261204-v2'


def questionnaire_catalog():
    return json.loads((ROOT / 'questionnaire-directions.json').read_text(encoding='utf-8'))


def add_questionnaire_terms(result, nodes):
    """Merge exact names/curated variants, preserving IDs and each catalog origin."""
    catalog = questionnaire_catalog()
    by_name = {normalized(name): item for item in result
               for name in [item['canonical_name'], *item['aliases']]}
    merges = catalog['merges']
    for field in catalog['fields']:
        codes = field['discipline_codes']
        if not codes or any(code not in nodes or nodes[code]['kind'] == 'discipline_group' for code in codes):
            raise ValueError(f"Invalid questionnaire discipline mapping: {field['id']}")
        for source, names in [('questionnaire-primary', [field['name'], *field['topics']]),
                              ('questionnaire-supplementary', [field['name'], *field['supplementary_topics']])]:
            for name in names:
                canonical_name = merges.get(name, name)
                item = by_name.get(normalized(canonical_name))
                if item is None:
                    item = dict(keyword_id='topic-' + hashlib.sha256(canonical_name.encode()).hexdigest()[:16],
                                canonical_name=canonical_name, category='问卷领域或研究方向', aliases=[],
                                discipline_codes=[], kind='research_concept', source_ids=[],
                                review_status='project_curated', broader_ids=[], related_ids=[])
                    result.append(item)
                    by_name[normalized(canonical_name)] = item
                if normalized(name) != normalized(item['canonical_name']) and name not in item['aliases']:
                    item['aliases'].append(name)
                by_name[normalized(name)] = item
                for code in codes:
                    if code not in item['discipline_codes']:
                        item['discipline_codes'].append(code)
                if source not in item['source_ids']:
                    item['source_ids'].append(source)
                if field['id'] not in item.setdefault('questionnaire_field_ids', []):
                    item['questionnaire_field_ids'].append(field['id'])


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def load_keywords():
    taxonomy = json.loads((ROOT / 'discipline-taxonomy.json').read_text(encoding='utf-8'))
    nodes = {n['code']: n for n in taxonomy['nodes']}
    result = json.loads((ROOT / 'research-keywords.json').read_text(encoding='utf-8'))
    # Preserve the original 14 IDs and aliases for existing consumers and snapshots.
    legacy_codes = {'mof': '0805', 'cof': '0805', 'porous-materials': '0805',
                    'machine-learning': '0812', 'nlp': '0812', 'computer-vision': '0812',
                    'reinforcement-learning': '0812', 'deep-learning': '0812',
                    'catalysis': '0703', 'electrocatalysis': '0703', 'photocatalysis': '0703',
                    'bayesian-optimization': '0714', 'blackbox-optimization': '0701', 'drug-delivery': '1007'}
    for item in result:
        item.update(discipline_codes=[legacy_codes[item['keyword_id']]], kind='research_concept',
                    source_ids=['project-curation'], review_status='project_curated',
                    broader_ids=[], related_ids=[])
    by_name = {normalized(item['canonical_name']): item for item in result}
    for node in taxonomy['nodes']:
        # Groups are navigation only: "工学" does not imply any specific research fit.
        if node['kind'] == 'discipline_group':
            continue
        name = normalized(node['name'])
        if name in by_name:
            by_name[name]['discipline_codes'].append(node['code'])
            continue
        item = dict(keyword_id='discipline-' + node['code'], canonical_name=node['name'],
                    category='学科分类', aliases=[], discipline_codes=[node['code']],
                    kind='discipline', source_ids=['moe-graduate-2022'], review_status='source_transcribed',
                    broader_ids=[], related_ids=[])
        result.append(item)
        by_name[name] = item
    for line in (ROOT / 'research-terms.tsv').read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('#'):
            continue
        code, name, english = line.split('\t')
        if code not in nodes:
            raise ValueError(f'Unknown discipline code: {code}')
        if normalized(name) in by_name:
            raise ValueError(f'Duplicate curated concept: {name}')
        identifier = 'topic-' + hashlib.sha256(name.encode()).hexdigest()[:16]
        item = dict(keyword_id=identifier, canonical_name=name, category='研究主题或方法',
                    aliases=english.split('|') if english else [], discipline_codes=[code],
                    kind='research_concept', source_ids=['project-curation'], review_status='project_curated',
                    broader_ids=[], related_ids=[])
        result.append(item)
        by_name[normalized(name)] = item
    add_questionnaire_terms(result, nodes)
    # Explicit subset / association records; not alias equivalence, never auto-expanded.
    relations = {'全氟辛酸': ('全氟和多氟烷基物质', 'broader_ids'),
                 '全氟辛烷磺酸': ('全氟和多氟烷基物质', 'broader_ids'),
                 'UiO-66': ('金属有机框架', 'broader_ids'),
                 '电催化': ('催化', 'broader_ids'), '光催化': ('催化', 'broader_ids'),
                 '吸附': ('金属有机框架', 'related_ids')}
    for name, (target, relation) in relations.items():
        by_name[normalized(name)][relation].append(by_name[normalized(target)]['keyword_id'])
    validate_keywords(result)
    return result


def validate_keywords(items):
    ids, names, aliases = set(), set(), {}
    for item in items:
        identifier = item['keyword_id']
        name = normalized(item['canonical_name'])
        if not identifier or not name or identifier in ids or name in names:
            raise ValueError('Empty or duplicate vocabulary identity')
        ids.add(identifier)
        names.add(name)
        for alias in [item['canonical_name'], *item['aliases']]:
            alias = normalized(alias)
            if not alias:
                raise ValueError('Empty vocabulary alias')
            if alias in aliases and aliases[alias] != identifier:
                raise ValueError(f'Ambiguous alias: {alias}')
            aliases[alias] = identifier
    for item in items:
        for target in item.get('broader_ids', []) + item.get('related_ids', []):
            if target not in ids or target == item['keyword_id']:
                raise ValueError('Invalid vocabulary relation')


def report():
    items = load_keywords()
    taxonomy = json.loads((ROOT / 'discipline-taxonomy.json').read_text(encoding='utf-8'))
    return dict(version=VERSION, concepts=len(items),
                aliases=sum(len(i['aliases']) for i in items),
                taxonomy_counts=dict(Counter(n['kind'] for n in taxonomy['nodes'])),
                research_concepts=sum(i['kind'] == 'research_concept' for i in items),
                review_status=dict(Counter(i['review_status'] for i in items)),
                questionnaire_fields=len(questionnaire_catalog()['fields']),
                questionnaire_concepts=sum(bool(i.get('questionnaire_field_ids')) for i in items),
                source_url=taxonomy['source_url'])


if __name__ == '__main__':
    print(json.dumps(report(), ensure_ascii=False, indent=2))
