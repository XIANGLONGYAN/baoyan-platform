import test from 'node:test';
import assert from 'node:assert/strict';
import { followCadence, followNextCheck, followStatus, wechatRateLimitMessage } from '../src/modules/information-search/followStatus.ts';

test('check cadence uses the server interval for minutes, hours and days', () => {
  assert.equal(followCadence(300), '每5分钟检查');
  assert.equal(followCadence(900), '每15分钟检查');
  assert.equal(followCadence(3600), '每1小时检查');
  assert.equal(followCadence(86400), '每日检查');
  assert.equal(followCadence(172800), '每2天检查');
});


test('rate limit shows delayed retry and the actual server due time instead of normal cadence', () => {
  const state = { enabled: true, platform: 'wechat', baseline_ready: false,
    error: 'WERSS_RATE_LIMITED', check_interval_seconds: 900, due: 1800000000,
  } as Parameters<typeof followStatus>[0];
  assert.equal(followStatus(state).label, '已启用 · 已延后重试');
  assert.equal(wechatRateLimitMessage, '微信暂时限制文章读取，已延后重试');
  assert.equal(followNextCheck(state.due), `下次检查：${new Date(1800000000000).toLocaleString('zh-CN')}`);
  assert.equal(followNextCheck(null), '');
});
