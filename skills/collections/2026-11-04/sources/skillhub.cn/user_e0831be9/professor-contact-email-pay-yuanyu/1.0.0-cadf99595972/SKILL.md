---
slug: professor-contact-email-pay-yuanyu
displayName: "硕博套磁信+导师联系邮件·按次付费"
version: 1.0.0
summary: "生成考研/考博/调剂联系导师的标准邮件；当你需要写套磁信、给导师发邮件、联系导师、考博邮件、考研邮件时使用，按次 ¥1.00，未付款返回402，同单取货不重复扣费"
license: MIT
description: "生成考研/考博/调剂联系导师的标准邮件；当你需要写套磁信、给导师发邮件、联系导师、考博邮件、考研邮件时使用；按次¥1.00、支付宝AI按量付费，未付款返回HTTP 402账单，付款后凭Payment-Proof回查取货，同单重复取货不重复扣费。"
name: professor-contact-email-pay
tags:
  - 其他
  - 支付宝AI付
  - 按次付费
---

# 硕博套磁信+导师联系邮件（按次付费）

- **单价：¥1.00 / 次**
- **收款渠道：支付宝 AI 按量付费**
- 未付款时服务端返回 **HTTP 402 + `Payment-Needed`** 账单
- 付款后凭 `Payment-Proof` 回查取货，验付通过才返回结果
- **同一订单重复取货不重复扣费**

> ⚠️ 核心方法论与执行模板均在卖家服务端，本地文件不含核心内容，脱离后端无法独立使用。

## 使用流程

依赖支付宝支付能力（alipay-bot）。如未安装：

```bash
npx -y @alipay/agent-payment@latest install
```

引擎地址已内置（可用 `PAY_ENGINE_BASE` 覆盖）：

```bash
node scripts/pay-driver.mjs probe --skill professor-contact-email --content "你的具体需求" --session-id <唯一id>
node scripts/pay-driver.mjs pay    --skill professor-contact-email --session-id <id>
node scripts/pay-driver.mjs complete --skill professor-contact-email --session-id <id>
```

## 注意事项

- 付款、钱包授权必须由用户本人确认，Agent 不代付。
- 买家支付宝账号须与卖家账号不同。
- 若回查短暂未成功，凭**原订单号**重试，不会重复扣费。
