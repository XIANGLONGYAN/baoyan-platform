# 简历 QA

本目录保存内部主张映射、审查结果、渲染报告、文本提取、面试风险检查和交付清单。不得在公开 QA 报告中放入原始私人材料或真实身份证明。

只有当前 HTML 及其导出的 PDF 实际通过事实、视觉、占用率、页数、字体和文本提取检查时，才可标记为最终版本。

QA 必须绑定准确交付版本：

```text
qa/<target-id>/v001/
  qa-report.md
  extracted-text.txt
  rendered-pages/
```

QA 报告必须与 `deliverables/<target-id>/v001/manifest.json` 中的 HTML/PDF SHA-256 一致；文件发生任何变化，旧 QA 立即失效。
