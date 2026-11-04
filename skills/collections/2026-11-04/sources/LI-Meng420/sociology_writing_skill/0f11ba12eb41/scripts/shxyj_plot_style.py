"""
shxyj_plot_style.py — 《社会学研究》标准作图风格模板

本模块提供符合《社会学研究》期刊排版规范的 matplotlib 作图工具。
核心规范：
  - 纯黑白灰配色（禁止彩色）
  - L 形坐标轴（仅左轴和底轴）
  - 无背景网格线
  - 宋体 + Times New Roman 字体
  - 300dpi 高分辨率输出
  - 图题在图下方，表题在表上方

使用方法：
  from shxyj_plot_style import apply_style, line_plot, save_figure
  apply_style()
  fig, ax = line_plot(data, x='year', y_cols=['var1', 'var2'], labels=['变量1', '变量2'])
  save_figure(fig, 'output.png', title='图1　时期效应(IE方法)')
"""

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np
import warnings
import os

# 修复宋体负号字形缺失问题
matplotlib.rcParams['axes.unicode_minus'] = False

# ──────────────────────────────────────────────
# 全局风格参数
# ──────────────────────────────────────────────

SHXYJ_RCPARAMS = {
    # 画布
    'figure.facecolor': 'white',
    'figure.figsize': (6.5, 4.5),
    'figure.dpi': 300,

    # 坐标轴
    'axes.facecolor': 'white',
    'axes.edgecolor': 'black',
    'axes.linewidth': 0.8,
    'axes.grid': False,
    'axes.spines.top': False,
    'axes.spines.right': False,
    'axes.labelsize': 10,
    'axes.titlesize': 10,

    # 刻度
    'xtick.direction': 'out',
    'ytick.direction': 'out',
    'xtick.major.size': 4,
    'ytick.major.size': 4,
    'xtick.minor.size': 2,
    'ytick.minor.size': 2,
    'xtick.labelsize': 9,
    'ytick.labelsize': 9,

    # 字体
    'font.family': 'serif',
    'font.serif': ['SimSun', 'Times New Roman', 'DejaVu Serif'],
    'mathtext.fontset': 'stix',

    # 图例
    'legend.frameon': True,
    'legend.edgecolor': 'black',
    'legend.fancybox': False,
    'legend.fontsize': 8,
    'legend.framealpha': 1.0,
    'legend.borderpad': 0.4,

    # 线条
    'lines.linewidth': 1.5,
    'lines.markersize': 7,

    # 保存
    'savefig.dpi': 300,
    'savefig.bbox': 'tight',
    'savefig.pad_inches': 0.1,
    'savefig.facecolor': 'white',
    'savefig.edgecolor': 'none',
}


# 标准线型-标记组合（最多5组系列）
LINE_STYLES = [
    {'linestyle': '-',  'marker': 'D', 'color': 'black',   'markerfacecolor': 'black',   'markersize': 7},   # 实线+实心菱形
    {'linestyle': '-',  'marker': 's', 'color': '#333333', 'markerfacecolor': '#333333', 'markersize': 7},   # 实线+实心方形
    {'linestyle': '--', 'marker': '^', 'color': '#999999', 'markerfacecolor': '#999999', 'markersize': 7},   # 虚线+实心三角
    {'linestyle': ':',  'marker': 'o', 'color': '#666666', 'markerfacecolor': 'white',   'markersize': 7,
     'markeredgecolor': '#666666', 'markeredgewidth': 1.2},                                                   # 点线+空心圆
    {'linestyle': '-.', 'marker': 'v', 'color': '#AAAAAA', 'markerfacecolor': 'white',   'markersize': 7,
     'markeredgecolor': '#AAAAAA', 'markeredgewidth': 1.2},                                                   # 点划线+空心倒三角
]

# 柱状图填充模式
BAR_FILLS = [
    {'color': 'black',   'edgecolor': 'black', 'linewidth': 0.8},
    {'color': '#666666', 'edgecolor': 'black', 'linewidth': 0.8},
    {'color': '#AAAAAA', 'edgecolor': 'black', 'linewidth': 0.8},
    {'color': 'white',   'edgecolor': 'black', 'linewidth': 0.8, 'hatch': '///'},
    {'color': 'white',   'edgecolor': 'black', 'linewidth': 0.8, 'hatch': '...'},
]


# ──────────────────────────────────────────────
# 应用风格
# ──────────────────────────────────────────────

def apply_style():
    """应用《社会学研究》标准图风格到全局 matplotlib 设置。"""
    plt.rcParams.update(SHXYJ_RCPARAMS)
    # 尝试设置中文字体
    try:
        _check_chinese_font()
    except Exception:
        warnings.warn(
            "未找到宋体(SimSun)字体，中文标签可能显示为方框。\n"
            "请安装宋体字体或设置 matplotlib 字体路径。",
            UserWarning
        )


