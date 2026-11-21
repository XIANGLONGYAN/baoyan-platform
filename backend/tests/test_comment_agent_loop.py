import importlib.util
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location(
    "comment_loop", Path(__file__).parents[1] / "examples" / "comment_agent_loop.py"
)
loop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loop)


def test_ten_comment_cap_counts_nested_replies_in_order():
    rows = loop.select_comments([
        {"content": "parent", "subComments": [{"content": str(i)} for i in range(15)]},
        {"content": "next"},
    ])
    assert len(rows) == 10
    assert rows[0]["texts"] == ["parent"]
    assert rows[-1]["texts"] == ["8"]
    assert rows[-1]["parent_context"] == "parent"


def test_quotes_cannot_be_invented_to_promote_student():
    rows = [{"id": 0, "texts": ["good teacher"]}]
    result = {"items": [{"id": 0, "label": "student", "quote": "I was their student",
                         "firsthand_quote": "my supervisor", "target_basis": "claimed"}]}
    out = loop.audit(result, rows)
    assert out["items"][0]["label"] == "lead"
    assert out["items"][0]["quote_valid"] is False


def test_model_must_classify_every_read_comment():
    with pytest.raises(ValueError):
        loop.audit({"items": []}, [{"id": 0, "texts": ["comment"]}])


def test_search_verification_error_is_classified(monkeypatch, tmp_path):
    import io
    import urllib.error
    (tmp_path / "token").write_text("synthetic-token")
    monkeypatch.setattr(loop, "PRIVATE", tmp_path)
    body = '{"code":"SEARCH_FAILED","error":"安全验证"}'.encode()
    error = urllib.error.HTTPError("http://local", 500, "error", {}, io.BytesIO(body))
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(loop.urllib.request, "urlopen", fail)
    with pytest.raises(urllib.error.HTTPError) as exc:
        loop.xhs("feeds/search", {"keyword": "学校 导师"})
    assert exc.value.verification_required
    assert exc.value.service_code == "SEARCH_FAILED"


@pytest.fixture
def run_loop(monkeypatch, tmp_path):
    import json
    import sys
    import types
    monkeypatch.setitem(sys.modules, "model_session_config", types.SimpleNamespace(
        prompt_config=lambda: {"provider": "OpenAI", "api_key": "synthetic-key",
                               "model": "test", "base_url": "https://example.test/v1"}))
    output = tmp_path / 'output'
    private = tmp_path / 'private'
    output.mkdir()
    private.mkdir()
    targets = tmp_path / 'targets.json'
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-key')
    monkeypatch.setattr(sys, 'argv', ['loop', '--output-dir', str(output),
        '--private-dir', str(private), '--targets', str(targets),
        '--env-file', str(tmp_path / 'absent.env')])
    calls = []
    def evaluate(threads, body, name, school, config):
        calls.append((school, name))
        return {'items': [{'id': 0, 'label': 'other'}],
                'next_action': 'search', 'query_suffix': 'experience'}, {'total_tokens': 7}
    monkeypatch.setattr(loop, 'evaluate', evaluate)
    def run(rows, report=None):
        targets.write_text(json.dumps(rows), encoding='utf-8')
        for school, name, nid in rows:
            (private / (nid + '-initial10.json')).write_text(json.dumps({'data': {
                'note': {'desc': 'body'}, 'comments': {'list': [{'content': 'comment'}]}}}), encoding='utf-8')
        if report is not None:
            (output / 'comment-agent-loop-status.json').write_text(json.dumps(report), encoding='utf-8')
        loop.main()
        return json.loads((output / 'comment-agent-loop-status.json').read_text(encoding='utf-8'))
    return run, calls


