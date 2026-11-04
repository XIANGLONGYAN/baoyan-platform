#!/usr/bin/env python3
"""
data_analysis.py v2 - 通用论文数据分析脚本

输入：任意 CSV 文件 + 数值列名
输出：描述统计 + Pearson 相关矩阵 + 回归 + Cohen's d + Markdown 报告

升级 v1 → v2：
- 通用化（任意 CSV，不再硬编码字段）
- 自动识别数值列
- 自动选目标变量（与最多变量相关的列）
- 输出相关性热力图（PNG）

用法：
    python data_analysis.py --input data.csv
    python data_analysis.py --input data.csv --target 延期天数 --output report.md
    python data_analysis.py --demo
"""
import csv
import statistics
import math
import os
import argparse
import json
from collections import defaultdict

# 可选依赖：matplotlib（没装时跳过图）
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    # 中文字体（跨平台候选：Linux/macOS/Win）——避免中文列名出方框
    plt.rcParams["font.sans-serif"] = [
        "Noto Sans CJK SC", "Microsoft YaHei", "SimHei", "PingFang SC",
        "WenQuanYi Zen Hei", "Arial Unicode MS"
    ]
    plt.rcParams["axes.unicode_minus"] = False
    HAS_MPL = True
except ImportError:
    HAS_MPL = False


# ============ 统计函数 ============

def read_csv(path):
    """读 CSV → list of dict"""
    with open(path, 'r', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def detect_numeric_columns(data, min_unique=3):
    """自动检测数值列（至少 N 个不同值）"""
    if not data:
        return []
    columns = list(data[0].keys())
    numeric = []
    for col in columns:
        vals = []
        for row in data:
            v = row.get(col, '').strip()
            try:
                vals.append(float(v))
            except (ValueError, TypeError):
                vals.append(None)
        # 至少 80% 数值 + min_unique 个不同值
        valid = [v for v in vals if v is not None]
        if len(valid) >= 0.8 * len(vals) and len(set(valid)) >= min_unique:
            numeric.append(col)
    return numeric


def desc_stats(vals):
    """单变量描述统计"""
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return {
        'N': len(vals),
        'mean': round(statistics.mean(vals), 3),
        'std': round(statistics.stdev(vals), 3) if len(vals) > 1 else 0,
        'min': min(vals),
        'max': max(vals),
        'median': round(statistics.median(vals), 3),
    }


def pearson(x, y):
    """Pearson 相关系数 + t 值"""
    n = len(x)
    if n < 3:
        return 0, 0, n
    mx, my = sum(x)/n, sum(y)/n
    sx = math.sqrt(sum((xi-mx)**2 for xi in x))
    sy = math.sqrt(sum((yi-my)**2 for yi in y))
    sxy = sum((xi-mx)*(yi-my) for xi, yi in zip(x, y))
    r_val = sxy / (sx * sy) if sx*sy > 0 else 0
    t_val = r_val * math.sqrt((n-2)/(1-r_val**2)) if abs(r_val) < 1 else float('inf')
    return round(r_val, 4), round(t_val, 2), n


def linear_regression(x, y):
    """最小二乘回归 y = a + b*x"""
    n = len(x)
    mx, my = sum(x)/n, sum(y)/n
    sxx = sum((xi-mx)**2 for xi in x)
    sxy = sum((xi-mx)*(yi-my) for xi, yi in zip(x, y))
    b = sxy / sxx if sxx > 0 else 0
    a = my - b * mx
    ss_tot = sum((yi-my)**2 for yi in y)
    ss_res = sum((yi - (a + b*xi))**2 for xi, yi in zip(x, y))
    r2 = 1 - ss_res/ss_tot if ss_tot > 0 else 0
    se = math.sqrt(ss_res / (n-2)) if n > 2 else 0
    return round(a, 3), round(b, 3), round(r2, 4), round(se, 3)


def cohens_d(g1, g2):
    """两组均值差效应量"""
    n1, n2 = len(g1), len(g2)
    m1, m2 = statistics.mean(g1), statistics.mean(g2)
    s1, s2 = statistics.stdev(g1), statistics.stdev(g2)
    sp = math.sqrt(((n1-1)*s1**2 + (n2-1)*s2**2) / (n1+n2-2))
    return (m1 - m2) / sp if sp > 0 else 0


def correlation_matrix(data, numeric_cols):
    """计算相关矩阵"""
    n_var = len(numeric_cols)
    series = {col: [float(row[col]) for row in data] for col in numeric_cols}
    matrix = [[0]*n_var for _ in range(n_var)]
    for i in range(n_var):
        for j in range(n_var):
            if i == j:
                matrix[i][j] = 1.0
            elif j > i:
                r, _, _ = pearson(series[numeric_cols[i]], series[numeric_cols[j]])
                matrix[i][j] = r
                matrix[j][i] = r
    return matrix, series


def plot_heatmap(matrix, labels, output_path):
    """画相关热力图（如果 matplotlib 可用）"""
    if not HAS_MPL:
        return False
    fig, ax = plt.subplots(figsize=(1+0.5*len(labels), 1+0.5*len(labels)), dpi=120)
    im = ax.imshow(matrix, cmap='RdBu_r', vmin=-1, vmax=1, aspect='auto')
    ax.set_xticks(range(len(labels)))
    ax.set_yticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=30, ha='right', fontsize=9)
    ax.set_yticklabels(labels, fontsize=9)
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, f'{matrix[i][j]:.2f}', ha='center', va='center',
                   color='black', fontsize=8, fontweight='bold')
    plt.colorbar(im, ax=ax, label='Pearson r')
    ax.set_title('Correlation Heatmap', fontsize=12)
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close()
    return True


