import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest


@pytest.fixture
def graph_build(monkeypatch, tmp_path):
    examples = Path(__file__).parents[1] / 'examples'
    monkeypatch.syspath_prepend(str(examples))
    spec = importlib.util.spec_from_file_location('tested_graph', examples / 'xhs_knowledge_graph.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assets, project = tmp_path / 'assets', tmp_path / 'project'
    assets.mkdir()
    project.mkdir()
    module.atomic_json(project / 'state.json', {'mentors': {}})
    output = assets / '导师知识图谱'
    output.mkdir()
    classification = {'taxonomy': [{'id': 'energy', 'name': '电池研究', 'description': '电池材料'}], 'assignments': []}
    evidence = {'comments': {'list': [
        {'id': 'comment-a', 'content': '甲老师讨论', 'userInfo': {'nickname': '甲用户'}},
        {'id': 'comment-b', 'content': '乙老师讨论', 'userInfo': {'nickname': '乙用户'}}]}}
    for index, (cohort, mentor_id, name) in enumerate([
        ('GPT批量检索', 'a', '甲老师'), ('混合模型批量检索', 'b', '乙老师')]):
        folder = assets / cohort
        batch = folder / 'batch-01'
        (batch / 'evidence').mkdir(parents=True)
        target = {'id': mentor_id, 'name': name, 'school': '学校', 'directions': '电池材料'}
        payload = {'target': target, 'note_id': 'note', 'threads': [
            {'id': index, 'texts': [name + '讨论'], 'parent_context': ''}]}
        case = {'case_id': mentor_id, 'note_id': 'note', 'input': payload}
        (batch / 'cases.jsonl').write_text(json.dumps(case) + '\n', encoding='utf-8')
        module.atomic_json(batch / 'evidence/note.json', evidence)
        module.atomic_json(folder / '实验协议.json', {'targets': [target]})
        module.atomic_json(folder / '运行状态.json', {'status': 'complete', 'batches': {'batch-01': {'status': 'complete'}}})
        module.atomic_json(folder / '展示数据.json', {'posts': [{'key': mentor_id, 'title': '共同帖子',
            'body': '共同正文', 'url': 'https://www.xiaohongshu.com/explore/note',
            'rows': [{'id': index, 'categories': ['导师评价'], 'quote': name + '讨论'}]}]})
        classification['assignments'].append({'mentor_id': mentor_id, 'primary': 'energy', 'secondary': [],
            'basis': '电池材料', 'confidence': 'initial'})
    module.atomic_json(output / '研究方向分类.json', classification)
    module.build(assets, project)
    return output


def test_graph_preserves_comment_ownership_and_native_links(graph_build):
    data = json.loads((graph_build / '图谱数据.json').read_text(encoding='utf-8'))
    assert len(data['mentors']) == 2 and len(data['posts']) == 1
    comments = {row['id']: row for row in data['posts'][0]['comments']}
    assert comments['comment-a']['mentor_ids'] == ['a']
    assert comments['comment-b']['mentor_ids'] == ['b']
    for path in graph_build.rglob('*.md'):
        for target in re.findall(r'\[\[([^\]|]+)', path.read_text(encoding='utf-8')):
            assert (graph_build / (target + '.md')).exists()
    canvas = json.loads((graph_build / '导师方向图谱.canvas').read_text(encoding='utf-8'))
    ids = {node['id'] for node in canvas['nodes']}
    assert len(ids) == len(canvas['nodes'])
    assert all(edge['fromNode'] in ids and edge['toNode'] in ids for edge in canvas['edges'])


def test_graph_navigation_keeps_shared_post_comments_scoped(graph_build):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node is required for the DOM logic smoke test')
    html = (graph_build / '导师知识图谱.html').read_text(encoding='utf-8')
    script = html.split('<script>', 1)[1].split('</script>', 1)[0]
    harness = r'''
const vm = require('node:vm');
const assert = require('node:assert/strict');
const drawingContext = new Proxy({}, {get: (target, key) => target[key] ?? (() => {})});
class Element {
  constructor() { this.children = []; this.events = {}; this.style = {}; this.text = ''; this.clientWidth = 900; this.clientHeight = 700; }
  set textContent(value) { this.text = String(value); this.children = []; }
  get textContent() { return this.text + this.children.map(child => child.textContent).join(''); }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.text = ''; this.children = children; }
  setAttribute(key, value) { this[key] = value; }
  addEventListener(key, callback) { this.events[key] = callback; }
  getContext() { return drawingContext; }
}
const elements = Object.fromEntries(['canvas','graph','detail','tooltip','groups','search','scope','fit','zoom-in','zoom-out'].map(id => [id,new Element()]));
const sandbox = { document: { getElementById: id => elements[id], createElement: () => new Element() },
  window: {devicePixelRatio: 1}, ResizeObserver: class {constructor(callback) { this.callback = callback; } observe() {this.callback();}} };
vm.createContext(sandbox);
'''
    harness += '\nvm.runInContext(' + json.dumps(script) + ', sandbox);\n'
    harness += r'''
vm.runInContext("selectMentor('a'); selectPost('note');", sandbox);
assert(elements.detail.textContent.includes('甲老师讨论'));
assert(!elements.detail.textContent.includes('乙老师讨论'));
vm.runInContext("selectMentor('b'); selectPost('note');", sandbox);
assert(elements.detail.textContent.includes('乙老师讨论'));
assert(!elements.detail.textContent.includes('甲老师讨论'));
console.log('graph navigation and comment ownership passed');
'''
    result = subprocess.run([node], input=harness, text=True, encoding='utf-8', capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_preview_displays_reply_when_parent_was_filtered(monkeypatch, tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node is required for the DOM logic smoke test')
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / 'examples'))
    from xhs_category_preview import render
    post = {'target': {'name': '王成威', 'school': '中国科学技术大学'}, 'note_id': 'source',
        'title': '王成威课题组', 'body': '中国科学技术大学王成威课题组', 'url': 'https://example.test',
        'model_source_match': 'supported', 'rows': [
            {'id': 0, 'parent_id': None, 'text': '被过滤的父评论', 'nickname': '甲', 'is_author': False, 'target_match': 'other'},
            {'id': 1, 'parent_id': 0, 'text': '保留的真实回复仍应显示', 'nickname': '乙', 'is_author': False, 'target_match': 'supported'}]}
    result = {'status': 'complete', 'batches': [{'output': {'items': [
        {'id': index, 'categories': ['其他讨论'], 'quote': '', 'note': ''} for index in (0, 1)]}}]}
    render([post], [result], tmp_path)
    displayed = json.loads((tmp_path / '展示数据.json').read_text(encoding='utf-8'))['posts'][0]['rows']
    assert [row['id'] for row in displayed] == [1]
    assert displayed[0]['parent_id'] is None
    html = (tmp_path / '导师信息展示.html').read_text(encoding='utf-8')
    script = html.split('<script>', 1)[1].split('</script>', 1)[0]
    harness = "const vm=require('node:vm');const elements={};const sandbox={document:{getElementById:id=>elements[id]??=( {innerHTML:'',textContent:''}),addEventListener:()=>{}}};vm.createContext(sandbox);"
    harness += 'vm.runInContext(' + json.dumps(script) + ',sandbox);'
    harness += "if(!elements.posts.innerHTML.includes('保留的真实回复仍应显示')||elements.posts.innerHTML.includes('被过滤的父评论'))throw Error('Filtered-parent reply rendering regression');"
    checked = subprocess.run([node], input=harness, text=True, encoding='utf-8', capture_output=True, timeout=30)
    assert checked.returncode == 0, checked.stderr


def test_supplement_keeps_previous_mentor_sources(graph_build):
    from xhs_knowledge_graph import build
    assets = graph_build.parent
    folder = assets / 'DeepSeek补充检索'
    folder.mkdir()
    baseline = assets / 'GPT批量检索'
    for name in ('实验协议.json', '运行状态.json'):
        shutil.copy2(baseline / name, folder / name)
    (folder / '展示数据.json').write_text(json.dumps({'posts': []}), encoding='utf-8')
    build(assets, assets.parent / 'project')
    data = json.loads((graph_build / '图谱数据.json').read_text(encoding='utf-8'))
    assert len(data['mentors']) == 2
    mentor = next(person for person in data['mentors'] if person['id'] == 'a')
    assert mentor['post_ids'] == ['note']
    assert data['posts'][0]['mentor_ids'] == ['a', 'b']
