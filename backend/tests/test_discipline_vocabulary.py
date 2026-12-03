import copy
import json

import pytest
from test_mentor_library import delivery

from baoyan.modules.mentor_matching.library.vocabulary import ROOT, load_keywords, report, validate_keywords
from baoyan.modules.mentor_matching.library.terms import contains_term


def test_both_questionnaire_catalogs_are_pinned_and_all_labels_resolve():
    import runpy
    from pathlib import Path
    from baoyan.modules.mentor_matching.library.vocabulary import questionnaire_catalog, normalized
    sync = runpy.run_path(str(Path(__file__).parents[2] / 'scripts/mentor_knowledge_base/sync_questionnaire_vocabulary.py'))
    catalog = questionnaire_catalog()
    assert catalog == sync['snapshot']()
    aliases = {normalized(label): item for item in load_keywords()
               for label in [item['canonical_name'], *item['aliases']]}
    assert len(catalog['fields']) == 56
    for field in catalog['fields']:
        for label in [field['name'], *field['topics'], *field['supplementary_topics']]:
            item = aliases[normalized(label)]
            assert field['id'] in item['questionnaire_field_ids']
            assert set(field['discipline_codes']) <= set(item['discipline_codes'])
    assert aliases[normalized('数据库')]['keyword_id'] == aliases[normalized('数据库系统')]['keyword_id']
    assert aliases[normalized('数据库与数据管理')]['keyword_id'] != aliases[normalized('数据库')]['keyword_id']
    assert aliases[normalized('催化与反应工程')]['keyword_id'] != aliases[normalized('催化')]['keyword_id']
    assert aliases[normalized('电化学与储能')]['keyword_id'] != aliases[normalized('电化学工程')]['keyword_id']
    assert aliases[normalized('微观经济')]['keyword_id'] == aliases[normalized('微观经济学')]['keyword_id']


def test_questionnaire_field_prefix_does_not_become_positive_research_evidence():
    from types import SimpleNamespace
    from test_profile_intake import sample
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.mentor_matching.library.recommendations import interest_terms
    raw = sample()
    raw['interests'] = {'clarity': '已有明确想法', 'accepted_topics': [
        '化学工程与技术 / 分离工程', '计算机与软件 / 数据库与数据管理', '哲学 / 伦理学'],
        'custom_topic': '计算机与软件可靠性'}
    _, terms = interest_terms(SimpleNamespace(student_profile=StudentProfile.model_validate(raw), original_profile=None,
                                            basic=None, resume_records=[]))
    assert {term for term, _ in terms} == {'分离工程', '数据库与数据管理', '伦理学', '计算机与软件可靠性'}


def test_new_questionnaire_topic_retrieves_from_rebuilt_library(delivery, tmp_path):
    from types import SimpleNamespace
    from test_profile_intake import sample
    from test_mentor_library import checksum
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.mentor_matching.library.importer import FILES, build, activate, canonical
    from baoyan.modules.mentor_matching.library.repository import Library
    from baoyan.modules.mentor_matching.library.recommendations import rank
    for key in ('mentors', 'details'):
        path = delivery / FILES[key]
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        rows[0]['directions'] = '分离工程与膜过程'
        rows[1]['directions'] = '化学工程与技术领域的燃烧研究'
        path.write_text('\n'.join(canonical(row) for row in rows), encoding='utf-8')
    checksum(delivery)
    root = tmp_path / 'questionnaire-library'
    build(delivery, root, 'new-topics')
    activate(root, 'new-topics')
    raw = sample()
    raw['interests'] = {'clarity': '已有明确想法', 'accepted_topics': ['化学工程与技术 / 分离工程']}
    profile = SimpleNamespace(student_profile=StudentProfile.model_validate(raw), original_profile=None,
                              basic=None, resume_records=[])
    candidates, pending, _, _ = rank(Library(root), 'new-topics', profile,
                                      SimpleNamespace(institutions=[], cities=[], top_k=10))
    assert [row['mentor']['id'] for row in candidates + pending] == ['M1']
    assert '分离工程' in (candidates + pending)[0]['matched_terms']