def _check_chinese_font():
    """检查系统是否安装了宋体字体。"""
    available = [f.name for f in fm.fontManager.ttflist]
    if 'SimSun' not in available:
        # 尝试使用备选中文字体
        alternatives = ['STSong', 'Songti SC', 'NSimSun', 'FangSong']
        for alt in alternatives:
            if alt in available:
                plt.rcParams['font.serif'] = [alt, 'Times New Roman', 'DejaVu Serif']
                return
        raise RuntimeError("No Chinese serif font found")


# ──────────────────────────────────────────────
# 折线图
# ──────────────────────────────────────────────

def line_plot(x, y_dict, xlabel='', ylabel='',
              figsize=None, legend_loc='upper center',
              legend_ncol=None, y2_dict=None, y2label=''):
    """
    绘制符合《社会学研究》规范的折线图。

    参数:
        x: 横轴数据（如年份列表 [1990, 1995, 2001, 2007, 2012]）
        y_dict: dict, {系列名称: y值列表}
            如 {'尊重权威': [0.1, 0.2, ...], '后物质主义': [-0.1, ...]}
        xlabel: 横轴标签
        ylabel: 纵轴标签
        figsize: 图形尺寸 (width, height)，默认 (6.5, 4.5)
        legend_loc: 图例位置，默认 'upper center'
        legend_ncol: 图例列数，默认为系列数
        y2_dict: dict, 右侧Y轴的数据系列（双Y轴时使用）
        y2label: 右侧Y轴标签

    返回:
        fig, ax (或 fig, (ax1, ax2) 双Y轴时)
    """
    if figsize:
        fig, ax = plt.subplots(figsize=figsize)
    else:
        fig, ax = plt.subplots()

    n_series = len(y_dict)
    if legend_ncol is None:
        legend_ncol = min(n_series, 4)

    # 绘制主Y轴系列
    for i, (label, y_data) in enumerate(y_dict.items()):
        style = LINE_STYLES[i % len(LINE_STYLES)]
        ax.plot(x, y_data, label=label, **style)

    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)

    # 双Y轴
    ax2 = None
    if y2_dict:
        ax2 = ax.twinx()
        ax2.spines['top'].set_visible(False)
        offset = len(y_dict)
        for i, (label, y_data) in enumerate(y2_dict.items()):
            style = LINE_STYLES[(offset + i) % len(LINE_STYLES)]
            ax2.plot(x, y_data, label=label, **style)
        ax2.set_ylabel(y2label)
        # 合并图例
        lines1, labels1 = ax.get_legend_handles_labels()
        lines2, labels2 = ax2.get_legend_handles_labels()
        ax.legend(lines1 + lines2, labels1 + labels2,
                  loc=legend_loc, ncol=legend_ncol + len(y2_dict),
                  bbox_to_anchor=(0.5, 1.0) if 'upper' in legend_loc else None)
    else:
        ax.legend(loc=legend_loc, ncol=legend_ncol,
                  bbox_to_anchor=(0.5, 1.0) if 'upper' in legend_loc else None)

    fig.tight_layout()

    if ax2:
        return fig, (ax, ax2)
    return fig, ax


# ──────────────────────────────────────────────
# 柱状图
# ──────────────────────────────────────────────

def bar_plot(categories, y_dict, xlabel='', ylabel='',
             figsize=None, legend_loc='upper center',
             legend_ncol=None, bar_width=0.2,
             horizontal=False):
    """
    绘制符合《社会学研究》规范的柱状图/条形图。

    参数:
        categories: 分类标签列表
        y_dict: dict, {系列名称: 值列表}
        xlabel: 横轴标签
        ylabel: 纵轴标签
        figsize: 图形尺寸
        legend_loc: 图例位置
        legend_ncol: 图例列数
        bar_width: 每组柱宽
        horizontal: 是否为水平条形图

    返回:
        fig, ax
    """
    if figsize:
        fig, ax = plt.subplots(figsize=figsize)
    else:
        fig, ax = plt.subplots()

    n_series = len(y_dict)
    if legend_ncol is None:
        legend_ncol = min(n_series, 4)

    x_pos = np.arange(len(categories))
    total_width = bar_width * n_series
    start = -(total_width - bar_width) / 2

    for i, (label, values) in enumerate(y_dict.items()):
        fill = BAR_FILLS[i % len(BAR_FILLS)]
        offset = start + i * bar_width
        if horizontal:
            ax.barh(x_pos + offset, values, height=bar_width,
                    label=label, **fill)
        else:
            ax.bar(x_pos + offset, values, width=bar_width,
                   label=label, **fill)

    if horizontal:
        ax.set_yticks(x_pos)
        ax.set_yticklabels(categories)
        ax.set_xlabel(ylabel)
        ax.set_ylabel(xlabel)
    else:
        ax.set_xticks(x_pos)
        ax.set_xticklabels(categories)
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)

    ax.legend(loc=legend_loc, ncol=legend_ncol,
              bbox_to_anchor=(0.5, 1.0) if 'upper' in legend_loc else None)

    fig.tight_layout()
    return fig, ax


