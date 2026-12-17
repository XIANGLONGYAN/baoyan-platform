import assert from 'node:assert/strict';
import test from 'node:test';
import { campusChoices } from '../src/modules/information-search/campusChoices.ts';

test('a campus choice changes only the leading ambiguous nickname',()=>{
  const rows=campusChoices('只查官网，河大2027年推免条件');
  assert.deepEqual(rows.map(r=>r.question),['只查官网，河北大学2027年推免条件','只查官网，河南大学2027年推免条件']);
  assert.equal(campusChoices('海大最新接收推免生办法').length,3);
  assert.equal(campusChoices('东大 保研申请材料')[1].name,'东北大学');
});

test('full names, mixed scopes, URLs and non-admissions text stay unchanged',()=>{
  for(const q of ['河南大学推免','东南大学招生','东大门在哪','河大和海大的保研条件','对比东大和河大推免',
    '海大推免 https://example.org','东大推免'+'书'.repeat(996)]) assert.deepEqual(campusChoices(q),[]);
});
