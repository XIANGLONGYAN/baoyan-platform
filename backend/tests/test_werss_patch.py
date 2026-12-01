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
    source = patch.NETWORK_HANDLERS + 'before\n' + patch.START + '                    time.sleep(60)\n' + patch.END + '                    pass\nafter\n'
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
    # Upgrade only the exact previous rate-limit-only patch.
    original_rate_only = source[:source.index(patch.START)] + patch.REPLACEMENT + source[source.index(patch.END):]
    file.write_text(original_rate_only,encoding='utf-8')
    assert patch.apply(tmp_path)
    assert patch.NETWORK_REPLACEMENT in file.read_text(encoding='utf-8')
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


@pytest.mark.parametrize('error_name,expected_message', [
    ('Timeout', 'WeRSS upstream request timeout'),
    ('RequestException', 'WeRSS upstream network failure'),
])
def test_patched_network_failure_is_not_empty_success(error_name, expected_message):
    class RequestException(Exception):
        pass
    class Timeout(RequestException):
        pass
    requests=SimpleNamespace(exceptions=SimpleNamespace(Timeout=Timeout,RequestException=RequestException))
    patch=helper()
    # Execute the exact replacement handler with a controlled requests exception.
    body='def collect(error):\n    try:\n        if error is not None:\n            raise error\n        return []\n'+''.join(line[8:] for line in patch.NETWORK_REPLACEMENT.splitlines(keepends=True))
    namespace={'requests':requests}
    exec(body,namespace)
    private='private-token-cookie-request-url'
    with pytest.raises(RuntimeError,match=expected_message) as failure:
        namespace['collect'](getattr(requests.exceptions,error_name)(private))
    assert private not in str(failure.value)
    # The same callable can complete normally after the provider recovers.
    assert namespace['collect'](None)==[]
