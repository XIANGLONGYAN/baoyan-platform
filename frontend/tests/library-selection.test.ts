import test from 'node:test';
import assert from 'node:assert/strict';
import { afterBodyCompletion } from '../src/modules/information-library/selection.ts';

test('completing a body preserves the other fixed inputs for the next analysis', () => {
  const selected = [
    { id: 'a', title: '微信', snapshot_sha256: 'original' },
    { id: 'b', title: '知乎', snapshot_sha256: 'empty' },
  ];
  const result = afterBodyCompletion(selected, {
    id: 'b',
    snapshot_sha256: 'filled',
  });
  assert.deepEqual(result, [
    selected[0],
    { ...selected[1], snapshot_sha256: 'filled' },
  ]);
  assert.equal(selected[1].snapshot_sha256, 'empty');
  assert.deepEqual(
    afterBodyCompletion(selected, { id: 'other', snapshot_sha256: 'new' }),
    selected,
  );
});
