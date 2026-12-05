import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generationReason } from '../src/modules/mentor-outreach/generationReason.ts';

const ready = { generating:false, preparing:false, targetConfirmed:true, authorsRequired:true, authorsConfirmed:true, papersComplete:true, readingRequired:false, profileRequired:false };
test('explains each draft blocker and clears when ready', () => {
  assert.equal(generationReason(ready), '');
  const cases = [
    [{ generating:true }, '正在生成并保存'],
    [{ preparing:true }, '本次准备还在进行中'],
    [{ targetConfirmed:false }, '先核对导师姓名'],
    [{ authorsConfirmed:false }, '先核对所选论文'],
    [{ papersComplete:false }, '先重新选择'],
    [{ readingRequired:true }, '先为所选论文保存'],
    [{ profileRequired:true }, '先完善个人画像'],
  ] as const;
  for (const [change, text] of cases) assert.ok(generationReason({ ...ready, ...change }).startsWith(text));
  assert.equal(generationReason({ ...ready, authorsRequired:false, authorsConfirmed:false }), '');
});
test('shows one actionable reason with a stable priority', () => {
  assert.equal(generationReason({ ...ready, targetConfirmed:false, authorsConfirmed:false, profileRequired:true }), '先核对导师姓名、院校和公开身份');
});
