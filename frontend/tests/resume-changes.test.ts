import assert from 'node:assert/strict';
import test from 'node:test';
import { compose, merge, pendingTargets, previewContent, adoptedContent, type Assist } from '../src/modules/materials/resume/changes.ts';
import { withinLimits, type Content, type Entry } from '../src/modules/materials/resume/model.ts';

// The same cases as test_merge_keeps_unadopted_items_in_place in backend/tests/test_resume_assist.py.
test('merge keeps unadopted items in place, like the server', () => {
  const base = ['a', 'b', 'c'], proposal = ['c', 'x', 'a'];
  assert.deepEqual(merge(base, proposal, () => true, () => true, true), proposal);
  assert.deepEqual(merge(base, proposal, () => false, () => false, false), base);
  assert.deepEqual(merge(base, proposal, () => true, () => false, false), ['a', 'b', 'c', 'x']);
  assert.deepEqual(merge(base, proposal, () => false, () => false, true), ['c', 'a', 'b']);
  assert.deepEqual(merge(base, proposal, () => true, () => true, false), ['a', 'c', 'x']);
});

const entry = (id: string, title: string, bullets: string[] = []): Entry => ({ id, title, subtitle: '', meta: '', start: '', end: '', bullets, pairs: [] });
const base: Content = { basics: { name: '【示例】林知远', phone: '', email: '', intent: '', extra_lines: [] }, sections: [
  { id: 'research', kind: 'research', title: '科研经历', entries: [entry('r1', '课题一', ['参与访谈']), entry('r2', '课题二')] },
  { id: 'projects', kind: 'projects', title: '项目与实践', entries: [entry('p1', '实习')] },
] };
const proposal: Content = { basics: base.basics, sections: [
  { ...base.sections[1], entries: [entry('p1', '实习'), entry('n1', '新增条目')] },
  { ...base.sections[0], entries: [entry('r1', '课题一', ['负责访谈提纲设计'])] },
] };
const changes = [
  { id: 'order', target: 'section', op: 'order', label: '分节顺序', lines: [] },
  { id: 'entry:r1', target: 'entry', op: 'update', section_id: 'research', entry_id: 'r1', label: '科研经历 · 课题一', lines: [] },
  { id: 'entry:r2', target: 'entry', op: 'remove', section_id: 'research', entry_id: 'r2', label: '科研经历 · 课题二', lines: [] },
  { id: 'entry:n1', target: 'entry', op: 'add', section_id: 'projects', entry_id: 'n1', label: '项目与实践 · 新增条目', lines: [] },
] as Assist['changes'];

test('compose applies exactly the adopted changes', () => {
  assert.deepEqual(compose(base, proposal, new Set(changes.map(c => c.id))), proposal);
  assert.deepEqual(compose(base, proposal, new Set()), base);
  const one = compose(base, proposal, new Set(['entry:r1']));
  assert.deepEqual(one.sections.map(s => s.id), ['research', 'projects']);
  assert.deepEqual(one.sections[0].entries.map(e => [e.id, e.bullets]), [['r1', ['负责访谈提纲设计']], ['r2', []]]);
  assert.deepEqual(one.sections[1].entries.map(e => e.id), ['p1']);
});

test('the editor holds adopted changes; the preview also shows undecided ones', () => {
  const assist: Assist = { kind: 'revise', ask: '', base, proposal, changes, summary: '', dropped: [], issues: [],
    decisions: { 'entry:r1': 'adopted', 'entry:r2': 'rejected' } };
  const adopted = adoptedContent(assist);
  assert.deepEqual(adopted.sections.map(s => s.entries.map(e => e.id)), [['r1', 'r2'], ['p1']]);
  const shown = previewContent(assist);
  assert.deepEqual(shown.sections.map(s => s.id), ['projects', 'research']);
  assert.deepEqual(shown.sections.map(s => s.entries.map(e => e.id)), [['p1', 'n1'], ['r1', 'r2']]);
  assert.deepEqual([...pendingTargets(assist)].sort(), ['projects']);
});

test('adopting an addition without its removal is caught before it exceeds the limits', () => {
  const full: Content = { basics: base.basics, sections: Array.from({ length: 12 }, (_, i) => ({ id: `s${i}`, kind: 'custom', title: `分节${i}`, entries: [] })) };
  const swapped: Content = { ...full, sections: [...full.sections.slice(1), { id: 'new', kind: 'custom', title: '新分节', entries: [] }] };
  assert.ok(withinLimits(compose(full, swapped, new Set(['section:s0', 'section:new']))));
  assert.ok(!withinLimits(compose(full, swapped, new Set(['section:new']))));
});
