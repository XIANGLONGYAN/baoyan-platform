#!/bin/bash
# 法律科技实务工具 · 维护者陆凌燕律师（北京德恒·无锡）
# © 2024-2026 陆凌燕（北京德恒（无锡）律师事务所）. Licensed under MIT.
# render_preview.sh — 把 pptx 渲染成指定页的 PNG，供目检（换行 / 出界 / 重叠）
#
# 用法:
#   render_preview.sh <pptx> <输出目录> [起页] [止页] [dpi]
#   render_preview.sh out.pptx /tmp/prev 76 76 80
#
# 为什么每次都要 pkill + 独立 UserInstallation:
#   不带独立 profile 时，同机并发的 soffice 实例会抢同一个配置目录，
#   表现为「转换静默失败 / 卡住 / 产出 0 字节」—— 极易被误判成文件损坏
#   （实测 XML 全合法、testzip() 通过，纯粹是实例冲突）。
#   同一页连渲两次结果也可能不同：看到「重叠 / 删除线 / 文字消失」先重渲再判断，
#   不要据此改版面。
#
# 注意:
#   * 中文会回退到衬线体、字宽与微软雅黑略有差异 → 只判断换行/出界/重叠，
#     不据此改字体和字号
#   * 重新生成 pptx 后本脚本会先删旧 PDF 与旧 PNG，避免目检看到旧图
#   * 判断「版面缺陷归属」时，原始备份与改后文件用同一 profile 各渲一次对比
#
# 输出: <输出目录>/<basename>.pdf 与 p-*.png；退出码非 0 表示渲染失败
set -uo pipefail

PPTX="${1:-}"
OUT="${2:-}"
FIRST="${3:-}"
LAST="${4:-}"
DPI="${5:-80}"

if [ -z "$PPTX" ] || [ -z "$OUT" ]; then
  sed -n '2,20p' "$0"
  exit 1
fi
if [ ! -f "$PPTX" ]; then
  echo "✗ 找不到文件：$PPTX"
  exit 1
fi

SOFFICE="/Applications/LibreOffice.app/Contents/MacOS/soffice"
if [ ! -x "$SOFFICE" ]; then
  echo "✗ 未安装 LibreOffice：$SOFFICE"
  exit 1
fi

mkdir -p "$OUT"
BASE=$(basename "$PPTX")
STEM="${BASE%.*}"

pkill -f soffice 2>/dev/null
sleep 1

rm -f "$OUT/$STEM.pdf" "$OUT"/p-*.png

"$SOFFICE" --headless -env:UserInstallation=file:///tmp/lo_profile \
  --convert-to pdf --outdir "$OUT" "$PPTX" >/dev/null 2>&1

if [ ! -s "$OUT/$STEM.pdf" ]; then
  echo "✗ 转 PDF 失败或产出 0 字节：$OUT/$STEM.pdf"
  echo "  → 先 pkill -f soffice 再重试；仍失败才怀疑文件本身"
  exit 2
fi

if [ -n "$FIRST" ] && [ -n "$LAST" ]; then
  pdftoppm -png -r "$DPI" -f "$FIRST" -l "$LAST" "$OUT/$STEM.pdf" "$OUT/p"
else
  pdftoppm -png -r "$DPI" "$OUT/$STEM.pdf" "$OUT/p"
fi

N=$(ls -1 "$OUT"/p-*.png 2>/dev/null | wc -l | tr -d ' ')
if [ "$N" = "0" ]; then
  echo "✗ 未生成任何 PNG（检查起止页是否超出范围）"
  exit 3
fi

echo "✓ 已渲染 $N 页 → $OUT"
ls -1 "$OUT"/p-*.png | head -40
