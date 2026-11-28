import assert from 'node:assert/strict';
import test from 'node:test';
import { safeReturnPath } from '../src/modules/accounts/safeReturnPath.ts';
test('mentor library login preserves implemented paths and queries', () => {
  for (const path of ['/mentor-library', '/mentor-library/matching?job=job-1', '/mentor-library/mentors/M1?dataset_version=v1']) assert.equal(safeReturnPath(path), path);
});
test('login rejects external URLs and unimplemented mentor subpaths', () => {
  for (const path of ['https://evil.test', '//evil.test', '/mentor-library/evil', '/mentor-library/mentors/M1/evil', '/mentor-library/mentors/%2f%2fevil', '/mentor-library#bad']) assert.equal(safeReturnPath(path), '/');
});
test('material templates login preserves only the implemented library path', () => {
  assert.equal(safeReturnPath('/materials/templates?tab=ppt'), '/materials/templates?tab=ppt');
  assert.equal(safeReturnPath('/materials/templates/unknown'), '/');
});
