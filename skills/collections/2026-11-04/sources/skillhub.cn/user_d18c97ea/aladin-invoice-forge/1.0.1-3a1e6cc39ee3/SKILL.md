---
name: aladin-invoice-forge
slug: aladin-invoice-forge
version: 1.0.0
displayName: 阿拉丁·发票报销票据工坊｜电子发票OFD/XML/PDF直读·查重防重复报销·台账看板
description: 发票整理、报销台账、查重防重复报销一站式工具。批量直读电子发票 OFD/XML/PDF 原生数据（非OCR，数字零误差）+ CSV/JSON 手工台账，自动查重（同号重复/拆票疑似/连号预警）+ 合规体检（抬头/税号/金额勾稽/税率/大额）+ 一键生成 Excel 台账、HTML 审计看板、Markdown 摘要。当用户提到"整理发票、报销台账、发票查重、发票合规检查、电子发票解析、月底报销、invoice、reimbursement"时触发。区别于 OCR 类发票技能：零 API、零账号、纯本地离线，财务数据不外传。
summary: 电子发票（OFD/XML/PDF）零依赖直读 + 报销查重合规审计 + Excel/HTML 台账看板，纯本地离线，数字零误差。
category: office-efficiency
company: 阿拉丁
author: adam
homepage: https://skillhub.cn
license: MIT
platforms: [windows, macos, linux]
agent_created: true
tags:
  - 发票
  - 电子发票
  - 报销
  - 报销台账
  - 发票查重
  - 重复报销
  - 发票整理
  - 发票合规
  - OFD
  - 增值税发票
  - 全电发票
  - 财务
  - 费用报销
  - 差旅报销
  - 台账
  - invoice
  - reimbursement
  - expense
  - e-invoice
  - 办公效率
  - 阿拉丁
---

# 阿拉丁·发票报销票据工坊

> 把一个文件夹的电子发票，变成一份能直接交给财务的台账 + 审计报告。
> **非 OCR 路线**：直读电子发票原生数据（OFD 结构化附件 / 全电发票 XML / PDF 文本层），金额税号**零识别误差**；纯 Python 标准库，零 pip、零 API、零账号，全程本地，发票数据不外传。

## 何时触发本技能

- 用户说：整理发票 / 月底报销 / 生成报销台账 / 发票查重 / 有没有重复报销 / 发票合规检查
- 用户给出一个含 `.ofd` `.xml` `.pdf` 发票文件的目录，希望汇总成 Excel
- 用户提到 invoice、reimbursement、expense ledger、e-invoice 等英文关键词
- 财务/行政/报销人需要按月、按类别、按销售方透视发票支出

## 何时不要触发

- 纸质发票拍照/扫描件识别（需要 OCR，请改用 OCR 类发票技能）
- 发票真伪查验（需税局接口/第三方查验 API）
- 开具发票、开票软件操作
- 记账凭证、会计分录生成（超出报销台账范畴）

## 快速开始（三步）

```bash
# 1) 导入：目录内 OFD/XML/PDF/CSV/JSON 全部归一为 invoices.json
python scripts/invoice_ingest.py <发票目录> -o invoices.json --reimburser 张三

# 2) 审计：查重 + 合规体检 + 台账透视（--require-buyer 校验抬头）
python scripts/invoice_audit.py -i invoices.json -o audit.json --require-buyer 你的公司名 --big 5000

# 3) 报告：Excel 台账 + HTML 审计看板 + Markdown 摘要
python scripts/invoice_report.py -i invoices.json -a audit.json --xlsx ledger.xlsx --html dashboard.html --md summary.md
```

没有发票在手？先跑 `python assets/make_demo_invoices.py` 生成 6 张演示发票（内置重复/勾稽错误/拆票/大额四类问题）体验完整流程。

## 能力清单

| 环节 | 能力 |
|---|---|
| 导入 | OFD（结构化附件优先，版面文字兜底）/ 全电发票 XML / PDF 文本层（复用零依赖 PDF 解析器，支持中文 ToUnicode）/ CSV / JSON 手工台账；目录递归批量 |
| 查重 | 同号精确重复（DUP_EXACT）· 同销售方+同金额+同日拆票疑似（DUP_SUSPECT）· 同销售方连号预警（CONSECUTIVE） |
| 合规体检 | 抬头一致性（--require-buyer）· 税号格式（18位统一社会信用代码/15位旧税号）· 金额勾稽（不含税+税额=价税合计）· 税率档位 · 未来日期 · 大额预警（--big 阈值） |
| 台账 | 按月 / 按费用类别 / 按销售方三维透视；报销人、期间标记 |
| 导出 | Excel 台账（3 sheet：台账/汇总/问题，零依赖手写 xlsx）· HTML 审计看板（自包含单文件）· Markdown 摘要 · CSV |

## 能力边界

**能做**：电子发票原生数据直读；重复报销确定性检出（可复算）；报销台账多维透视；离线批量处理上千张。
**不能做**：图片/扫描件 OCR；发票真伪联网查验；自动报销单提交；发票开具；税务申报。

## 输入与输出

- 输入：`.ofd` / `.xml`（全电发票数据）/ `.pdf`（电子发票）/ `.csv` / `.json`，文件或目录
- 中间产物：`invoices.json`（统一 IR，见 references/ir-schema.md）、`audit.json`
- 最终产物：`ledger.xlsx`、`dashboard.html`、`summary.md`、`ledger.csv`

## 重要约束

1. **不联网**：全部处理在本地完成，不上传任何发票数据。
2. **可复算**：查重与体检是确定性规则（见 references/audit-rules.md），同输入必同输出，审计结论可追溯。
3. **不臆造**：解析不到的字段保持为空并计入 MISSING 问题，绝不猜测填充。
4. **产物可编辑**：xlsx/CSV/HTML 均为标准格式，可直接二次加工。
5. **PDF 兜底说明**：扫描版 PDF（无文本层）无法提取，会如实报错并提示改走 OCR 技能。

## 参考文档（按需读取）

| 文档 | 内容 | 何时读 |
|---|---|---|
| references/ir-schema.md | 发票统一 IR 字段定义 | 需要对接/二次开发时 |
| references/audit-rules.md | 全部审计规则、级别与参数 | 用户询问"为什么被标记"时 |
| references/usage-examples.md | 5 个典型场景端到端命令 | 首次使用/组合场景时 |

## 与阿拉丁家族联动

- 台账 CSV → `aladin-excel-forge` 深度清洗/透视
- 审计摘要 → `aladin-word-forge` 排版成正式报销说明文档
- 发票 PDF 复杂版式 → `aladin-pdf-forge` 全文提取兜底
