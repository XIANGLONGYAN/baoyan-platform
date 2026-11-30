import { test } from 'node:test';
import assert from 'node:assert/strict';
import { recentSearches } from '../src/shared/recentSearches.ts';

test('keeps only ten unique searches, newest first', () => {
 const old = Array.from({length: 12}, (_, i) => `导师${i}`);
 assert.deepEqual(recentSearches(old, '导师5'), ['导师5', '导师0', '导师1', '导师2', '导师3', '导师4', '导师6', '导师7', '导师8', '导师9']);
});
test('ignores empty and malformed history and trims searches', () => {
 assert.deepEqual(recentSearches([null, 1, '', '  ', ' 北京大学 ', '北京大学'], '  张教授  '), ['张教授', '北京大学']);
 assert.deepEqual(recentSearches({bad: true}), []);
 assert.deepEqual(recentSearches(['张教授'], ' '), ['张教授']);
});
