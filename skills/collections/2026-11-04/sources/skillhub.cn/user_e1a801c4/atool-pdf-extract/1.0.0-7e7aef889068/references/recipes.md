# 进阶配方

## pdftotext 参数精讲

| 参数 | 用途 |
| --- | --- |
| `-layout` | 保留物理版面（多栏、表格对齐），**默认带上** |
| `-raw` | 按内容流原始顺序（有的扫描 OCR-PDF 版面更对） |
| `-f N -l M` | 页码范围 |
| `-enc UTF-8` | 输出编码（默认 UTF-8，一般不用动） |
| `-nopgbrk` | 不要页分隔符 `\f`（按页切分时反而要保留） |

按页分隔处理：输出里的 `\f` 是页边界，`awk` 按 `\f` split 可做逐页统计（每页字数、定位关键词在哪页）。

```bash
pdftotext in.pdf - | awk -v RS='\f' '/关键词/{print "第 " NR " 页命中"}'
```

## 文档信息全景（pdfinfo）

```bash
pdfinfo in.pdf
# 重点字段：Pages 页数 / Encrypted 是否加密 / Page size 尺寸
# Title/Author/Creator 元数据（隐私清理对象）
```

批量清单：

```bash
for f in *.pdf; do
  echo "== $f: $(pdfinfo "$f" 2>/dev/null | grep '^Pages' )"
done
```

## pdftoppm 输出控制

```bash
pdftoppm -png -r 150 -f 2 -l 4 in.pdf pg     # 指定页范围
pdftoppm -jpeg -r 100 in.pdf p                # jpeg 更省空间
pdftoppm -png -r 300 in.pdf hi                # 印刷级 300dpi
```

dpi 选择经验：屏幕预览 100-120；OCR 输入 300；打印 300。

## PDF 全文检索（不落盘直接搜）

```bash
# 多文件找关键词在哪个 PDF 哪一页
for f in *.pdf; do
  pdftotext "$f" - 2>/dev/null | awk -v RS='\f' -v file="$f" '/违约金/{print file" 第"NR"页"}'
done
```

文献多时这比开阅读器搜快得多；配合 rg 可直接 `pdftotext in.pdf - | rg -C2 关键词` 看上下文。

## 与其他 PDF 技能的分工

| 需求 | 工具 |
| --- | --- |
| 抽文字/页面转图/看信息 | 本技能（poppler） |
| 合并/拆分/抽页/结构操作 | PDF 工具箱（pdfcpu） |
| 扫描件识别（无文字层） | OCR 类技能 |
| 格式互转（md/docx/pdf） | 文档转换类技能（Pandoc） |

典型长链路：`pdfinfo` 看结构 → `pdftotext -layout` 抽文 → 有内容直接用 / 无内容 `pdftoppm` + OCR → 文本接摘要/翻译。
