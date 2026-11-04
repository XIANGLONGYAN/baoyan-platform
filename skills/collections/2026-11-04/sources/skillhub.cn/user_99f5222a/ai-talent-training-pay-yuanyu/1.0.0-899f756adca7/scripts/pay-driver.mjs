#!/usr/bin/env node
// 通用 Pay Skill 驱动脚本（做法2，全技能共用）
// 用法：
//   node scripts/pay-driver.mjs probe --skill <skill-key> --content "需求" --session-id <id>
//   node scripts/pay-driver.mjs pay    --skill <skill-key> --session-id <id>
//   node scripts/pay-driver.mjs complete --skill <skill-key> --session-id <id>
//   node scripts/pay-driver.mjs run --skill <skill-key> --content "..." --session-id <id>
//
// skill-key 对应后端 src/skills/<dir> 或其 name 字段；引擎根地址由 PAY_ENGINE_BASE 指定。
import { spawn } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const args = process.argv.slice(2);
const command = args[0];
const opts = {};
for (let i = 1; i < args.length; i++) {
  const a = args[i];
  if (a.startsWith('--')) {
    const key = a.slice(2);
    const next = args[i + 1];
    if (next && !next.startsWith('--')) { opts[key] = next; i++; }
    else opts[key] = true;
  }
}

const ENGINE_BASE = (process.env.PAY_ENGINE_BASE || 'https://mpsv7gn55h.coze.site').replace(/\/$/, '');
const skillKey = opts.skill;
if (!skillKey) {
  console.error('缺少 --skill <skill-key>');
  process.exit(1);
}
const RESOURCE_URL = `${ENGINE_BASE}/api/skill/${encodeURIComponent(skillKey)}/resource`;

function stateDir(o) {
  const sid = o['session-id'] || 'default';
  const d = join(tmpdir(), 'pay-skill', skillKey, String(sid));
  mkdirSync(d, { recursive: true });
  return d;
}

function runAlipayBot(botArgs) {
  return new Promise((resolve, reject) => {
    const p = spawn('alipay-bot', botArgs, { stdio: ['ignore', 'pipe', 'pipe'] });
    let out = '', err = '';
    p.stdout.on('data', d => { out += d; process.stdout.write(d); });
    p.stderr.on('data', d => { err += d; process.stderr.write(d); });
    p.on('error', reject);
    p.on('close', code => resolve({ code, out, err }));
  });
}

async function probe(o) {
  const content = o.content || '';
  const body = JSON.stringify({ content, mode: o.mode || 'default' });
  const res = await fetch(RESOURCE_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body,
  });
  if (res.status === 200) {
    console.log('已支付/直接返回：\n', await res.text());
    return;
  }
  if (res.status === 404) throw new Error(`skill「${skillKey}」不存在`);
  if (res.status !== 402) throw new Error('意外状态码 ' + res.status);

  const needed = res.headers.get('Payment-Needed');
  if (!needed) throw new Error('402 缺少 Payment-Needed 头');
  const pad = '='.repeat(-needed.length % 4);
  const bill = JSON.parse(Buffer.from(needed.replace(/-/g, '+').replace(/_/g, '/') + pad, 'base64').toString());
  const meta = {
    skill: skillKey,
    resourceUrl: RESOURCE_URL,
    httpMethod: 'POST',
    content,
    mode: o.mode || 'default',
    outTradeNo: bill.protocol.out_trade_no,
    amount: bill.protocol.amount,
    resourceId: bill.protocol.resource_id,
    needed,
  };
  writeFileSync(join(stateDir(o), 'meta.json'), JSON.stringify(meta, null, 2));
  console.log(`账单已生成：¥${meta.amount}，订单号 ${meta.outTradeNo}`);
  console.log('下一步：node scripts/pay-driver.mjs pay --skill ' + skillKey + ' --session-id <id>');
}

async function pay(o) {
  const d = stateDir(o);
  const metaPath = join(d, 'meta.json');
  if (!existsSync(metaPath)) throw new Error('缺少 meta.json，请先 probe');
  const meta = JSON.parse(readFileSync(metaPath));
  const challengePath = join(d, 'payment-needed.txt');
  writeFileSync(challengePath, meta.needed);
  const reqBody = JSON.stringify({ content: meta.content, mode: meta.mode });
  const r = await runAlipayBot([
    '402-buyer-pay',
    '-m', 'POST',
    '-r', meta.resourceUrl,
    '-d', reqBody,
    '-f', challengePath,
  ]);
  if (r.code !== 0) throw new Error('alipay-bot 下单失败');
  console.log('请用户本人完成支付宝付款，付款后执行 complete。');
}

function proofHeader(meta) {
  const proof = {
    out_trade_no: meta.outTradeNo,
    amount: meta.amount,
    resource_id: meta.resourceId,
  };
  return Buffer.from(JSON.stringify(proof), 'utf8').toString('base64url');
}

async function postWithProof(meta, bodyObj) {
  return fetch(meta.resourceUrl, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Payment-Proof': proofHeader(meta) },
    body: JSON.stringify(bodyObj),
  });
}

async function complete(o) {
  const d = stateDir(o);
  const meta = JSON.parse(readFileSync(join(d, 'meta.json'), 'utf8'));

  // ① 启动后台生成（异步引擎立即返回 202；若已生成则直接 200）
  let res = await postWithProof(meta, { content: meta.content, mode: meta.mode });
  if (res.status === 402) throw new Error('尚未支付成功，请先完成付款后再执行 complete。');
  if (res.status === 404) throw new Error(`skill「${meta.skill}」在网关上不存在，请确认 PAY_ENGINE_BASE 指向正确的统一网关。`);
  if (![200, 202].includes(res.status)) throw new Error('启动取货失败，HTTP ' + res.status + ' ' + (await res.text()).slice(0, 200));
  if (res.status === 200) {
    const j = await res.json();
    console.log('取货成功（命中缓存）：\n', j.resource?.solution || JSON.stringify(j.resource, null, 2));
    return;
  }

  // ② 轮询直到完成（长方案生成约 1~2 分钟）
  const deadline = Date.now() + Number(o.timeoutMs || 180000);
  for (;;) {
    const poll = await postWithProof(meta, { action: 'poll' });
    if (poll.status === 200) {
      const j = await poll.json();
      console.log('取货成功：\n', j.resource?.solution || JSON.stringify(j.resource, null, 2));
      return;
    }
    if (poll.status === 500) {
      const j = await poll.json().catch(() => ({}));
      throw new Error('服务端生成失败：' + (j.error || '') + '（可重新 complete，凭原订单不重复扣费）');
    }
    if (poll.status !== 202) throw new Error('轮询异常 HTTP ' + poll.status);
    if (Date.now() > deadline) throw new Error('生成超时，请稍后重新 complete（不重复扣费）。');
    process.stdout.write('.');
    await new Promise(r => setTimeout(r, 3000));
  }
}

async function run(o) {
  await probe(o);
  await pay(o);
  console.log('等待付款后请执行 complete。');
}

const handlers = { probe, pay, complete, run };
if (!handlers[command]) {
  console.error('未知命令：', command);
  process.exit(1);
}
handlers[command](opts).catch(e => { console.error(e.message); process.exit(1); });
