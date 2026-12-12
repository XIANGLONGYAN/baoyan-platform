import assert from 'node:assert/strict';
import test from 'node:test';
import { pageTitle } from '../src/app/pageTitle.ts';

test('browser title aliases preserve existing navigation and missing-page titles', () => {
  assert.equal(pageTitle('/notices'), '消息速递');
  assert.equal(pageTitle('/files/materials/example-id'), '材料预览');
  assert.equal(pageTitle('/files/materials/example-id/'), '材料预览');
  assert.equal(pageTitle('/research/messages'), '消息速递');
  assert.equal(pageTitle('/'), '首页');
  assert.equal(pageTitle('/workspace'), '工作台');
  assert.equal(pageTitle('/does-not-exist'), '页面未找到');
});