@pytest.mark.parametrize('body', [
    {'code': 'SEARCH_FAILED', 'error': '安全验证'},
    {'code': 'LOGIN_REQUIRED', 'error': 'expired'},
    {'code': 'SEARCH_FAILED', 'error': '未登录'},
    {'code': 'VERIFICATION_REQUIRED', 'error': 'challenge'},
])
def test_http500_pauses_entire_loop(monkeypatch, run_loop, body):
    import io
    import json
    import urllib.error
    run, calls = run_loop
    def request(req, **kwargs):
        if req.full_url.endswith('login/status'):
            return io.BytesIO(b'{"success":true,"data":{"is_logged_in":true}}')
        raise urllib.error.HTTPError(req.full_url, 500, 'error', {},
            io.BytesIO(json.dumps(body, ensure_ascii=False).encode()))
    # Exercise error classification through the actual xhs wrapper.
    monkeypatch.setattr(loop.urllib.request, 'urlopen', request)
    # main selects this private directory before making any requests.
    import sys
    private = Path(sys.argv[sys.argv.index('--private-dir') + 1])
    (private / 'token').write_text('synthetic-token')
    report = run([['school', 'A', 'post'], ['school', 'B', 'post']])
    assert calls == [('school', 'A')]
    assert report['targets'][0]['status'] == 'paused'
    assert len(report['targets']) == 1


def test_same_post_is_evaluated_for_each_school_and_mentor(monkeypatch, run_loop):
    run, calls = run_loop
    monkeypatch.setattr(loop, 'xhs', lambda route, data=None: {
        'data': {'is_logged_in': True} if route == 'login/status' else {'feeds': []}})
    rows = [['school', 'A', 'post'], ['school', 'B', 'post'], ['other-school', 'A', 'post']]
    report = run(rows)
    assert calls == [('school', 'A'), ('school', 'B'), ('other-school', 'A')]
    assert len(report['targets']) == 3
    assert all(row['status'] == 'complete' for row in report['targets'])
    run(rows)
    assert len(calls) == 3


def test_resume_probe_without_repeating_analysis(monkeypatch, run_loop):
    import urllib.error
    run, calls = run_loop
    searches = []
    def request(route, data=None):
        if route == 'login/status':
            return {'data': {'is_logged_in': True}}
        searches.append(data)
        if len(searches) == 1:
            raise urllib.error.HTTPError('http://local', 429, 'limited', {}, None)
        return {'data': {'feeds': []}}
    monkeypatch.setattr(loop, 'xhs', request)
    rows = [['school', 'A', 'post']]
    report = run(rows)
    assert report['targets'][0]['analysis_status'] == 'complete'
    assert report['targets'][0]['query_probe_status'] == 'pending'
    report = run(rows)
    assert report['targets'][0]['status'] == 'complete'
    assert report['targets'][0]['query_probe_status'] == 'complete'
    assert len(calls) == 1
    assert len(searches) == 2
    assert report['total_tokens'] == 7
    run(rows)
    assert len(searches) == 2


@pytest.mark.parametrize('status', ['complete', 'failed'])
def test_legacy_analysis_resumes_missing_probe(monkeypatch, run_loop, status):
    run, calls = run_loop
    searches = []
    def request(route, data=None):
        if route == 'login/status':
            return {'data': {'is_logged_in': True}}
        searches.append(data)
        return {'data': {'feeds': []}}
    monkeypatch.setattr(loop, 'xhs', request)
    report = run([['school', 'A', 'post']], {'policy': 'first10', 'model_usage': [], 'targets': [{
        'school': 'school', 'name': 'A', 'note_id': 'post', 'status': status, 'read_count': 1,
        'evaluation': {'items': [], 'next_action': 'search', 'query_suffix': 'experience'}}]})
    assert calls == []
    assert len(searches) == 1
    assert report['targets'][0]['status'] == 'complete'


def test_completed_probe_restores_candidate_queue(monkeypatch, run_loop):
    run, calls = run_loop
    def request(route, data=None):
        if route == 'login/status':
            return {'data': {'is_logged_in': True}}
        return {'data': {'feeds': []}}
    monkeypatch.setattr(loop, 'xhs', request)
    import json
    import sys
    private = Path(sys.argv[sys.argv.index('--private-dir') + 1])
    (private / 'candidate-initial10.json').write_text(json.dumps({'data': {
        'note': {'desc': 'body'}, 'comments': {'list': [{'content': 'comment'}]}}}), encoding='utf-8')
    # A legacy successful search must enqueue its candidates again on restart.
    report = run([['school', 'A', 'post']], {
        'policy': 'first10', 'model_usage': [], 'targets': [{
            'school': 'school', 'name': 'A', 'note_id': 'post', 'status': 'complete',
            'read_count': 1, 'evaluation': {'items': [], 'next_action': 'search', 'query_suffix': 'experience'},
            'query_probe': {'results': [{'id': 'candidate', 'title': 'A experience'}]}}]})
    assert calls == [('school', 'A')]
    assert len(report['targets']) == 2
    assert all(row['status'] == 'complete' for row in report['targets'])


