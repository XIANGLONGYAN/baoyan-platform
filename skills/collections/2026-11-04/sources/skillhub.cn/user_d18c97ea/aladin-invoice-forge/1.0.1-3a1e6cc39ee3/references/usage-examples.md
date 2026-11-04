# 典型场景端到端示例

## 场景 1：月底报销——一个文件夹到一份台账

```bash
python scripts/invoice_ingest.py D:/我的发票/2026-07 -o invoices.json --reimburser 张三 --category 差旅
python scripts/invoice_audit.py -i invoices.json -o audit.json --require-buyer 阿拉丁科技 --period 2026-07
python scripts/invoice_report.py -i invoices.json -a audit.json --xlsx 七月台账.xlsx --html 审计看板.html
```
产出：`七月台账.xlsx`（台账/汇总/问题三 sheet）+ 自包含 HTML 看板。

## 场景 2：财务收单——批量查重防重复报销

多名员工发票混在一个目录时，直接全目录导入。DUP_EXACT 命中即同一张发票被两人（或同一人两次）提交：

```bash
python scripts/invoice_ingest.py ./收单箱 -o all.json
python scripts/invoice_audit.py -i all.json -o audit.json
```
看 audit.json 的 `issues` 中 `DUP_EXACT`/`DUP_SUSPECT` 项。

## 场景 3：手工台账合并电子发票

Excel 里已有历史手工记录？导出为 CSV（列名用 发票号码/开票日期/销售方/金额/税额/价税合计），与电子发票目录一起传入：

```bash
python scripts/invoice_ingest.py ./ofd目录 手工台账.csv -o merged.json
```

## 场景 4：抬头合规——防止个人抬头混报

```bash
python scripts/invoice_audit.py -i invoices.json -o audit.json --require-buyer 你的公司关键字
```
非公司抬头的发票会被标 `BUYER_MISMATCH`（中风险）。

## 场景 5：先体验再上手

```bash
python assets/make_demo_invoices.py demo
python scripts/invoice_ingest.py demo -o invoices.json
python scripts/invoice_audit.py -i invoices.json -o audit.json --require-buyer 阿拉丁
python scripts/invoice_report.py -i invoices.json -a audit.json --xlsx ledger.xlsx --html dashboard.html --md summary.md
```
演示集内置 4 类问题（重复/勾稽/拆票/大额），审计应报 6 条问题（高2/中2/低2）。

## 最佳实践

1. **先审计后报销**：把 `dashboard.html` 发给报销人自查，高风险项退回。
2. **抬头关键字**用公司简称（如"阿拉丁"），全称容易因括号全半角差异漏配。
3. **扫描件混入**时 PDF 会报"无文本层"，单独挑出走 OCR 技能后以 CSV 方式并入。

## FAQ

- **Q：支持火车票/机票行程单吗？** A：电子发票（铁路电子客票/航空运输电子客票行程单为全电发票 XML/OFD 形态）可解析；老版纸质票扫描件不支持。
- **Q：几千张会不会慢？** A：纯本地解析，千张量级分钟内完成。
- **Q：数据安全？** A：零联网、零上传，全部产物落在本地目录。
