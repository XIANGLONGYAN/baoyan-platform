---
slug: ai-talent-training-pay-yuanyu
displayName: 企业AI人才速训辅导系统·按次付费
version: 1.0.0
summary: 为求职者提供7-30天AI岗位速成培训，包含能力诊断、学习计划、专项训练、项目实战、模拟面试、简历优化等一站式服务；当… 按次¥1.00，支付宝AI按量付费；未付款返回402，同单重复取货不重复扣费
license: MIT
description: 企业AI人才速训辅导系统·按次付费：为求职者提供7-30天AI岗位速成培训，包含能力诊断、学习计划、专项训练、项目实战、模拟面试、简历优化等一站式服务；当用户需要快速提升AI技能、准备AI岗位面试、生成求职作品集或优化简历时使用 按次¥1.00、支付宝AI按量付费；未付款返回HTTP 402账单，付款后凭Payment-Proof回查取货，同单重复取货不重复扣费。
name: ai-talent-training-pay
tags:
  - 按量付费
  - 支付宝AI付
  - 方法论
  - skillhub
  - yuanyu
---

# 企业AI人才速训辅导系统·按次付费

把「企业AI人才速训辅导系统」能力封装为按次服务。为求职者提供7-30天AI岗位速成培训，包含能力诊断、学习计划、专项训练、项目实战、模拟面试、简历优化等一站式服务；当…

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

`pay-driver.mjs` 已内置默认引擎地址；如网关不同，设环境变量 `PAY_ENGINE_BASE`。然后（都要带 `--skill ai-talent-training`）：

```bash
# ① 请求资源、获取账单
node scripts/pay-driver.mjs probe --skill ai-talent-training --content "你的具体需求与背景" --session-id <唯一id>

# ② 下单，生成付款信息（由用户本人在支付宝确认）
node scripts/pay-driver.mjs pay --skill ai-talent-training --session-id <id>

# ③ 付款后回查取货（异步：自动轮询，约 1~2 分钟返回，期间打印 . 进度）
node scripts/pay-driver.mjs complete --skill ai-talent-training --session-id <id>
```

## 注意事项

- 付款、钱包授权必须由用户本人确认，Agent 不代付。
- 买家支付宝账号须与卖家账号不同。
- 若回查短暂未成功，凭**原订单号**重试，不会重复扣费。
- 退款/咨询以支付宝账单及平台规则为准。