@pytest.mark.parametrize(("items", "error"), [
    ([], "Incomplete model labels"),
    (None, "Invalid model items: expected a list"),
    ([None], "Invalid model item: expected an object"),
    ([{'id': [0], 'label': 'other'}], "Invalid model item id: expected an integer"),
    ([{'id': 0, 'label': ['other']}], "Invalid model label"),
    ([{'id': 0, 'label': 'other', 'quote': ['text']}], "Invalid model item quote: expected text"),
    ([{'id': 0, 'label': 'other', 'firsthand_quote': ['text']}], "Invalid model item firsthand_quote: expected text"),
])
def test_incomplete_analysis_retries_and_preserves_failed_result(monkeypatch, run_loop, items, error):
    import copy
    run, calls = run_loop
    incomplete = {'items': items, 'next_action': 'stop'}
    complete = {'items': [{'id': 0, 'label': 'other'}], 'next_action': 'stop'}
    results = iter([incomplete, complete])
    def evaluate(*args):
        calls.append('model')
        return copy.deepcopy(next(results)), {'total_tokens': 7}
    monkeypatch.setattr(loop, 'evaluate', evaluate)
    monkeypatch.setattr(loop, 'xhs', lambda route, data=None: {
        'data': {'is_logged_in': True} if route == 'login/status' else {'feeds': []}})
    rows = [['school', 'A', 'post']]
    failed = run(rows)
    assert failed['targets'][0]['error_detail'] == error
    assert failed['total_tokens'] == 7
    recovered = run(rows)
    row = recovered['targets'][0]
    assert row['status'] == 'complete'
    assert row['analysis_status'] == 'complete'
    assert row['failed_evaluations'][0]['result'] == incomplete
    assert row['failed_evaluations'][0]['error'] == error
    assert recovered['total_tokens'] == 14
    assert len(recovered['model_usage']) == 2
    assert len(calls) == 2
    run(rows)
    assert len(calls) == 2


@pytest.mark.parametrize('valid', [True, False])
def test_resume_legacy_raw_evaluation_validates_before_reuse(monkeypatch, run_loop, valid):
    run, calls = run_loop
    monkeypatch.setattr(loop, 'xhs', lambda route, data=None: {
        'data': {'is_logged_in': True} if route == 'login/status' else {'feeds': []}})
    raw = {'items': [{'id': 0, 'label': 'other'}] if valid else [], 'next_action': 'stop'}
    report = run([['school', 'A', 'post']], {
        'policy': 'first10', 'model_usage': [{'usage': {'total_tokens': 7}}],
        'targets': [{'school': 'school', 'name': 'A', 'note_id': 'post',
            'status': 'failed', 'analysis_status': 'pending', 'raw_evaluation': raw}]})
    row = report['targets'][0]
    assert row['status'] == 'complete'
    assert len(calls) == (0 if valid else 1)
    assert report['total_tokens'] == (7 if valid else 14)
    if not valid:
        assert row['failed_evaluations'][0]['result'] == raw


@pytest.mark.parametrize(('action', 'suffix', 'error'), [
    ('search', ['experience'], 'Invalid model query_suffix: expected non-empty text for search'),
    ('search', '   ', 'Invalid model query_suffix: expected non-empty text for search'),
    ('search', None, 'Invalid model query_suffix: expected non-empty text for search'),
    (['search'], 'experience', 'Invalid model next_action: expected stop or search'),
    ('continue', 'experience', 'Invalid model next_action: expected stop or search'),
])
def test_invalid_search_decision_recovers(monkeypatch, run_loop, action, suffix, error):
    run, calls = run_loop
    items = [{'id': 0, 'label': 'other'}]
    invalid = {'items': items, 'next_action': action, 'query_suffix': suffix}
    valid = {'items': items, 'next_action': 'search', 'query_suffix': '  experience  '}
    results = iter([invalid, valid])
    searches = []

    def evaluate(*args):
        calls.append('model')
        return next(results), {'total_tokens': 7}

    def request(route, data=None):
        if route == 'login/status':
            return {'data': {'is_logged_in': True}}
        assert route == 'feeds/search'
        searches.append(data['keyword'])
        return {'data': {'feeds': []}}

    monkeypatch.setattr(loop, 'evaluate', evaluate)
    monkeypatch.setattr(loop, 'xhs', request)
    rows = [['school', 'A', 'post']]

    failed = run(rows)
    row = failed['targets'][0]
    assert row['analysis_status'] == 'pending'
    assert row['error_detail'] == error
    assert failed['total_tokens'] == 7
    assert searches == []

    recovered = run(rows)
    row = recovered['targets'][0]
    assert row['status'] == row['analysis_status'] == row['query_probe_status'] == 'complete'
    assert row['failed_evaluations'] == [{'result': invalid, 'error': error}]
    assert recovered['total_tokens'] == 14
    run(rows)
    assert len(calls) == 2
    assert searches == ['school A experience']


