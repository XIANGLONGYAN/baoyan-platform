---
slug: atool-pdf-extract
displayName: PDF 文字提取预览助手
version: 1.0.0
summary: 从 PDF 提取文字（按页/保留版面）、查看文档信息、把页面转成 PNG 预览图，基于开源项目 poppler，配合搜索与 OCR 流程使用。
license: MIT
name: atool-pdf-extract
description: Extract text from PDFs (per-page, layout-preserving), read PDF metadata and render pages to PNG previews with poppler-utils. Use when the user wants to 提取PDF文字、PDF转文本、按页提取PDF、PDF转图片、生成PDF预览图、查看PDF信息、从PDF复制文字失败 or extract text/images from PDF files.
---

# PDF 文字提取预览助手

poppler 工具集（基于开源项目 poppler）：**pdftotext 抽文字、pdfinfo 看信息、pdftoppm 页面转图片**。是「把 PDF 变成可处理文本/图片」的基础设施——提取后的文本直接接搜索、翻译、摘要流程。

## 何时使用

- 从 PDF 里抽全文或某几页的文字，喂给后续处理（摘要/翻译/搜索）
- PDF 复制文字失败/乱码，想要干净的文本
- 把 PDF 页面转成图片（预览、OCR 前置、做缩略图）
- 查看 PDF 页数/作者/是否加密等元信息

## 环境准备

```bash
pdftotext -v 2>&1 | head -1   # 检查

# macOS
brew install poppler

# Linux
sudo apt install poppler-utils

# Windows
winget install poppler    # 或从 poppler-windows 社区构建下载
```

## 快速上手

```bash
# 1. 全文提取（中文 PDF 直接支持，输出 UTF-8）
pdftotext 报告.pdf 报告.txt

# 2. 保留版面布局（多栏 PDF 强烈建议，否则文字顺序乱）
pdftotext -layout 报告.pdf 报告.txt

# 3. 只提取第 3-5 页
pdftotext -f 3 -l 5 报告.pdf 章节.txt

# 4. 输出到 stdout（管道接下游，如搜索）
pdftotext 报告.pdf - | grep -n "金额"

# 5. 看文档信息（页数/标题/作者/是否加密）
pdfinfo 报告.pdf

# 6. 页面转 PNG 预览图（150dpi，够清晰）
pdftoppm -png -r 150 报告.pdf page      # 生成 page-1.png, page-2.png...
pdftoppm -png -f 1 -l 1 -r 200 报告.pdf cover    # 只要第一页封面

# 7. 提取内嵌图片（原分辨率）
pdfimages -png 报告.pdf img/img         # 生成 img/img-000.png...
```

## 高频场景配方

### PDF → 干净文本 → 搜索/摘要流水线

```bash
pdftotext -layout in.pdf - | sed 's/[[:space:]]\+/ /g' > clean.txt
# 之后：grep 查关键词 / 喂给摘要工具 / wc -w 看字数
```

### 判断「要不要走 OCR」

```bash
pdftotext in.pdf - | head -c 200
# 输出正常文字 → 文字版 PDF，直接用
# 输出空/乱码  → 扫描件，转走 OCR 流程（先 pdftoppm 转图再识别）
```

这是 PDF 处理的分叉路口：**先 pdftotext 试一下，再决定要不要 OCR**，能省大量时间。

### 批量转换一个目录

```bash
for f in *.pdf; do pdftotext -layout "$f" "${f%.pdf}.txt" && echo "OK $f"; done
```

### 页面转图后再合成（PDF 预览长图）

```bash
pdftoppm -png -r 80 in.pdf p            # 低分辨率逐页转图
magick p-*.png -append preview.png      # ImageMagick 纵向拼接成一张长图
```

## 报错速查表

| 报错/现象 | 原因 | 处理 |
| --- | --- | --- |
| 提取出的文本是空 | 扫描件无文字层 | 转 OCR 流程（pdftoppm 转图 → OCR 技能） |
| 文字顺序错乱 | 多栏/表格版面 | 加 `-layout`；表格类再试 `-raw` |
| `Incorrect password` | 有密码 | 让用户提供密码解除加密（poppler 工具不破解） |
| 中文乱码 | 字体内嵌异常 | pdftotext 一般正常；乱码转 `pdftoppm` 转图 OCR |
| `Syntax Error` 但仍输出 | PDF 局部损坏 | 结果可用就继续；重要的用 pdfcpu validate 深查 |
| pdftoppm 输出文件名无序号 | 页数个位数 | 实际有补零；按 glob 排序处理即可 |
| 提取的图片是 CMYK 偏色 | 印刷源 PDF | `pdfimages -png` 加 `-j` 按原格式导出后转色 |

## 红线

- 提取的文本可能含个人信息/财务数据，交付前按需脱敏
- 扫描件走 OCR 时提醒用户：识别结果要人工核对关键数字与姓名
