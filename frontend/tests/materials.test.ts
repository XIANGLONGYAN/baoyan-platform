import assert from 'node:assert/strict';
import test from 'node:test';
import { diagnoseText, filterMaterials, profileSelection } from '../src/modules/materials/library.ts';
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
test('profile defaults to latest while invalid explicit versions cannot silently fall back', () => {
  assert.equal(profileSelection(null, [2, 1], 2), 2);
  assert.equal(profileSelection('1', [2, 1], 2), 1);
  for (const value of ['3', '1.5', '-1', '01', 'bad']) assert.equal(profileSelection(value, [2, 1], 2), undefined);
  assert.equal(profileSelection(null, [], undefined), undefined);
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
