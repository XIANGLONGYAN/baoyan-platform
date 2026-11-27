import assert from 'node:assert/strict';
import test from 'node:test';
import { diagnoseText, filterMaterials, kindForItem, serviceForItem, composeTextEdits } from '../src/modules/materials/library.ts';
import type { MaterialSummary } from '../src/modules/materials/api.ts';

const records = [
  { id: 'a', title: '清华 CV 目标版', kind: 'resume', reviewed: true },
  { id: 'b', title: '清华个人陈述', kind: 'statement', reviewed: false },
  { id: 'c', title: '复旦 CV', kind: 'resume', reviewed: false },
] as MaterialSummary[];
test('material filters combine title, type and factual review without mutating the library', () => {
  assert.deepEqual(filterMaterials(records, ' cv ', 'resume', 'reviewed').map(r => r.id), ['a']);
  assert.deepEqual(filterMaterials(records, '清华', '', 'pending').map(r => r.id), ['b']);
  assert.deepEqual(filterMaterials(records, '不存在', '', 'all'), []);
  assert.equal(filterMaterials(records, '', '', 'all').length, 3);
  assert.equal(records.length, 3);
});
test('text diagnosis counts unicode characters, words and paragraphs without treating links as placeholders', () => {
  const text = '本人参与 😀 test-based work.\n\n[官网](https://example.com)\n【姓名】待补充\n' + '中'.repeat(81);
  const result = diagnoseText(text);
  assert.equal(result.characters, Array.from(text.replace(/\s/gu, '')).length);
  assert.equal(result.paragraphs, 2);
  assert.ok(result.englishWords > 1);
  assert.deepEqual(result.issues.map(row => row.line), [4, 5]);
  assert.deepEqual(diagnoseText('   \n'), { characters: 0, englishWords: 0, paragraphs: 0, issues: [] });
  assert.equal(diagnoseText('中'.repeat(80) + '。' + '短句').issues.length, 0);
});

test('checklist item titles from 申请进度 prefill the material kind', () => {
  assert.equal(kindForItem('个人简历'), 'resume');
  assert.equal(kindForItem('中文CV'), 'resume');
  assert.equal(kindForItem('个人陈述（1500字）'), 'statement');
  assert.equal(kindForItem('研究计划书'), 'research_plan');
  assert.equal(kindForItem('专家推荐信'), 'recommender_brief');
  assert.equal(kindForItem('自我介绍视频稿'), 'introduction');
  assert.equal(kindForItem('联系导师邮件'), 'outreach');
  assert.equal(kindForItem('成绩单'), null);
  assert.equal(kindForItem('推荐免试申请表'), 'application_form');
  assert.equal(kindForItem('夏令营报名表'), 'application_form');
  assert.equal(kindForItem(undefined), null);
});


test('the four services route unfamiliar checklist items to smart material creation', () => {
  assert.equal(serviceForItem('报名表'), 'application_form');
  assert.equal(serviceForItem('推荐免试申请表'), 'application_form');
  assert.equal(serviceForItem('科研答辩 PPT'), 'presentation');
  assert.equal(serviceForItem('简历'), 'resume');
  assert.equal(serviceForItem('成绩证明说明'), 'smart');
});

test('text adoption and undo compose independent Unicode edits from the original text', () => {
  const base = '我😀整理文献，继续学习。';
  const changes = [{id:'a',start:2,end:4,after:'梳理'}, {id:'b',start:7,end:11,after:'计划开展研究'}];
  assert.equal(composeTextEdits(base, changes, {a:true,b:false}), '我😀梳理文献，继续学习。');
  assert.equal(composeTextEdits(base, changes, {a:false,b:true}), '我😀整理文献，计划开展研究。');
  assert.equal(composeTextEdits(base, changes, {a:true,b:true}), '我😀梳理文献，计划开展研究。');
  assert.equal(composeTextEdits(base, changes, {a:false,b:false}), base);
  assert.equal(changes[0].start,2);
});