# ============ 报告生成器 ============

def generate_report(data, target_col, numeric_cols, output_path, plot_path=None, input_path=None):
    """生成 Markdown 分析报告"""
    n = len(data)
    matrix, series = correlation_matrix(data, numeric_cols)
    target_idx = numeric_cols.index(target_col) if target_col in numeric_cols else None

    lines = []
    lines.append(f"# 数据分析报告\n")
    src = os.path.basename(input_path) if input_path else '（未指定）'
    lines.append(f"**数据源**: {src}  ")
    lines.append(f"**样本量**: N = {n}  ")
    lines.append(f"**目标变量**: {target_col}  ")
    lines.append(f"**数值列数**: {len(numeric_cols)}  \n")
    lines.append("---\n")

    # 1. 描述统计
    lines.append("## 一、描述统计\n")
    lines.append("| 变量 | N | 均值 | 标准差 | 中位数 | 最小 | 最大 |")
    lines.append("|------|---|------|--------|--------|------|------|")
    for col in numeric_cols:
        s = desc_stats(series[col])
        if s:
            lines.append(f"| {col} | {s['N']} | {s['mean']} | {s['std']} | {s['median']} | {s['min']} | {s['max']} |")
    lines.append("")

    # 2. 与目标变量相关
    if target_idx is not None:
        lines.append(f"## 二、与「{target_col}」的相关性分析\n")
        lines.append("| 变量 | r | t | 显著性 |")
        lines.append("|------|---|-----|--------|")
        for j, col in enumerate(numeric_cols):
            if col == target_col:
                continue
            r, t, n_obs = pearson(series[target_col], series[col])
            sig = '显著 (p<0.05)' if abs(t) > 2.0 else '不显著'
            lines.append(f"| {col} | {r} | {t} | {sig} |")
        lines.append("\n注：t > 2.0 视为 0.05 水平显著（简化判断）\n")

        # 3. 回归
        lines.append(f"## 三、回归分析（{target_col} = a + b × 最重要变量）\n")
        # 找 r 绝对值最大的变量
        best_j = max((j for j in range(len(numeric_cols)) if j != target_idx),
                     key=lambda j: abs(matrix[target_idx][j]))
        best_col = numeric_cols[best_j]
        a, b, r2, se = linear_regression(series[best_col], series[target_col])
        lines.append(f"回归方程：**{target_col} = {a} + {b} × {best_col}**\n")
        lines.append(f"- R² = {r2}（{r2*100:.1f}% 变异可解释）")
        lines.append(f"- 标准误 SE = {se}")
        lines.append(f"- 每增 1 单位 {best_col}，{target_col} 平均变化 {b}\n")

    # 4. 分组对比（按目标变量中位数）
    if target_idx is not None and n >= 10:
        lines.append(f"## 四、分组对比（按 {target_col} 中位数）\n")
        target_vals = series[target_col]
        med = statistics.median(target_vals)
        high_idx = [i for i, v in enumerate(target_vals) if v > med]
        low_idx = [i for i, v in enumerate(target_vals) if v <= med]
        lines.append(f"| 变量 | 高值组均值 (N={len(high_idx)}) | 低值组均值 (N={len(low_idx)}) | Cohen's d |")
        lines.append("|------|--------------|--------------|-----------|")
        for col in numeric_cols:
            high_v = [series[col][i] for i in high_idx]
            low_v = [series[col][i] for i in low_idx]
            d = cohens_d(high_v, low_v)
            lines.append(f"| {col} | {statistics.mean(high_v):.2f} | {statistics.mean(low_v):.2f} | {d:.2f} |")
        lines.append("")

    # 5. 热力图
    if plot_path and os.path.exists(plot_path):
        rel_plot = os.path.relpath(plot_path, os.path.dirname(output_path))
        lines.append("## 五、相关性热力图\n")
        lines.append(f"![Heatmap]({rel_plot})\n")

    report_text = '\n'.join(lines)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(report_text)
    return report_text


