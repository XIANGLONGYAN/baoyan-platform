---
slug: atool-ocrmypdf
displayName: 扫描件识字工具
version: 1.0.0
summary: 用 OCRmyPDF + Tesseract 把扫描 PDF/图片变成可搜索、可复制的 PDF，重点覆盖中文识别配置、倾斜校正、文本层保留与常见报错处理。
license: MIT
name: atool-ocrmypdf
description: Convert scanned PDFs and images into searchable, copyable PDFs with OCR using OCRmyPDF and Tesseract, optimized for Chinese documents. Use when the user wants to 扫描件转可搜索PDF、识别扫描PDF里的文字、图片PDF变可复制、给扫描件加文字层、PDF中文OCR、提取扫描件文本、批量OCR or make a scanned document searchable.
---

# OCRmyPDF 扫描件转可搜索 PDF

把纯图片型 PDF（扫描件、拍照件）变成**可搜索、可复制文字**的 PDF，或直接抽出全文文本。中文场景已优化（chi_sim 语言包 + 常见坑处理）。

## 何时使用

- 用户拿到扫描 PDF / 拍照 PDF，要求识别文字、可搜索、可复制
- 需要从扫描件提取文本（转 Word、做摘要、翻译）
- 用户提到：OCR、扫描件、图片 PDF、识别不了文字

## 环境准备

```bash
ocrmypdf --version   # 检查

# macOS
brew install ocrmypdf
brew install tesseract-lang          # 全部语言包（含 chi_sim）

# Linux (Debian/Ubuntu)
sudo apt install ocrmypdf tesseract-ocr tesseract-ocr-chi-sim tesseract-ocr-eng

# Windows
winget install UB-Mannheim.TesseractOCR
pip install ocrmypdf
```

确认中文语言包已装：`tesseract --list-langs` 应能看到 `chi_sim`（简体）、`chi_tra`（繁体）。

## 快速上手

```bash
# 1. 中文扫描件 → 可搜索 PDF（最常用）
ocrmypdf -l chi_sim+eng input.pdf output.pdf

# 2. 已有文字层的 PDF 跳过 OCR（只处理纯图片页）
ocrmypdf -l chi_sim+eng --skip-text input.pdf output.pdf

# 3. 提取全文文本（sidecar 模式，不生成新 PDF）
ocrmypdf -l chi_sim+eng --sidecar output.txt input.pdf placeholder.pdf

# 4. 倾斜拍照件：自动纠偏 + 去污点
ocrmypdf -l chi_sim+eng --deskew --clean input.pdf output.pdf

# 5. 覆盖原文件（原地加文字层）
ocrmypdf -l chi_sim+eng --skip-text input.pdf input.pdf
```

`chi_sim+eng` 中英混合识别效果最好；纯繁体文档用 `chi_tra`。

## 配方索引

进阶用法见 references/recipes.md：

- 批量 OCR 整个目录、页码范围、质量调优（oversample）、压缩优化
- 加密 PDF、已有文字层报错、Ghostscript 报错等坑的处理

## 报错速查表

| 报错 | 原因 | 处理 |
| --- | --- | --- |
| `PriorOcrFoundError: page already has text` | 该页已有文字层 | 加 `--skip-text` 或 `--redo-ocr`（重做旧 OCR） |
| `TesseractOpenError` / 语言不存在 | 未装对应语言包 | `brew install tesseract-lang` 或确认 `tesseract --list-langs` |
| Ghostscript 相关错误（9.54 以下） | 版本过旧 | `brew upgrade ghostscript` |
| `EncryptedPdfError` | PDF 有密码 | 先解密（用户授权后用 qpdf --decrypt） |
| `TaggedPDFError` | 标签结构异常 | 加 `--output-type pdf`（默认 pdfa 保守） |
| 中文识别结果乱 | 扫描质量差 | 提高采样 `--oversample 300` + `--deskew` |
| 处理太慢 | 页数多/大文件 | `--jobs 4` 并行 + `--optimize 0` 跳过压缩 |

## 红线

- 解密用户加密 PDF 前必须确认用户拥有该文档的合法使用权
- OCR 结果不保证 100% 准确，给用户交付文本前提示人工校对关键数字、姓名、日期
