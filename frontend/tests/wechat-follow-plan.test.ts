import test from 'node:test';
import assert from 'node:assert/strict';
import { accountStatus, planFollows, submitFollows, type BatchResult } from '../src/modules/information-search/wechatFollowPlan.ts';
import type { components } from '../src/modules/information-search/api.generated';

type Follow = components['schemas']['Follow'];
function followed(id: string, platform: Follow['platform']): Follow {
  return {
    id, platform, label: id, enabled: false, error: null, last_checked: 100, recurring_enabled: false,
    baseline_ready: true, baseline_only: true, public_column_available: false, public_column_only: false,
    due: null, evidence: [], updates_available: false, recurring_available: true,
  };
}
const all = [followed('old', 'wechat'), followed('topic', 'wechat'), followed('zh', 'zhihu'),
  followed('xhs', 'xiaohongshu'), followed('zh2', 'zhihu')];
const accounts = [{ id: 'old', target: 'biz:publisher0', label: '账号0' }];
const rows: BatchResult[] = Array.from({ length: 20 }, (_, i) => ({
  name: '账号' + i, match: { publisher_id: 'publisher' + i, label: '账号' + i, url: 'https://mp.weixin.qq.com/s/a' + i,
    title: '示例原文', official_evidence_url: null },
}));

test('20 names can be checked at capacity but cannot create any subscriptions', async () => {
  const plan = planFollows(rows, all, accounts);
  assert.equal(plan.count, 0);
  assert.equal(plan.waiting, 19);
  assert.equal(plan.labels[0], '已关注，已暂停更新');
  assert.equal(plan.labels[1], '待空出名额');
  const result = await submitFollows(rows, all, accounts, async () => assert.fail(), () => assert.fail());
  assert.deepEqual(result, rows);
  assert.equal(planFollows(rows, all.slice(0, 4), accounts).count, 1);
});

test('publisher identity and server follow ID override label and initial state', () => {
  assert.equal(planFollows(rows, all, [{ ...accounts[0], target: 'biz:different' }]).waiting, 20);
  assert.equal(planFollows(rows, all, [{ ...accounts[0], id: 'elsewhere' }]).waiting, 20);
  assert.equal(accountStatus({ ...all[0], recurring_enabled: true }), '已关注，持续更新中');
  assert.equal(accountStatus({ ...all[0], verification: { token: 'v', rechecking: false } }), '已关注，待验证');
  assert.equal(accountStatus({ ...all[0], verification: { token: 'v', rechecking: true } }), '已关注，正在查新');
});

test('one remaining slot ignores existing IDs, a blocked article and a server-resolved alias', async () => {
  const calls: string[] = [];
  const result = await submitFollows(rows, all.slice(0, 4), accounts, async match => {
    calls.push(match.publisher_id);
    if (match.publisher_id === 'publisher1') throw new Error('verify');
    return { id: match.publisher_id === 'publisher2' ? 'old' : 'new' };
  }, () => ({ verificationUrl: rows[1].match!.url, message: '待验证' }));
  assert.deepEqual(calls, ['publisher1', 'publisher2', 'publisher3']);
  assert.equal(result[1].verificationUrl, rows[1].match!.url);
  assert.equal(result[2].savedId, 'old');
  assert.equal(result[3].savedId, 'new');
  const next = planFollows(result, [...all.slice(0, 4), followed('new', 'wechat')], accounts);
  assert.equal(next.labels[1], '待验证');
  assert.equal(next.labels[2], '已关注，已暂停更新');
  assert.equal(next.waiting, 16);
});

test('server limit stops subsequent requests, mismatched verification URL cannot arm a retry', async () => {
  let calls = 0;
  const result = await submitFollows(rows, [], [], async () => {
    calls++;
    throw new Error('conflict');
  }, () => ({ full: true, message: '上限', verificationUrl: rows[1].match!.url }));
  assert.equal(calls, 1);
  assert.equal(result[0].message, '上限');
  assert.equal(result[0].verificationUrl, undefined);
  assert.equal(result[1], rows[1]);
});
