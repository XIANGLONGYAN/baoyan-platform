# 阿拉丁·智能 PDF 文档工坊 · 使用场景示例

> 所有示例均基于纯本地零依赖脚本，离线可跑。把 `<SKILL>` 替换为技能目录绝对路径。

## 场景 1：合同解析 → 关键条款结构化

**需求**：把一份 20 页的采购合同 PDF 转成可检索的结构化文本，并抽出所有表格（如价款表、交付时间表）。

```bash
PY="C:/Users/adam/.workbuddy/binaries/python/versions/3.13.12/python.exe"
SKILL="<SKILL>"
"$PY" "$SKILL/scripts/pdf_ingest.py" --pdf "./contract.pdf" --out ./build
"$PY" "$SKILL/scripts/pdf_extract.py" --ir ./build/contract_ir.json --out ./build --source-name contract
"$PY" "$SKILL/scripts/pdf_report.py" --ir ./build/contract_ir.json --structure ./build/structure.json --out ./build --source-name contract
```

**产出**：`document.md`（按条款顺序重排的正文）、`tables.csv`（价款/时间表）、`knowledge.json`（章节=条款标题）。
**最佳实践**：把 `knowledge.json` 直接喂给 omni-note-forge 生成"合同要点"知识卡片。

## 场景 2：论文解析 → 引用与图表抽取

**需求**：把一篇 PDF 论文提取出正文、所有表格、以及内嵌的图表图片，用于做文献综述。

```bash
"$PY" "$SKILL/scripts/pdf_ingest.py" --pdf "./paper.pdf" --out ./build
"$PY" "$SKILL/scripts/pdf_extract.py" --ir ./build/paper_ir.json --out ./build --source-name paper
# 图片已落在 ./build/paper_assets/（PNG/JPG）
```

**最佳实践**：`paper_assets/` 里的图可直接插入笔记；`structure.json` 的章节层级可对照论文目录核对。

## 场景 3：发票/报销单批量提取

**需求**：一个目录里几百张发票 PDF，逐张抽出金额表格与抬头。

```bash
"$PY" "$SKILL/scripts/pdf_ingest.py" --dir "./invoices" --out ./build
# 随后对每张 *_ir.json 跑 pdf_extract + pdf_report，或写个循环批量处理
```

**最佳实践**：单文件解析失败只记 `errors`、不中断整批；最后统一看 `manifest.json` 排查失败项。

## 场景 4：批量简历解析 → 人才库结构化

**需求**：HR 收到一批简历 PDF，想抽出每段工作经历与技能表格，汇入人才库。

```bash
"$PY" "$SKILL/scripts/pdf_ingest.py" --dir "./resumes" --out ./build
"$PY" "$SKILL/scripts/pdf_extract.py" --ir ./build/<name>_ir.json --out ./build --source-name <name>
```

**最佳实践**：中文简历走 Type0/Identity-H + ToUnicode 解码，不乱码；`document.md` 可直接交给后续模型做实体抽取。

---

## 常见问题 FAQ

**Q1：扫描件（图片型 PDF）能解析出文字吗？**
A：本款做的是**字体编码解析**，不是图像识别。若 PDF 内页是图片（无文本层），需先用 OCR 引擎识别成文本层 PDF，再喂入本款；内嵌的图片本身（如图表）会原样导出 PNG/JPG。

**Q2：中文乱码怎么办？**
A：优先走 ToUnicode CMap 解码；若 PDF 未带 ToUnicode，会退化为逐字节映射（可能需人工校正）。智能摘要这一步由 Hy3 基于实际提取内容生成，不会编造。

**Q3：需要联网或装库吗？**
A：不需要。三脚本仅用 Python 标准库，完全离线。

**Q4：表格识别不准？**
A：复杂多栏/旋转/嵌套表格可能需人工微调。表格以"坐标聚类单元格"方式抽取，普通规整表格准确率很高。

**Q5：多大的 PDF 能处理？**
A：纯 Python 解析，受内存限制；常规几十页到几百页文档流畅。超大文档建议拆页后批量。
