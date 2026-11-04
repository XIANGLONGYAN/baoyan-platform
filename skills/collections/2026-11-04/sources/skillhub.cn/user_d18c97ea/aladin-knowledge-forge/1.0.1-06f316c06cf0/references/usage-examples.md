# 使用场景示例（usage-examples.md）

以下三个场景演示从输入到三件套的完整流程，可在 `samples/` 与 `sample-output/` 中找到对应产物。

## 场景一：多文件混合建库（Markdown + CSV）

**输入**：`samples/notes_sample.md`（3 篇含 `[[双向链接]]` 的笔记）+ `samples/notes_batch.csv`（4 篇批量笔记）

```bash
PY="python3"
$PY scripts/knowledge_ingest.py samples/notes_sample.md samples/notes_batch.csv --out sample-output/ir.json
$PY scripts/knowledge_build.py  sample-output/ir.json  --out sample-output/build.json
$PY scripts/knowledge_report.py sample-output/build.json --outdir sample-output
```

**产物**：`sample-output/kb_dashboard.html`（知识图谱驾驶舱）、`kb_handbook.md`（知识库手册）、`kb_matrix.csv`（全量矩阵）。

**效果**：
- `notes_sample.md` 中 `[[项目管理方法论]]`、`[[如何构建个人知识管理体系]]` 被解析为**显式双向链接**，并在两篇笔记间建立入链/出链。
- 高频主题「项目管理」「知识管理体系」自动聚合成 MOC 内容地图。
- 每篇自动生成 Zettelkasten 原子卡与一句话摘要。

## 场景二：整个笔记目录递归建库

```bash
$PY scripts/knowledge_ingest.py /path/to/my-notes-folder --out ir.json
$PY scripts/knowledge_build.py  ir.json  --out build.json
$PY scripts/knowledge_report.py build.json --outdir out
```

递归收集目录下所有 `.md` / `.txt`，自动去重，适合把长期积累的本地笔记一次性织成知识库。

## 场景三：CSV 批量建库（从 Excel 另存）

表头支持中英别名：`标题,正文` 或 `title,body` / `note,content`。

```bash
$PY scripts/knowledge_ingest.py my_notes.csv --out ir.json
$PY scripts/knowledge_build.py  ir.json --out build.json
$PY scripts/knowledge_report.py build.json --outdir out
```

---

## 最佳实践

1. **先建库再迭代**：第一次跑通后，用 HTML 驾驶舱的「孤立笔记」诊断，把没有连接的碎片手动加 `[[链接]]` 或补充实体，二次运行即可织密图谱。
2. **PARA 校准**：无领域信号的笔记会归「未分类」，可在 `knowledge_build.py` 的 `DOMAIN_KEYWORDS` 中补你自己领域的高频词，提升分类命中。
3. **复习卡导出**：`build.json` 的 `review_cards` 为结构化 JSON，可编写小脚本转成 Anki `.apkg` 或Obsidian 卡片，实现间隔复习闭环。
4. **可复现**：同一输入双跑，`ir.json`/`build.json` 逐字节一致（除 `generated_at` 时间戳），便于版本管理与 diff。

## FAQ

**Q：支持 Word(docx) 吗？**
A：支持。用标准库 `zipfile` 轻量抽取 `word/document.xml` 纯文本，无需安装 python-docx，零依赖。

**Q：双跑为什么会不一样？**
A：仅 `generated_at` 时间戳不同；`records` 与结构化结果是确定性的（按输入顺序、去重键稳定）。

**Q：能直接对接 Obsidian / Notion 吗？**
A：不直接对接账号。但产物兼容：显式 `[[wikilink]]` 与 MOC 导航可直接复制到 Obsidian；CSV 矩阵可被 Notion 导入。

**Q：实体抽取准吗？**
A：中文为启发式最大串锚点分词，命中作提示用，关键事实请以原文核实；专业领域可在脚本中扩展词典提升精度。
