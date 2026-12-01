"""Deployable upstream patch must fail closed on a different revision or edits."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import pytest


def helper():
    path = Path(__file__).resolve().parents[2] / 'scripts/apply_werss_rate_limit_patch.py'
    spec = importlib.util.spec_from_file_location('werss_patch', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_patch_applies_once_and_preserves_other_source(tmp_path, monkeypatch):
    patch = helper()
    source = 'before\n' + patch.START + '                    time.sleep(60)\n' + patch.END + '                    pass\nafter\n'
    file = tmp_path / 'core/wx/model/web.py'
    file.parent.mkdir(parents=True)
    file.write_text(source,encoding='utf-8')
    def git(args, **kwargs):
        return SimpleNamespace(stdout=patch.UPSTREAM_COMMIT if 'rev-parse' in args else source)
    monkeypatch.setattr(patch.subprocess,'run',git)
    assert patch.apply(tmp_path)
    assert patch.REPLACEMENT in file.read_text(encoding='utf-8')
    assert file.read_text(encoding='utf-8').endswith('                    pass\nafter\n')
    assert patch.apply(tmp_path) is False
    # Already containing the replacement does not authorize unrelated edits.
    patched = file.read_text(encoding='utf-8')
    file.write_text(patched + '# extra local edit after patch\n', encoding='utf-8')
    with pytest.raises(ValueError, match='other local edits'):
        patch.apply(tmp_path)
    assert file.read_text(encoding='utf-8') == patched + '# extra local edit after patch\n'
    file.write_text(source + '# extra local edit\n',encoding='utf-8')
    with pytest.raises(ValueError, match='other local edits'):
        patch.apply(tmp_path)
    monkeypatch.setattr(patch.subprocess,'run',lambda *a,**kw: SimpleNamespace(stdout='different-commit'))
    with pytest.raises(ValueError, match='Unsupported'):
        patch.apply(tmp_path)
