# 阿拉丁·智能 PDF 文档工坊 · 支持的 PDF 对象与编码

> 本文件说明解析器支持的 PDF 特性与已知局限，便于排查异常与回答"能不能解析某类 PDF"。

## 已支持

### 结构
- xref 表（传统交叉引用表）与 trailer /Root 定位
- 交叉引用流（cross-reference stream）
- 对象流（object stream，压缩对象）
- 间接对象引用解引用（含嵌套）

### 内容流过滤器（Filter）
- `/FlateDecode`（zlib 解压，主流）
- `/ASCIIHexDecode`
- `/DCTDecode`（JPEG，图片原样导出）
- 其他过滤器（如 ASCII85Decode）当前跳过，保留原始字节

### 字体与中文
- 简单字体（Type1 / TrueType）+ 标准编码（WinAnsiEncoding 等）
- 复合字体 Type0 / Identity-H
- ToUnicode CMap 解码（bfchar / bfrange → Unicode），CID 按 2 字节分组
- 中英文混排阅读顺序按坐标重建

### 抽取能力
- 文本块（坐标 x/y、字号 size、字体 font）
- 表格：坐标聚类单元格 → CSV / Markdown（含页码、表序、行列索引）
- 大纲/书签：Outlines 树（深度 + 标题）
- 图片：内嵌 XObject 导出 PNG（Flate）/ JPG（DCT）

## 已知局限

- **图片型 PDF（扫描件）**：无文本层时本款只能导出图片，无法直接出文字，需先 OCR。
- **复杂版式**：多栏混排、旋转页、跨页表格、嵌套子表，坐标聚类可能需人工微调。
- **非标准编码**：缺 ToUnicode 且非标准编码的字体，可能退化为逐字节映射（乱码风险）。
- **加密 PDF**：标准加密（/Encrypt）暂未实现解密，需先去密。
- **表单字段（AcroForm）**：字段值抽取不在本期范围（仅做内容流文本）。
- **超大文件**：受 Python 内存限制，建议拆页后批量处理。

## 错误与告警

- 解析过程把所有告警写入 `ir["errors"]`（如 FlateDecode 失败、字体缺失），不中断整体流程。
- 批量模式下单文件失败记录在 `manifest.json` 的 `ok:false` 项，整批继续。
