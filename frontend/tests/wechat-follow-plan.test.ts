import test from 'node:test';
import assert from 'node:assert/strict';
import { accountStatus, batchNames, invalidName, isNameList, planFollows, submitFollows, type BatchResult } from '../src/modules/information-search/wechatFollowPlan.ts';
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

test('names can be typed as a request or pasted as lines', () => {
  assert.deepEqual(batchNames('请帮我关注公众号：保研人、“清华研招”，协和医学院。'), ['保研人','清华研招','协和医学院']);
  assert.deepEqual(batchNames('\ufeff保研人\r\n 微信公众号: 学院动态 \rCafé\nCafe\u0301'), ['保研人','学院动态','Café','Café']);
  assert.deepEqual(batchNames('关注一下保研人'), ['保研人']);
  assert.ok(isNameList('订阅保研人'));
  assert.ok(isNameList('保研人,清华研招'));
  assert.ok(!isNameList('协和医学院'));
  assert.ok(!isNameList('https://mp.weixin.qq.com/s/abc?x=1,2'));
});

test('reject chat, links and empty commands before lookup', () => {
  for (const bad of ['帮我关注', '公众号：', '小王：这周开会', '消息\t记录', 'https://mp.weixin.qq.com/s/example',
    '保研人\n'+ '甲'.repeat(97)]) assert.ok(batchNames(bad).some(invalidName));
});

test('unchecked names cannot reach the follow endpoint', async () => {
  const selection = [rows[0], {...rows[1],excluded:true}, rows[2]];
  const plan = planFollows(selection, all.slice(0,4), accounts);
  assert.equal(plan.selectable.size, 2);
  assert.deepEqual(plan.ready, [rows[2]]);
  const calls:string[] = [];
  const result = await submitFollows(selection, all.slice(0,4), accounts, async match => {
    calls.push(match.publisher_id);
    return {id:'new'};
  }, () => assert.fail());
  assert.deepEqual(calls, ['publisher2']);
  assert.equal(result[1].excluded,true);
});

test('existing cross-platform subscriptions do not limit new publishers', async () => {
  const plan = planFollows(rows, all, accounts);
  assert.equal(plan.count, 19);
  assert.equal(plan.labels[0], '已关注，已暂停更新');
  assert.equal(plan.labels[1], '可关注');
  const result = await submitFollows(rows, all, accounts, async match => ({ id: match.publisher_id }), () => assert.fail());
  assert.equal(result[0], rows[0]);
  assert.deepEqual(result.slice(1).map(row => row.savedId), rows.slice(1).map(row => row.match!.publisher_id));
});

test('publisher identity and server follow ID override label and initial state', () => {
  assert.equal(planFollows(rows, all, [{ ...accounts[0], target: 'biz:different' }]).count, 20);
  assert.equal(planFollows(rows, all, [{ ...accounts[0], id: 'elsewhere' }]).count, 20);
  assert.equal(accountStatus({ ...all[0], recurring_enabled: true }), '已关注，持续更新中');
  assert.equal(accountStatus({ ...all[0], verification: { token: 'v', rechecking: false } }), '已关注，暂未读到原文');
  assert.equal(accountStatus({ ...all[0], verification: { token: 'v', rechecking: true } }), '已关注，正在查新');
});

test('a blocked article and a server-resolved alias do not stop the batch', async () => {
  const calls: string[] = [];
  const result = await submitFollows(rows, all.slice(0, 4), accounts, async match => {
    calls.push(match.publisher_id);
    if (match.publisher_id === 'publisher1') throw new Error('verify');
    return { id: match.publisher_id === 'publisher2' ? 'old' : 'new' };
  }, () => ({ verificationUrl: rows[1].match!.url, message: '待验证' }));
  assert.deepEqual(calls, rows.slice(1).map(row => row.match!.publisher_id));
  assert.equal(result[1].verificationUrl, rows[1].match!.url);
  assert.equal(result[2].savedId, 'old');
  assert.equal(result[3].savedId, 'new');
  const next = planFollows(result, [...all.slice(0, 4), followed('new', 'wechat')], accounts);
  assert.equal(next.labels[1], '待验证');
  assert.equal(next.labels[2], '已关注，已暂停更新');
  assert.equal(next.count, 0);
});

test('a failed item does not stop the batch or arm a mismatched verification URL', async () => {
  let calls = 0;
  const result = await submitFollows(rows, [], [], async () => {
    calls++;
    if (calls === 1) throw new Error('conflict');
    return { id: String(calls) };
  }, () => ({ message: '待确认', verificationUrl: rows[1].match!.url }));
  assert.equal(calls, rows.length);
  assert.equal(result[0].message, '待确认');
  assert.equal(result[0].verificationUrl, undefined);
  assert.equal(result[1].savedId, '2');
});
