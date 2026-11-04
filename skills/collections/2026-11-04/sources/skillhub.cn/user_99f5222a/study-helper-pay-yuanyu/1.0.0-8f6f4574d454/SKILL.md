---
slug: study-helper-pay-yuanyu
displayName: 初中作业知识点辅导师·按次付费
version: 1.0.0
summary: 初中知识点学习辅导助手，支持数学/物理/化学/英语/语文等8学科；上传题目照片自动识别、讲解知识点、提供标准解题思路、… 按次¥1.00，支付宝AI按量付费；未付款返回402，同单重复取货不重复扣费
license: MIT
description: 初中作业知识点辅导师·按次付费：初中知识点学习辅导助手，支持数学/物理/化学/英语/语文等8学科；上传题目照片自动识别、讲解知识点、提供标准解题思路、帮助理解概念方法；当学生需要知识讲解、解题思路指导、概念理解时使用 按次¥1.00、支付宝AI按量付费；未付款返回HTTP 402账单，付款后凭Payment-Proof回查取货，同单重复取货不重复扣费。
name: study-helper-pay
tags:
  - 按量付费
  - 支付宝AI付
  - 方法论
  - skillhub
  - yuanyu
---

# 初中作业知识点辅导师·按次付费

把「初中作业知识点辅导师」能力封装为按次服务。初中知识点学习辅导助手，支持数学/物理/化学/英语/语文等8学科；上传题目照片自动识别、讲解知识点、提供标准解题思路、…

- **单价：¥1.00 / 次**
- **收款渠道：支付宝 AI 按量付费**
- 未付款时服务端返回 **HTTP 402 + `Payment-Needed`** 账单
- 付款后凭 `Payment-Proof` 回查取货，验付通过才返回结果
- **同一订单重复取货不重复扣费**

> ⚠️ 本 Skill 的核心方法论、模板与知识库均在卖家服务端（调用时注入，买家拿不到明文），本地文件不含核心内容；脱离后端无法独立使用。

## 使用流程

依赖支付宝支付能力（alipay-bot）。如未安装：

```bash
npx -y @alipay/agent-payment@latest install
```

`pay-driver.mjs` 已内置默认引擎地址；如网关不同，设环境变量 `PAY_ENGINE_BASE`。然后（都要带 `--skill study-helper`）：

```bash
# ① 请求资源、获取账单
node scripts/pay-driver.mjs probe --skill study-helper --content "你的具体需求与背景" --session-id <唯一id>

# ② 下单，生成付款信息（由用户本人在支付宝确认）
node scripts/pay-driver.mjs pay --skill study-helper --session-id <id>

# ③ 付款后回查取货（异步：自动轮询，约 1~2 分钟返回，期间打印 . 进度）
node scripts/pay-driver.mjs complete --skill study-helper --session-id <id>
```

## 注意事项

- 付款、钱包授权必须由用户本人确认，Agent 不代付。
- 买家支付宝账号须与卖家账号不同。
- 若回查短暂未成功，凭**原订单号**重试，不会重复扣费。
- 退款/咨询以支付宝账单及平台规则为准。