@pytest.mark.parametrize(('probe_status', 'include_raw'), [
    ('pending', True),
    ('skipped', True),
    (None, False),
])
def test_resume_previously_completed_analysis_with_invalid_search(
    monkeypatch, run_loop, probe_status, include_raw
):
    run, calls = run_loop
    searches = []

    def request(route, data=None):
        if route == 'login/status':
            return {'data': {'is_logged_in': True}}
        assert route == 'feeds/search'
        searches.append(data['keyword'])
        return {'data': {'feeds': []}}

    monkeypatch.setattr(loop, 'xhs', request)
    rows = [['school', 'A', 'post']]
    raw = {'items': [{'id': 0, 'label': 'other'}],
           'next_action': 'search', 'query_suffix': ['experience'] if probe_status != 'skipped' else []}
    audited = {**raw, 'items': [{**raw['items'][0], 'quote_valid': True}]}
    row = {'school': 'school', 'name': 'A', 'note_id': 'post', 'status': 'failed',
           'analysis_status': 'complete', 'evaluation': audited}
    if probe_status is not None:
        row['query_probe_status'] = probe_status
    if include_raw:
        row['raw_evaluation'] = raw

    recovered = run(rows, {
        'policy': 'first10', 'model_usage': [{'usage': {'total_tokens': 7}}], 'targets': [row]})
    row = recovered['targets'][0]
    assert row['status'] == row['analysis_status'] == row['query_probe_status'] == 'complete'
    assert row['failed_evaluations'][0]['result'] == (raw if include_raw else audited)
    assert recovered['total_tokens'] == 14
    run(rows)
    assert len(calls) == 1
    assert searches == ['school A experience']


def judgment_record(label, *, school='school', target='A', note_id='post'):
    return {'school': school, 'target': target, 'note_id': note_id,
            'judgment': {'id': 0, 'label': label, 'quote_valid': True},
            'review_status': 'model_quote_audited_identity_unverified'}


@pytest.mark.parametrize('already_recovered', [False, True])
def test_resume_leaves_one_current_judgment(monkeypatch, run_loop, tmp_path, already_recovered):
    import json
    run, calls = run_loop
    searches = []

    def request(route, data=None):
        if route == 'login/status':
            return {'data': {'is_logged_in': True}}
        searches.append(data['keyword'])
        return {'data': {'feeds': []}}

    monkeypatch.setattr(loop, 'xhs', request)
    rows = [['school', 'A', 'post']]
    old = judgment_record('lead')
    current = judgment_record('other')
    unrelated = [
        judgment_record('lead', target='B'),
        judgment_record('lead', school='other-school'),
        judgment_record('lead', note_id='other-post'),
    ]
    dest = tmp_path / 'private' / 'comment-judgments.jsonl'

    # On disk, pre-fix versions could already have written either one stale row or both rows.
    prior = [old, *unrelated] + ([current] if already_recovered else [])
    dest.write_text(''.join(json.dumps(item) + '\n' for item in prior), encoding='utf-8')
    raw = {
        'items': [{'id': 0, 'label': 'other' if already_recovered else 'lead'}],
        'next_action': 'search',
        'query_suffix': 'experience' if already_recovered else ['experience'],
    }
    audited = {**raw, 'items': [(current if already_recovered else old)['judgment']]}
    row = {'school': 'school', 'name': 'A', 'note_id': 'post',
           'status': 'complete' if already_recovered else 'failed', 'analysis_status': 'complete',
           'query_probe_status': 'complete' if already_recovered else 'pending',
           'raw_evaluation': raw, 'evaluation': audited}
    recovered = run(rows, {'policy': 'first10', 'targets': [row], 'model_usage': [
        {'usage': {'total_tokens': 7}} for _ in range(2 if already_recovered else 1)
    ]})
    assert recovered['targets'][0]['status'] == 'complete'
    assert recovered['total_tokens'] == 14
    if not already_recovered:
        assert recovered['targets'][0]['failed_evaluations'][0]['result'] == raw
    records = [json.loads(line) for line in dest.read_text(encoding='utf-8').splitlines()]
    assert records == [*unrelated, current]
    original = dest.read_bytes()
    run(rows)
    assert dest.read_bytes() == original
    assert len(calls) == (0 if already_recovered else 1)
    assert searches == ([] if already_recovered else ['school A experience'])