def test_taxonomy_reproduction_rejects_unpinned_pdf_before_parsing(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    script = Path(__file__).parents[2] / 'scripts/mentor_knowledge_base/build_discipline_taxonomy.py'
    spec = importlib.util.spec_from_file_location('taxonomy_reproduction', script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.SOURCE_SHA256 == json.loads((ROOT / 'discipline-taxonomy.json').read_text('utf-8'))['source_sha256']
    def unexpected_parse(*args):
        pytest.fail('Untrusted PDF must be rejected before parsing')
    monkeypatch.setattr(module, 'PdfReader', unexpected_parse)
    source = tmp_path / 'changed.pdf'
    source.write_bytes(b'%PDF-1.7\nmodified source')
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        module.extract(source)


def test_official_taxonomy_complete_and_parented():
    nodes = json.loads((ROOT / 'discipline-taxonomy.json').read_text(encoding='utf-8'))['nodes']
    codes = {n['code'] for n in nodes}
    assert len(codes) == 198
    assert report()['taxonomy_counts'] == {
        'discipline_group': 14, 'first_level_discipline': 117, 'professional_degree': 67}
    assert all(n['parent_code'] in codes for n in nodes if n['parent_code'])
    assert next(n for n in nodes if n['code'] == '1055')['name'] == '药学'


def test_legacy_ids_preserved_and_cross_discipline_research_coverage():
    items = load_keywords()
    legacy = json.loads((ROOT / 'research-keywords.json').read_text(encoding='utf-8'))
    by_id = {i['keyword_id']: i for i in items}
    for old in legacy:
        assert all(by_id[old['keyword_id']][k] == old[k] for k in old)
    codes = {code[:2] for i in items if i['kind'] == 'research_concept' for code in i['discipline_codes']}
    assert codes == {f'{n:02}' for n in range(1, 15)}


def test_relations_not_synonyms_and_acronym_boundaries():
    names = {i['canonical_name']: i for i in load_keywords()}
    assert names['全氟辛酸']['broader_ids'] == [names['全氟和多氟烷基物质']['keyword_id']]
    assert 'PFAS' not in names['全氟辛酸']['aliases']
    assert '催化' not in names['吸附']['aliases']
    assert not contains_term('thermofunctional', 'MOF')
    assert not contains_term('RAGged', 'RAG')
    assert contains_term('PFOA adsorption', 'PFOA')


@pytest.mark.parametrize('mutation', ['id', 'alias', 'relation', 'empty'])
def test_invalid_dictionary_rejected(mutation):
    items = copy.deepcopy(load_keywords())
    if mutation == 'id':
        items[1]['keyword_id'] = items[0]['keyword_id']
    elif mutation == 'alias':
        items[1]['aliases'].append(items[0]['canonical_name'])
    elif mutation == 'relation':
        items[0]['broader_ids'] = ['nonexistent']
    else:
        items[0]['aliases'].append(' ')
    with pytest.raises(ValueError):
        validate_keywords(items)


def test_build_uses_expanded_dictionary_with_pinned_metadata(delivery, tmp_path):
    from baoyan.modules.mentor_matching.library.importer import build, activate
    from baoyan.modules.mentor_matching.library.repository import Library
    build(delivery, tmp_path / 'library', 'expanded')
    activate(tmp_path / 'library', 'expanded')
    library = Library(tmp_path / 'library')
    assert library.metadata()['vocabulary_release'] == report()['version']
    assert library.query('expanded', 'SELECT count(*) AS n FROM research_keywords')[0]['n'] == len(load_keywords())
    assert library.query('expanded', "SELECT * FROM mentor_keywords WHERE keyword_id='mof'")


def test_coverage_export_does_not_modify_database(delivery, tmp_path):
    import hashlib
    import importlib.util
    from pathlib import Path
    from baoyan.modules.mentor_matching.library.importer import build
    root = tmp_path / 'library'
    build(delivery, root, 'audit')
    database = root / 'versions/audit/mentors.sqlite3'
    before = hashlib.sha256(database.read_bytes()).hexdigest()
    script = Path(__file__).parents[2] / 'scripts/mentor_knowledge_base/audit_vocabulary_coverage.py'
    spec = importlib.util.spec_from_file_location('vocabulary_audit', script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = tmp_path / 'export'
    module.audit(database, output)
    assert hashlib.sha256(database.read_bytes()).hexdigest() == before
    summary = json.loads((output / 'summary.json').read_text(encoding='utf-8'))
    assert summary['mentors'] == 3
    assert summary['research_concept_covered'] == 2
    assert len(json.loads((output / 'vocabulary.json').read_text(encoding='utf-8'))) == len(load_keywords())
