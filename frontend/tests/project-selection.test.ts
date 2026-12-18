import { test } from 'node:test';
import assert from 'node:assert/strict';
import { projectSignature, remapProjectSelection } from '../src/modules/mentor-outreach/projectSelection.ts';

function project(title: string, quote: string, source_id = 'S1') {
  return { title, period: '2024', fit_note: '', evidence: { source_id, quote } } as any;
}

const A = project('项目甲', '甲的项目原文');
const B = project('项目乙', '乙的项目原文');
const C = project('项目丙', '丙的项目原文');
const A2 = project('项目甲', '重写后的甲原文');

test('reordering the evidence list keeps the same project selected', () => {
  const result = remapProjectSelection([A, B], [B, A], [0]);
  assert.deepEqual(result, { project_ids: [1], dropped: false });
  assert.equal(projectSignature([B, A][result.project_ids[0]]), projectSignature(A));
});

test('replacing or deleting the selected project drops the selection', () => {
  assert.deepEqual(remapProjectSelection([A, B], [A2, B], [0]), { project_ids: [], dropped: true });
  assert.deepEqual(remapProjectSelection([A, B], [B], [0]), { project_ids: [], dropped: true });
  assert.deepEqual(remapProjectSelection([A, B], [B, A2], [0, 1]), { project_ids: [0], dropped: true });
});

test('duplicate signatures map to distinct entries', () => {
  const same = project('项目甲', '甲的项目原文', 'S1');
  assert.deepEqual(remapProjectSelection([A, same], [same, A], [0, 1]), { project_ids: [0, 1], dropped: false });
});
