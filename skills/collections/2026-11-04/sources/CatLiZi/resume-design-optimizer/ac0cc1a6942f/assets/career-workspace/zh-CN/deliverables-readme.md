# 交付版本

按目标和版本把 HTML 与 PDF 放在同一目录：

```text
deliverables/<target-id>/v001/
  resume.html
  resume.pdf
  manifest.json
```

manifest 记录目标 ID、来源草稿修订、构建时间、HTML/PDF 的 SHA-256、模板/页面配置、事实门禁状态和对应 QA 目录。已交付的 `vNNN` 不得原地替换；内容变化必须新建版本。任一哈希变化都会让旧 QA 失效。
