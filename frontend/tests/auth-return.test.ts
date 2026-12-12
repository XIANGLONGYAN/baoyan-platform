import assert from 'node:assert/strict';
import test from 'node:test';
import { safeReturnPath } from '../src/modules/accounts/safeReturnPath.ts';

test('direct sign-in opens the workspace and scoped workspace links retain their project', () => {
  assert.equal(safeReturnPath(null), '/workspace');
  assert.equal(safeReturnPath('/workspace?project=example'), '/workspace?project=example');
  assert.equal(safeReturnPath('/workspace-extra'), '/');
});
test('mentor library login preserves implemented paths and queries', () => {
  for (const path of ['/mentor-library', '/mentor-library/matching?job=job-1', '/mentor-library/mentors/M1?dataset_version=v1']) assert.equal(safeReturnPath(path), path);
});
test('login rejects external URLs and unimplemented mentor subpaths', () => {
  for (const path of ['https://evil.test', '//evil.test', '/mentor-library/evil', '/mentor-library/mentors/M1/evil', '/mentor-library/mentors/%2f%2fevil', '/mentor-library#bad']) assert.equal(safeReturnPath(path), '/');
});

test('files page is a safe login return destination', () => {
  assert.equal(safeReturnPath('/files'), '/files');
  for (const path of ['/files/evil', '/files#bad', '/files?next=//evil.test']) assert.equal(safeReturnPath(path), '/');
});

test('material templates login preserves only the implemented library path', () => {
  assert.equal(safeReturnPath('/materials/templates?tab=ppt'), '/materials/templates?tab=ppt');
  assert.equal(safeReturnPath('/materials/templates/unknown'), '/');
});

test('legacy mentor login returns preserve destination and query', () => {
  assert.equal(safeReturnPath('/mentor-matching?job=A'), '/mentor-library/matching?job=A');
  assert.equal(safeReturnPath('/mentor-discovery?job=A'), '/mentor-discovery?job=A');
  assert.equal(safeReturnPath('/mentor-matching/evil'), '/');
});

// File previews are UUID-scoped SPA pages; other file subpaths stay rejected.
test('material preview login returns only to implemented UUID paths', () => {
  const path = '/files/materials/6f1c2b8e-0000-4000-8000-0000000a0001';
  assert.equal(safeReturnPath(path), path);
  for (const invalid of [path + '/evil', path + '?next=//evil.test', '/files/materials/unknown']) assert.equal(safeReturnPath(invalid), '/');
});
