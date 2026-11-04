# 进阶配方

## 批量 OCR 一个目录

```bash
# macOS/Linux：逐个处理，保留目录结构
find scans -name "*.pdf" -print0 | while IFS= read -r -d '' f; do
  ocrmypdf -l chi_sim+eng --skip-text --deskew "$f" "out/$f" && echo "OK: $f"
done
```

机器多核时加 `--jobs $(sysctl -n hw.ncpu)`（macOS）或 `-j $(nproc)`（Linux）并行页处理。

## 页码范围与选择性处理

```bash
# 只 OCR 第 1-10 页
ocrmypdf --pages 1-10 -l chi_sim+eng in.pdf out.pdf

# 自动旋转方向错误的页（横放/倒置的扫描页）
ocrmypdf --rotate-pages --deskew -l chi_sim+eng in.pdf out.pdf
```

## 质量调优

| 场景 | 参数 |
| --- | --- |
| 低分辨率扫描（<200dpi） | `--oversample 300` 先放大再识别，中文提升明显 |
| 纸张发黄/有底色 | `--remove-background` 去背景色 |
| 模糊/复印噪声 | `--clean`（依赖 unpaper）+ `--deskew` |
| 图片很清楚只要速度 | `--oversample 0 --optimize 0` |

## 输出体积优化

```bash
# 无损压缩（默认 optimize=1）；JBIG2 编码黑白页更小（需 jbig2enc）
ocrmypdf --optimize 3 --jbig2 in.pdf out.pdf

# 精确控制图片压缩质量
ocrmypdf --image-dpi 200 --jpeg-quality 75 in.pdf out.pdf
```

## 文本提取与后处理

```bash
# sidecar 文本 + 同时保留原 PDF
ocrmypdf -l chi_sim+eng --sidecar text.txt --skip-text in.pdf in.pdf

# 每页文本用换页符分隔，方便按页切分
# （text.txt 中的 \f 即页边界）
```

拿到文本后可直接进入摘要/翻译/结构化流程。

## 已有文字层的三种策略

| 策略 | 命令 | 适用 |
| --- | --- | --- |
| 跳过已有文字的页 | `--skip-text` | 混合型 PDF（部分页是扫描） |
| 重做旧的坏文字层 | `--redo-ocr` | 之前 OCR 质量差、文字不可选中/乱码 |
| 不管不顾全部重做 | `--force-ocr` | 整份都是需要重识别的（会把文字层页栅格化，慎用） |

## 其他坑

- **输出是 PDF/A**：默认 `--output-type pdfa`，归档友好；某些老阅读器兼容差时改 `--output-type pdf`
- **双栏排版识别顺序乱**：Tesseract 对分栏支持一般，关键文档考虑配合版面分析更强的工具（如 MinerU/PaddleOCR）
- **印章、手写体**：识别率低属正常，不要静默丢弃，提示用户人工核对
- **进度没反应**：大文件 OCR 一页可能要数秒，属正常；可用 `--jobs` 提速
