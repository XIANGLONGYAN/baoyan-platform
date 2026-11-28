import {test} from 'node:test';
import assert from 'node:assert/strict';
import {searchClarifications} from '../src/modules/information-search/search-clarifications.ts';

test('first interview jargon asks meaning then time; confirmed meanings are not asked twice',()=>{
  const q='厦门大学化学化工学院预推免面经';
  assert.deepEqual(searchClarifications(q,{}).map(v=>v.kind),['term','time_range']);
  const memory={term_meanings:{'面经':'面试经验'},time_ranges:{'预推免:面试经验':'近两年'}};
  assert.deepEqual(searchClarifications(q,memory),[]);
  assert.deepEqual(searchClarifications('南开大学预推免面经',memory),[]);
});
test('explicit years skip time clarification; unrelated searches do not use interview default',()=>{
  const memory={term_meanings:{'面经':'面试经验'}};
  for(const time of ['2025年','近五年','不限年份'])assert.deepEqual(searchClarifications('南开大学预推免面经 '+time,memory),[]);
  assert.deepEqual(searchClarifications('南开大学招生通知',memory),[]);
});
test('BG is confirmed on first use and reused case-insensitively',()=>{
  assert.deepEqual(searchClarifications('中科大化学学院夏令营bg要求',{}),[{kind:'term',key:'bg'}]);
  assert.deepEqual(searchClarifications('中科大化学学院夏令营BG要求',{term_meanings:{bg:'申请背景'}}),[]);
  assert.deepEqual(searchClarifications('bgx',{}),[]);
});