# ============ Demo 数据 ============

DEMO_CSV = """id,planned_months,actual_months,changes,meetings,team_size,doc_score,satisfaction,delay_days
P001,3,4,5,8,5,7,4.2,30
P002,4,5,8,12,6,6,4.0,45
P003,3,3,2,5,4,9,4.8,0
P004,5,7,15,20,8,4,3.5,80
P005,4,5,9,14,6,5,3.9,40
P006,6,9,19,26,10,2,3.0,110
P007,3,3,3,6,4,8,4.5,10
P008,4,6,12,17,7,4,3.7,70
P009,5,6,11,15,7,5,3.8,50
P010,3,4,4,9,5,7,4.3,20
P011,4,5,7,11,6,6,4.1,35
P012,5,8,17,22,9,3,3.2,95
P013,4,5,8,13,6,5,3.9,40
P014,3,3,3,7,4,8,4.6,15
P015,4,6,10,16,7,4,3.6,55
P016,5,7,14,19,8,3,3.4,75
P017,3,4,6,10,5,6,4.2,30
P018,4,5,9,14,6,5,3.9,45
P019,5,8,16,21,8,3,3.3,85
P020,3,3,2,5,4,9,4.8,5
"""


def run_demo(output_dir):
    """跑 demo"""
    print("🎯 运行 DEMO 模式（使用内置 20 行示例数据）\n")
    os.makedirs(output_dir, exist_ok=True)
    csv_path = os.path.join(output_dir, 'demo_data.csv')
    with open(csv_path, 'w', encoding='utf-8') as f:
        f.write(DEMO_CSV)
    analyze(csv_path, target='delay_days', output_dir=output_dir)


def analyze(input_path, target=None, output_dir=None):
    """主分析函数"""
    data = read_csv(input_path)
    if not data:
        print("❌ 数据为空")
        return
    numeric_cols = detect_numeric_columns(data)
    if len(numeric_cols) < 2:
        print(f"❌ 数值列不足（找到 {len(numeric_cols)} 列）")
        return

    # 自动选目标变量
    if not target:
        # 选与最多变量强相关的列
        matrix, _ = correlation_matrix(data, numeric_cols)
        target = max(numeric_cols, key=lambda c: sum(abs(matrix[numeric_cols.index(c)][j]) for j in range(len(numeric_cols)) if j != numeric_cols.index(c)))

    print(f"📊 分析 {len(data)} 行 × {len(numeric_cols)} 列数值变量")
    print(f"🎯 目标变量: {target}\n")

    if output_dir is None:
        output_dir = os.path.dirname(input_path) or '.'
    os.makedirs(output_dir, exist_ok=True)

    # 相关矩阵 + 热力图
    matrix, _ = correlation_matrix(data, numeric_cols)
    plot_path = os.path.join(output_dir, 'heatmap.png')
    plotted = plot_heatmap(matrix, numeric_cols, plot_path)
    if plotted:
        print(f"  ✓ 热力图：{plot_path}")

    # 报告
    report_path = os.path.join(output_dir, 'analysis_report.md')
    generate_report(data, target, numeric_cols, report_path, plot_path=plot_path if plotted else None, input_path=input_path)
    print(f"  ✓ 报告：{report_path}")

    # 打印简短摘要
    print(f"\n【关键发现】")
    target_idx = numeric_cols.index(target)
    # 找 top 3 相关
    corrs = []
    for j, col in enumerate(numeric_cols):
        if col == target:
            continue
        r, t, _ = pearson([float(row[target]) for row in data],
                          [float(row[col]) for row in data])
        corrs.append((col, r, t))
    corrs.sort(key=lambda x: abs(x[1]), reverse=True)
    for col, r, t in corrs[:3]:
        print(f"  - {col} ↔ {target}: r={r}, t={t}")


# ============ 入口 ============

def main(argv=None):
    parser = argparse.ArgumentParser(description='通用数据分析脚本 v2')
    parser.add_argument('--input', '-i', help='输入 CSV 文件')
    parser.add_argument('--target', '-t', help='目标变量（不指定则自动选）')
    parser.add_argument('--output', '-o', help='输出目录', default=None)
    parser.add_argument('--demo', action='store_true', help='跑 demo')
    args = parser.parse_args(argv)

    if args.demo or not args.input:
        output = args.output or os.path.join(os.getcwd(), 'demo_output')
        run_demo(output)
        return

    if not os.path.exists(args.input):
        print(f"❌ 文件不存在: {args.input}")
        return 1
    analyze(args.input, target=args.target, output_dir=args.output)


if __name__ == '__main__':
    import sys
    sys.exit(main())
