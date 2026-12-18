import assert from 'node:assert/strict';
import test from 'node:test';
import { ANSWER_LIMIT, Transcript, joinVoiceAnswer } from '../src/modules/interview/speechTranscript.ts';

test('a queued ordinary segment after the flush request is not the final result', () => {
  const t = new Transcript();
  t.chunk(); t.chunk();
  assert.equal(t.receive({ kind: 'result', text: '我负责数据清洗' }).final, false);
  t.flush();
  // The second chunk's segment arrives after the flush was requested.
  const segment = t.receive({ kind: 'result', text: '，并比较了' });
  assert.equal(segment.final, false);
  assert.equal(segment.text, '我负责数据清洗，并比较了');
  const final = t.receive({ kind: 'result', text: '召回率。' });
  assert.deepEqual(final, { text: '我负责数据清洗，并比较了召回率。', final: true, incomplete: false });
});

test('an empty final result with pending partial words is incomplete, not final', () => {
  const t = new Transcript();
  t.chunk();
  t.receive({ kind: 'partial', text: '只说了半句' });
  t.flush();
  const update = t.receive({ kind: 'result', text: '' });
  assert.equal(update.final, false);
  assert.equal(update.incomplete, true);
  assert.equal(update.text, '只说了半句');
});

test('an empty final result with nothing pending completes the committed words', () => {
  const t = new Transcript();
  t.chunk();
  t.receive({ kind: 'result', text: '完整的一句。' });
  t.flush();
  assert.deepEqual(t.receive({ kind: 'result', text: '' }), { text: '完整的一句。', final: true, incomplete: false });
});

test('partials are never final and an empty partial while flushing keeps the words', () => {
  const t = new Transcript();
  t.chunk(); t.chunk();
  assert.equal(t.receive({ kind: 'partial', text: '研究 问题' }).text, '研究问题');
  t.flush();
  const update = t.receive({ kind: 'partial', text: '' });
  assert.equal(update.final, false);
  assert.equal(update.text, '研究问题');
  assert.equal(t.receive({ kind: 'result', text: '研究问题' }).final, true);
});

test('an empty queued segment while flushing keeps pending partial words incomplete', () => {
  const t = new Transcript();
  t.chunk(); t.chunk();
  t.receive({ kind: 'partial', text: '只说了半句' });
  t.flush();
  const segment = t.receive({ kind: 'result', text: '' });
  assert.deepEqual(segment, { text: '只说了半句', final: false, incomplete: true });
  const final = t.receive({ kind: 'result', text: '' });
  assert.equal(final.final, false);
  assert.equal(final.incomplete, true);
  assert.equal(final.text, '只说了半句');
});


test('voice words that would overflow the answer limit are kept whole instead of truncated', () => {
  assert.equal(joinVoiceAnswer('a'.repeat(7994), '实验成功率').overflow, false);
  assert.equal(joinVoiceAnswer('a'.repeat(7994), '实验成功率').text.length, ANSWER_LIMIT);
  const over = joinVoiceAnswer('a'.repeat(7995), '实验成功率');
  assert.equal(over.overflow, true);
  assert.equal(over.text, 'a'.repeat(7995) + ' 实验成功率');
});
