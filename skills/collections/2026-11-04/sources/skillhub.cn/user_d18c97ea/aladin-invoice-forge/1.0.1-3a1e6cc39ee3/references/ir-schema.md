# 发票统一 IR 字段定义（invoices.json）

```json
{
  "count": 6,
  "invoices": [
    {
      "file": "inv_24312000000101.ofd",
      "format": "ofd | xml | pdf | csv | json",
      "invoice_type": "电子发票（普通发票）",
      "invoice_no": "24312000000101",
      "invoice_code": "144032209110（全电发票可为空）",
      "date": "2026-07-03（统一 YYYY-MM-DD）",
      "buyer_name": "购买方名称（报销抬头）",
      "buyer_tax_id": "购方统一社会信用代码",
      "seller_name": "销售方名称",
      "seller_tax_id": "销方统一社会信用代码",
      "amount": 566.04,
      "tax": 33.96,
      "total": 600.0,
      "total_cn": "陆佰元整（可空）",
      "items": [{"name": "住宿服务", "amount": 566.04, "tax_rate": "6%"}],
      "reimburser": "报销人（--reimburser 或 CSV 列）",
      "category": "费用类别（--category 或 CSV 列）"
    }
  ],
  "errors": ["文件级解析错误列表"]
}
```

## 字段来源优先级

1. **OFD**：`Doc_0/Attachs/original_invoice.xml` 结构化附件（最可靠）→ 页面 `TextCode` 版面文字正则兜底
2. **XML**：全电发票数据文件，按标签本地名匹配（InvoiceNumber/IssueDate/BuyerName/... 与税务局中文标签 fphm/kprq/gmfmc 均兼容）
3. **PDF**：文本层提取（含中文 ToUnicode CMap 解码）→ 正则抽取字段
4. **CSV/JSON**：列名别名映射（发票号码/号码/invoice_no 等，见 invoice_ingest.py `CSV_ALIAS`）

## 勾稽补全

金额三元组（amount/tax/total）任缺其一时自动按 `total = amount + tax` 推算补全；三者齐备但不平时不修改、只报 AMOUNT_BALANCE 问题。