# ──────────────────────────────────────────────
# 保存图形（附带图题和注释）
# ──────────────────────────────────────────────

def save_figure(fig, filepath, title=None, note=None, source=None):
    """
    保存图形，并按《社会学研究》规范在图下方添加注释。

    排列顺序（从上到下）：
        图片 → 资料来源 → 注 → 图题

    参数:
        fig: matplotlib Figure 对象
        filepath: 输出文件路径（.png / .pdf / .svg）
        title: 图题文本，如 '图1 时期效应(IE方法)'
              （图序号后不加点号，序号与标题间空一格）
        note: 注释文本，如 '注：经济增长率分别取前一年以及当年的平均值。'
        source: 数据来源，如 '资料来源：世界银行数据库。'
    """
    # 从下往上堆叠（y 值递减），每个注释元素占一定空间
    y_cursor = -0.02
    line_height = 0.035
    n_lines = 0

    # 按期刊规范顺序渲染：资料来源 → 注 → 图题
    # 但因为 y 轴向下递减，实际先画 source，再画 note，最后画 title

    if source:
        fig.text(0.08, y_cursor, source, ha='left', va='top',
                 fontsize=7.5, fontfamily='serif',
                 fontstyle='normal', wrap=True)
        y_cursor -= line_height
        n_lines += 1

    if note:
        fig.text(0.08, y_cursor, note, ha='left', va='top',
                 fontsize=7.5, fontfamily='serif',
                 fontstyle='normal', wrap=True)
        y_cursor -= line_height
        n_lines += 1

    if title:
        fig.text(0.5, y_cursor, title, ha='center', va='top',
                 fontsize=9, fontfamily='serif',
                 fontweight='bold', wrap=True)
        y_cursor -= line_height
        n_lines += 1

    if n_lines > 0:
        fig.subplots_adjust(bottom=0.15 + 0.03 * n_lines)

    fig.savefig(filepath, dpi=300, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    print(f"✅ 图形已保存: {filepath}")
    plt.close(fig)


# ──────────────────────────────────────────────
# 三线表辅助（用于 Stata/Python 输出格式化）
# ──────────────────────────────────────────────

def format_coef(value, n_decimal=3, stars=''):
    """
    格式化回归系数：保留指定小数位，附加显著性星号。

    参数:
        value: 数值
        n_decimal: 小数位数（默认3）
        stars: 显著性标记 ('*', '**', '***')
    返回:
        格式化字符串，如 '0.041***'
    """
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return '—'
    return f"{value:.{n_decimal}f}{stars}"


def format_se(value, n_decimal=3):
    """
    格式化标准误：括号包裹。

    参数:
        value: 数值
        n_decimal: 小数位数（默认3）
    返回:
        格式化字符串，如 '(0.010)'
    """
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ''
    return f"({value:.{n_decimal}f})"


def p_stars(p_value):
    """
    根据 P 值返回显著性星号标记。

    标准（与《社会学研究》一致）：
        *P<0.1, **P<0.05, ***P<0.01

    参数:
        p_value: P 值
    返回:
        星号字符串
    """
    if p_value is None or (isinstance(p_value, float) and np.isnan(p_value)):
        return ''
    if p_value < 0.01:
        return '***'
    elif p_value < 0.05:
        return '**'
    elif p_value < 0.1:
        return '*'
    return ''


def format_pct(value, n_decimal=2):
    """格式化百分比值：保留指定小数位。"""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return '—'
    return f"{value:.{n_decimal}f}"


def format_desc_stat(value, n_decimal=2):
    """格式化描述性统计值：保留指定小数位。"""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return '—'
    return f"{value:.{n_decimal}f}"


# ──────────────────────────────────────────────
# 便捷入口
# ──────────────────────────────────────────────

if __name__ == '__main__':
    # 示例：复现截图中的「图1 时期效应(IE方法)」
    apply_style()

    years = [1990, 1995, 2001, 2007, 2012]
    data = {
        '尊重权威': [-0.38, -0.05, 0.20, 0.20, -0.05],
        '后物质主义': [-0.02, -0.15, 0.05, 0.10, -0.05],
        '私人领域开放度': [-0.40, -0.18, -0.25, 0.10, 0.56],
    }

    fig, ax = line_plot(
        x=years,
        y_dict=data,
        xlabel='年份',
        ylabel='系数',
        legend_loc='upper center',
        legend_ncol=3,
    )
    ax.set_ylim(-0.6, 0.8)
    ax.set_yticks(np.arange(-0.6, 1.0, 0.2))

    save_figure(
        fig,
        'demo_figure1.png',
        title='图1　时期效应(IE方法)',
    )
    print("示例图已生成: demo_figure1.png")
