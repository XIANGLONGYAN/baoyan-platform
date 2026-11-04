# 数据契约（aladin.chart/v1）

本技能以标准化中间层 IR（Intermediate Representation）贯通「接入 → 分析 → 报告」三步。
下游技能（如仪表盘、报告生成）可直接消费本契约，无需重新解析原始文件。

## 输入 IR：`_chart_ir.json`（由 chart_ingest.py 产出）

```json
{
  "schema": "aladin.chart/v1",
  "source": {
    "type": "csv | tsv | json | xlsx",
    "path": "原始文件路径",
    "encoding": "探测到的编码（utf-8 / gbk / gb18030 / xlsx）",
    "row_count": 数据行数,
    "col_count": 列数
  },
  "columns": [
    {
      "name": "列名",
      "dtype": "num | str",
      "role": "measure | category",
      "missing": 缺失单元格数
    }
  ],
  "rows": [ { "列名": "原始字符串值", ... }, ... ],
  "meta": { "deterministic": true }
}
```

- 数值列（`dtype=num`）判定标准：该列 ≥80% 非空单元格可被解析为数字（自动剥离 `,` `¥` `%` `万` `亿` 等）。
- 编码自适应：UTF-8 → GBK → GB18030 顺序探测，Excel 另存 CSV 中文不乱码。

## 分析产物：`_chart_build.json`（由 chart_build.py 产出）

```json
{
  "schema": "aladin.chart/v1",
  "shape": "category+measures | scatter | index+measure | frequency",
  "profile": [ { "name","dtype","missing","missing_pct","min","max","mean","std","outliers" } ],
  "recommendations": [ { "type","title","reason","priority" } ],
  "charts": [ { "id","type","title","reason","svg" } ],
  "score": { "value": 0-100, "grade": "A|B|C|D", "issues": [ {"level":"P0|P1|P2","msg"} ] },
  "data_matrix": { "columns": [...], "rows": [[...]] }
}
```

## 报告产物（由 chart_report.py 产出）

| 文件 | 说明 |
|------|------|
| `chart_dashboard.html` | 自包含看板（评分环 + 全部图表 + 数据表 + 体检 + 选型建议），双击即看 |
| `chart_N_<type>.svg` | 每张图独立矢量文件，可直接插入 PPT / Word / 网页 |
| `chart_data.csv` | UTF-8-SIG 数据矩阵，Excel 直开无乱码 |
| `chart_profile.csv` | 列级体检表（缺失 / 极值 / 均值 / 标准差 / 异常值） |

## 契约稳定性

- 同输入 → 同输出（列序、行序稳定，产物不含时间戳），结果可复现、可审计。
- `schema` 字段用于校验版本；下游消费前应先核对 `schema == "aladin.chart/v1"`。
