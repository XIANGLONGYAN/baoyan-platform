import copy
import json

import pytest
from test_mentor_library import delivery

from baoyan.modules.mentor_matching.library.vocabulary import ROOT, load_keywords, report, validate_keywords
from baoyan.modules.mentor_matching.library.terms import contains_term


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
