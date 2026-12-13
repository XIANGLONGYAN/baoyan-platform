"""Behavioral checks for discovered article links and current-turn fallback reuse."""
from uuid import uuid4
import pytest
from baoyan.modules.information_search.workflow_runtime import Workflow, discovered_official_links, explicit_official_links, paragraphs
from baoyan.modules.information_search.workflow_models import TurnRequest
from baoyan.modules.information_search.workflow_fallback import supplement


def test_discovery_skips_login_but_preserves_explicit_urls_and_real_article_paths():
    login = 'https://example.edu.cn/a/SignIn.aspx?next=abc'
    pdf = 'https://docs.example.edu.cn/pub/a.pdf'
    url = 'https://docs.example.edu.cn/b/login-guide.html'
    body = f'下载（{pdf}）：\n{login}\n{url}\nhttps://example.org/not-a-school\nhttps://example.edu.cn/login/'
    assert discovered_official_links([{'body': body}]) == {url, pdf}
    assert explicit_official_links('核对 ' + login) == [login]


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['repeat', 'body', 'title', 'failure', 'another_goal', 'different_url', 'ordinary', 'partial'])
async def test_skip_only_current_turn_exact_duplicate_outcome_notice(tmp_path, mode):
    runtime = Workflow(tmp_path / 'doc.db', None)
    request = TurnRequest(task_id=uuid4(), turn_id=uuid4(), expected_scope_version=0, question='示例大学材料学院推免复试考核内容')
    row, _ = runtime.store.start('viewer', request)
    goal = dict(goal_id='g1', school=dict(value='示例大学'), department=dict(value='材料学院'),
                content=dict(value='推免复试考核内容'))
    text = '学校公布推免复试成绩及双选。'
    url = 'https://aa.example.edu.cn/results.htm'
    title = '材料学院推免复试安排' if mode == 'ordinary' else '材料学院推免复试成绩'
    doc = dict(doc_id='prior', goal_id='g2' if mode == 'another_goal' else 'g1',
               title=title, url=url, body=text, platform='official', retrieval_method='official_reader',
               text_truncated=mode == 'partial', paragraphs=paragraphs(text))
    data = dict(selected_platforms=['official'], assessments=[], cards=[], documents=[doc])
    calls = []
    async def search(owner, query, original_query):
        if '各院系' in query:
            return [dict(url='https://yz.example.edu.cn/entry.htm', title='各院系预推免复试方案',
                         read_text='各学院将公布方案。', read_status='readable', platform='official', retrieval_method='official_reader')]
        return [dict(url=url + ('?revision=2' if mode == 'different_url' else ''),
                     title=title + ('（补充）' if mode == 'title' else ''), read_text=text + ('更新' if mode == 'body' else ''),
                     read_status='readable', platform='official', retrieval_method='official_reader')]
    async def assess(*args):
        calls.append(args[2])
        return []
    runtime.fallback_search = search
    runtime._assess_documents = assess
    assert await supplement(runtime, 'viewer', row, request, {'goals': [goal]}, data, lambda _: None,
                            'SEARCH_MODEL_RESPONSE_INVALID' if mode == 'failure' else None)
    assert bool(calls) == (mode != 'repeat')
    assert len(data['cards']) == 1 and not data['answer_blocks']
    if mode == 'repeat':
        assert data['cards'][0]['doc_id'] == 'prior' and len(data['documents']) == 1
        assert data['school_plan_links'][0]['url'].endswith('/entry.htm')
