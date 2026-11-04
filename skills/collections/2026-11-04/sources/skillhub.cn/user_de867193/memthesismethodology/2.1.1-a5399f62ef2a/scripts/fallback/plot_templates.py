#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
plot_templates.py — MEM 论文常用图表模板脚本（fallback）
用途：当没有 chart-image / matplotlib 集成时，用本脚本快速出图。
支持：bar  柱状图（权重/频数排序）
      line 折线图（趋势）
      pie  饼图（占比）
      hbar 横向柱状图（长标签）

用法示例：
    python plot_templates.py --type bar  --data weights.csv --output figure1.png
    python plot_templates.py --type line --data trend.csv   --output figure2.png
    python plot_templates.py --type pie  --data ratio.csv   --output figure3.png

CSV 格式要求（自动识别表头）：
    bar/hbar: X列=类别名, Y列=数值（有表头按列名，无表头用前两列）
    line:     X列=时间/类别, Y列=数值
    pie:      X列=类别名, Y列=占比(数值)
    有表头示例：--data weights.csv --x 类别 --y 权重
    无表头示例：--data ratio.csv（默认取第1、2列）

依赖：matplotlib, pandas（如无则按需 pip install）
"""
import argparse
import sys

def main(argv=None):
    parser = argparse.ArgumentParser(description="MEM 论文图表模板")
    parser.add_argument("--type", required=True, choices=["bar", "line", "pie", "hbar"],
                        help="图表类型")
    parser.add_argument("--data", required=True, help="数据 CSV 路径")
    parser.add_argument("--output", required=True, help="输出图片路径（png）")
    parser.add_argument("--title", default="", help="图表标题（可选）")
    parser.add_argument("--xlabel", default="", help="X轴标签（可选）")
    parser.add_argument("--ylabel", default="", help="Y轴标签（可选）")
    parser.add_argument("--x", default="label", help="X 列（有表头时按列名，无表头时用 label/0）")
    parser.add_argument("--y", default="value", help="Y 列（有表头时按列名，无表头时用 value/1）")
    args = parser.parse_args(argv)

    try:
        import matplotlib
        matplotlib.use("Agg")  # 非交互后端，适配服务器
        import matplotlib.pyplot as plt
        import pandas as pd
    except ImportError:
        print("[缺少依赖] matplotlib / pandas")
        print("  用途：绘制通用图表（柱状/散点/趋势等，输出 PNG 位图）")
        print("  安装：pip install matplotlib pandas")
        print("  或  ：python scripts/install_deps.py --install    # 一次把常用依赖装齐")
        print()
        print("  ── 不想装包？改用零依赖替代方案（纯标准库，无需任何第三方库）──")
        print("  python scripts/fallback/industry_charts.py --list")
        print("    可出 16 类图：控制图(含八条判异准则)/过程能力/计数型 p·np·c·u·z /")
        print("    MSA·GR&R / Pareto / S曲线 / 甘特 / IPA / 雷达 / 燃尽图 / 运行图 / 趋势线")
        print("  示例：python scripts/fallback/industry_charts.py --type pareto -d 数据.csv -o out.svg")
        print("  说明：输出 SVG（矢量、可编辑），行业特征比通用柱状图更强，论文里更耐看")
        return 2

    # 读取数据：自动识别表头（判断首行是否像列名）。
    # - 有表头：首行含非数值项（如"项目类别"）→ 按列名读
    # - 无表头两列：首行全是数值 → 无表头读（第一列类别、第二列数值）
    df = None
    try:
        raw = pd.read_csv(args.data, header=None, encoding="utf-8-sig")
        first_row = raw.iloc[0]
        def _is_num(x):
            try:
                float(str(x).strip())
                return True
            except (ValueError, TypeError):
                return False
        has_header = not all(_is_num(x) for x in first_row)
        if has_header:
            # 首行是列名 → 按表头读
            df = pd.read_csv(args.data, encoding="utf-8-sig")
        else:
            # 无表头 → 两列
            df = pd.read_csv(
                args.data, header=None, names=["label", "value"],
                encoding="utf-8-sig")
    except Exception:
        df = None
    if df is None:
        df = pd.read_csv(args.data, header=None, names=["label", "value"], encoding="utf-8-sig")
    df = df.dropna()

    # 选择 X/Y 列
    x_col = args.x if args.x in df.columns else ("label" if "label" in df.columns else df.columns[0])
    y_col = args.y if args.y in df.columns else ("value" if "value" in df.columns else None)
    # 兜底：Y 列未匹配时取第一个数值列
    if y_col is None or y_col not in df.columns:
        cols = df.columns.tolist()
        for c in cols:
            if pd.api.types.is_numeric_dtype(df[c]):
                y_col = c
                break
        else:
            y_col = cols[1] if len(cols) > 1 else cols[0]
    labels = df[x_col].astype(str).tolist()
    values = df[y_col].astype(float).tolist()

    # 配置中文字体（可选，若系统有）
    try:
        plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "SimHei", "Microsoft YaHei", "WenQuanYi Zen Hei"]
        plt.rcParams["axes.unicode_minus"] = False
    except Exception:
        pass

    fig, ax = plt.subplots(figsize=(8, 5))

    if args.type in ("bar", "hbar"):
        ax.bar(labels, values) if args.type == "bar" else ax.barh(labels, values)
        if args.type == "bar":
            ax.set_xticks(range(len(labels)))
            ax.set_xticklabels(labels, rotation=30, ha="right")
    elif args.type == "line":
        ax.plot(range(len(labels)), values, marker="o")
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=30, ha="right")
    elif args.type == "pie":
        ax.pie(values, labels=labels, autopct="%1.1f%%", startangle=90)
        ax.axis("equal")

    if args.title:
        ax.set_title(args.title)
    if args.xlabel:
        ax.set_xlabel(args.xlabel)
    if args.ylabel:
        ax.set_ylabel(args.ylabel)

    fig.tight_layout()
    fig.savefig(args.output, dpi=200)
    print(f"[OK] 图表已生成: {args.output}（类型: {args.type}）")

if __name__ == "__main__":
    sys.exit(main())