def test_resume_after_judgment_file_replace_fails(monkeypatch, run_loop, tmp_path):
    import json

    run, calls = run_loop
    monkeypatch.setattr(loop, 'xhs', lambda route, data=None: {
        'data': {'is_logged_in': True} if route == 'login/status' else {'feeds': []}})
    dest = tmp_path / 'private' / 'comment-judgments.jsonl'
    prior = json.dumps(judgment_record('lead')) + '\n'
    dest.write_text(prior, encoding='utf-8')
    replace = Path.replace

    def fail_judgment_replace(path, target):
        if target == dest:
            raise OSError('synthetic judgment write interruption')
        return replace(path, target)

    rows = [['school', 'A', 'post']]
    with monkeypatch.context() as failure:
        failure.setattr(Path, 'replace', fail_judgment_replace)
        failed = run(rows)
    assert failed['targets'][0]['analysis_status'] == 'pending'
    assert failed['targets'][0]['error'] == 'OSError'
    assert dest.read_text(encoding='utf-8') == prior

    recovered = run(rows)
    assert recovered['targets'][0]['status'] == 'complete'
    assert recovered['total_tokens'] == 7
    assert [json.loads(line) for line in dest.read_text(encoding='utf-8').splitlines()] == [
        judgment_record('other')]
    run(rows)
    assert len(calls) == 1


@pytest.mark.parametrize("first_target", [None, "A"])
def test_shared_judgments_serialize_processes(tmp_path, first_target):
    import json
    import subprocess
    import sys

    dest = tmp_path / "comment-judgments.jsonl"
    old = judgment_record("lead")
    dest.write_text((json.dumps(old) + "\n") * 2, encoding="utf-8")
    script = """
import runpy, sys
from pathlib import Path
save = runpy.run_path(sys.argv[1])['save_judgments']
path = Path(sys.argv[2])
target = sys.argv[3]
read = Path.read_text
def controlled_read(self, **kwargs):
    data = read(self, **kwargs)
    if self == path:
        print('read', flush=True)
        input()
    return data
if sys.argv[4] == 'pause':
    Path.read_text = controlled_read
print('ready', flush=True)
if target == '-':
    save(path)
else:
    save(path, ('school', target, 'post'), [{'id': 0, 'label': 'other'}])
"""
    command = [sys.executable, "-c", script, loop.__file__, str(dest)]
    with subprocess.Popen(command + [first_target or "-", "pause"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as first:
        try:
            assert first.stdout.readline().strip() == "ready"
            assert first.stdout.readline().strip() == "read"
            with subprocess.Popen(command + ["B", "run"], stdout=subprocess.PIPE, text=True) as second:
                try:
                    assert second.stdout.readline().strip() == "ready"
                    with pytest.raises(subprocess.TimeoutExpired):
                        second.wait(timeout=0.5)
                finally:
                    first.communicate("\n", timeout=10)
                    second.wait(timeout=10)
                assert first.returncode == second.returncode == 0
        finally:
            first.kill()
    records = [json.loads(line) for line in dest.read_text(encoding="utf-8").splitlines()]
    assert [(row["target"], row["judgment"]["label"]) for row in records] == [
        ("A", "other" if first_target else "lead"), ("B", "other")]
