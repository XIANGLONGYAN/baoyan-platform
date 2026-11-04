"""
figure_checker.py — 图表质量自检（程序化，零 LLM token）

检查学术论文图表是否符合期刊规范。

用法:
    python figure_checker.py --dir figures/
    python figure_checker.py --file figures/figure1.png
    python figure_checker.py --file figures/figure1.png --min-dpi 300 --min-width 1200

检查维度:
    1. DPI ≥ 300（默认）
    2. 图片宽度 ≥ 1200px（默认）
    3. 文件格式为 PNG 或 TIFF
    4. 文件大小 ≤ 10MB
    5. 灰度检查（RGB 方差低 = 灰度风格）

依赖: Pillow (PIL)
"""

import sys
import os
import argparse
import glob
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    print("❌ 需要安装 Pillow: pip install Pillow", file=sys.stderr)
    sys.exit(1)


# ═══════════════════════════════════════════════
# 检查函数
# ═══════════════════════════════════════════════

def check_single_figure(filepath, min_dpi=300, min_width=1200, max_size_mb=10):
    """
    对单个图片文件执行全部检查。
    返回 {path, checks: [{name, passed, detail}], all_passed}。
    """
    path = Path(filepath)
    result = {
        "path": str(path),
        "filename": path.name,
        "checks": [],
        "all_passed": True,
    }

    def _add(name, passed, detail):
        result["checks"].append({"name": name, "passed": passed, "detail": detail})
        if not passed:
            result["all_passed"] = False

    # 1. 文件存在
    if not path.exists():
        _add("文件存在", False, f"文件不存在: {path}")
        return result

    # 2. 文件格式
    ext = path.suffix.lower()
    valid_formats = {'.png', '.tiff', '.tif'}
    _add("文件格式",
         ext in valid_formats,
         f"格式: {ext}（{'支持' if ext in valid_formats else '建议 PNG/TIFF'}）")

    # 3. 文件大小
    size_bytes = path.stat().st_size
    size_mb = size_bytes / (1024 * 1024)
    _add("文件大小",
         size_mb <= max_size_mb,
         f"{size_mb:.1f} MB（上限 {max_size_mb} MB）")

    # 4. 读取图片
    try:
        img = Image.open(filepath)
    except Exception as e:
        _add("可读性", False, f"无法读取图片: {e}")
        return result

    _add("可读性", True, f"模式: {img.mode}, 大小: {img.size[0]}×{img.size[1]}")

    # 5. DPI
    dpi_info = img.info.get("dpi", (0, 0))
    if isinstance(dpi_info, tuple) and len(dpi_info) >= 2:
        dpi = max(dpi_info[0], dpi_info[1])
    elif isinstance(dpi_info, (int, float)):
        dpi = dpi_info
    else:
        dpi = 0

    if dpi > 0:
        _add("DPI", dpi >= min_dpi - 0.5, f"{dpi:.0f} DPI（最低 {min_dpi}）")
    else:
        _add("DPI", False, f"无 DPI 元信息（建议用 dpi=({min_dpi},{min_dpi}) 参数保存）")

    # 6. 图片宽度
    width = img.size[0]
    _add("图片宽度",
         width >= min_width,
         f"{width}px（最低 {min_width}px）")

    # 7. 灰度检查（学术论文建议灰度配色）
    # 抽样检查像素颜色方差
    if img.mode in ('RGB', 'RGBA'):
        # 缩放到小图以加速
        thumb = img.copy()
        thumb.thumbnail((100, 100))
        if thumb.mode == 'RGBA':
            thumb = thumb.convert('RGB')

        pixels = list(thumb.getdata())
        if pixels:
            # 计算每个像素的 R-G, R-B, G-B 差异
            color_diffs = []
            for r, g, b in pixels:
                diff = abs(r - g) + abs(r - b) + abs(g - b)
                color_diffs.append(diff)
            avg_diff = sum(color_diffs) / len(color_diffs)

            # 平均差异 < 30 视为灰度风格
            is_gray = avg_diff < 30
            _add("灰度配色",
                 is_gray,
                 f"平均色差: {avg_diff:.1f}（{'灰度风格 ✓' if is_gray else '含彩色，请确认期刊是否接受'}）")
    elif img.mode in ('L', 'LA'):
        _add("灰度配色", True, "纯灰度图片")

    img.close()
    return result


# ═══════════════════════════════════════════════
# 报告输出
# ═══════════════════════════════════════════════

def print_report(results):
    """打印检查报告。"""
    total = len(results)
    passed = sum(1 for r in results if r["all_passed"])

    print("=" * 60)
    print("📊 图表质量检查报告")
    print("=" * 60)
    print(f"  检查文件: {total} 个 | 通过: {passed} 个 | 问题: {total - passed} 个\n")

    for r in results:
        icon = "✅" if r["all_passed"] else "❌"
        print(f"{icon} {r['filename']}")
        for c in r["checks"]:
            c_icon = "  ✅" if c["passed"] else "  🔴"
            print(f"  {c_icon} {c['name']}: {c['detail']}")
        print()

    print("=" * 60)
    if passed == total:
        print("🎉 所有图表检查通过")
    else:
        print(f"⚠️ {total - passed} 个图表有问题需处理")
    print("=" * 60)

    return passed == total


# ═══════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="图表质量自检工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dir", help="检查目录下所有图片")
    group.add_argument("--file", help="检查单个图片文件")

    parser.add_argument("--min-dpi", type=int, default=300, help="最低 DPI（默认 300）")
    parser.add_argument("--min-width", type=int, default=1200, help="最低宽度 px（默认 1200）")
    parser.add_argument("--max-size-mb", type=float, default=10, help="最大文件大小 MB（默认 10）")
    parser.add_argument("--output", default=None, help="JSON 报告输出路径")

    args = parser.parse_args()

    # 收集文件
    files = []
    if args.file:
        files = [args.file]
    elif args.dir:
        for ext in ('*.png', '*.tif', '*.tiff', '*.jpg', '*.jpeg'):
            files.extend(glob.glob(os.path.join(args.dir, ext)))
        if not files:
            print(f"⚠️ 目录 {args.dir} 中未找到图片文件")
            sys.exit(0)

    # 执行检查
    results = []
    for f in sorted(files):
        r = check_single_figure(f,
                                min_dpi=args.min_dpi,
                                min_width=args.min_width,
                                max_size_mb=args.max_size_mb)
        results.append(r)

    # 输出
    all_ok = print_report(results)

    if args.output:
        import json
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(
            json.dumps(results, indent=2, ensure_ascii=False),
            encoding="utf-8")
        print(f"\nJSON 报告已写入: {args.output}")

    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
