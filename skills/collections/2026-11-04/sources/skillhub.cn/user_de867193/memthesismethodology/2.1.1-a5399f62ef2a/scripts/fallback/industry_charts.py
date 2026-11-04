#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""industry_charts.py — MEM 论文「行业专属图表」生成器（纯标准库 → SVG，零依赖）

为什么另做一个脚本
------------------
`plot_templates.py` 只支持 bar / line / pie / hbar，且依赖 matplotlib + pandas。
但学位论文里真正体现「你懂这个行业」的图是另一批：
  制造要 X̄-R 控制图、质量岗要 Pareto、工程要 S 曲线与甘特、
  服务/教育/政务要 IPA 象限、软件要燃尽图、运维/质量要运行图（趋势+控制限）。
本脚本用**纯 Python 标准库**直接生成矢量 SVG（可直接插入 Word、打印不糊），
不装任何第三方库也能跑。图与行业的对应关系见 `references/行业适配手册.md` §4。

支持 16 类图
------------
  计量型（能测出数值）
  control     X̄-R 控制图        —— 制造/电子/化工/医药/医疗IT/环保/物流
                                   ★ 含 GB/T 4091 八条判异准则（不止"越界点"）
  capability  过程能力 Cp/Cpk/Pp/Ppk —— 制造/电子/医药（需 --usl/--lsl）
                                   ★ 自动做正态性检验；不正态时给 Box-Cox 最优 λ
                                     与非参数能力指数 Cnp / Cnpk
  计数型（只能数个数）
  pchart      p 控制图（不合格品率，样本量可变）
  npchart     np 控制图（不合格品数，样本量恒定）
  cchart      c 控制图（缺陷数，样本单位恒定）
  uchart      u 控制图（单位缺陷数，样本量可变）
  zchart      z 控制图（标准化后的不合格品率）★ 各期样本量悬殊时用这张，
              不是用 p 图硬画 —— 样本量差 3 倍以上 p 图的限宽会严重不等
  —— 政务办件差错率 / 支付失败率 / 物流破损率 / 软件缺陷密度 都是计数型，
     用 X̄-R 是外行错误
  grr         MSA / GR&R 量具重复性与再现性 —— 任何先测量再分析的论文都可能被问
              "你的测量系统可靠吗"（ANOVA 法，给出 %GRR 与 ndc）
  通用
  pareto      帕累托图          —— 全行业（缺陷/异常主次分布；--period 出多期对比）
  scurve      S 曲线 / EVM      —— 建筑/轨交/通信/军工（进度-成本）
  gantt       甘特图            —— 项目工期、里程碑
  ipa         IPA 象限图        —— 服务/教育/政务/金融/医疗（重要性-满意度）
  radar       雷达图            —— 多维评价结果、满意度
  burndown    燃尽图            —— 软件迭代
  runchart    运行图（趋势+控制限）—— 通用质量/效率指标随时间变化
  trend       折线 + 趋势线      —— 通用趋势

CSV 列约定（自动识别表头；也可用参数覆盖）
------------------------------------------
  control   : [组号,] 值           有组号列则按组取子组；否则用 --n 连续切分
  capability: [组号,] 值           --usl / --lsl 必给（至少一个）
  pchart    : 期次, 不合格数, 样本量
  npchart   : 期次, 不合格数, 样本量（各期必须相同）
  cchart    : 期次, 缺陷数, [样本单位数]
  uchart    : 期次, 缺陷数, 样本单位数
  zchart    : 期次, 不合格数, 样本量   （与 pchart 同一份数据，只是换了尺度）
  grr       : 零件, 评价人, 测量值     （每个「零件×评价人」单元重复次数需相同）
  pareto    : 类别, 频数           多期对比：类别, 期次, 频数 + --period
  scurve    : 期次, [计划值], 实际值      （自动累积求和）
  gantt     : 任务名, 开始, 结束        （日期或数字均可）
  ipa       : 名称, 重要性, 满意度
  radar     : 维度名, 序列1[, 序列2, ...]
  burndown  : 期次, 理想剩余, 实际剩余
  runchart  : 期次, 值
  trend     : 期次, 值

用法
----
    python industry_charts.py --type control --data 检验数据.csv --n 5 -o 控制图.svg
    python industry_charts.py --type capability --data 外径.csv --usl 10.2 --lsl 9.8
    python industry_charts.py --type pchart --data 办件差错.csv
    python industry_charts.py --type zchart --data 办件差错.csv     # 样本量悬殊时改这个
    python industry_charts.py --type grr    --data 量具数据.csv
    python industry_charts.py --type pareto --data 缺陷分类.csv --period 期次
    python industry_charts.py --type gantt   --data 里程碑.csv --title "项目里程碑计划"
    python industry_charts.py --type ipa     --data 满意度.csv -o ipa.svg

退出码：0 = 正常；1 = 有需注意项（数据点不足/口径存疑/过程判异）；
        2 = 运行错误（数据不合格、必需参数缺失）
"""
import io
import os
import sys
import csv
import math
import argparse

# ---------------------------------------------------------------- 画布常量

W_DEFAULT = 820
H_DEFAULT = 480
FONT = "Microsoft YaHei,SimHei,PingFang SC,Hiragino Sans GB,sans-serif"
C_FRAME = "#222222"
C_GRID = "#d9d9d9"
C_TEXT = "#222222"
C_MUTED = "#6b6b6b"
C_MAIN = "#2b2b2b"      # 主序列（黑）
C_ALT = "#8c8c8c"       # 次序列（灰）
C_LIMIT = "#b03a2e"     # 控制限（暗红，灰度打印仍可辨）
C_FILL = "#f2f2f2"      # 底色块

PAD_L = 74
PAD_R = 40
PAD_T = 46
PAD_B = 58


# ---------------------------------------------------------------- 基础工具

def esc(s):
    return (str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;'))


def fmt(v):
    """数值格式化：去掉多余小数位"""
    if v is None:
        return ''
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    a = abs(v)
    if a >= 1000:
        return '%.0f' % v
    if a >= 10:
        return '%.2f' % v
    return '%.3f' % v


def tick_fmt(ticks):
    """按刻度间隔决定小数位数：保证同一根轴上刻度格式统一（不出 10 / 10.20 / 9.800 混排）"""
    if not ticks or len(ticks) < 2:
        return fmt
    step = min(abs(b - a) for a, b in zip(ticks, ticks[1:]))
    if step >= 1:
        dec = 0
    elif step >= 0.1:
        dec = 1
    elif step >= 0.01:
        dec = 2
    elif step >= 0.001:
        dec = 3
    else:
        dec = 4
    return lambda v: ('%.*f' % (dec, v))


def nice_ticks(lo, hi, count=5):
    """生成"好看"的刻度值"""
    if hi - lo < 1e-12:
        hi = lo + 1.0
    span = hi - lo
    raw = span / max(1, count)
    mag = 10 ** math.floor(math.log10(raw))
    step = mag * 10
    for m in (1, 2, 2.5, 5, 10):
        if raw <= mag * m:
            step = mag * m
            break
    start = math.floor(lo / step - 1e-9) * step
    out = []
    v = start
    for _ in range(200):
        if v > hi + step * 1e-9:
            break
        if v >= lo - step * 1e-9:
            out.append(round(v, 10))
        v += step
    return out


def to_float(x):
    if x is None:
        return None
    s = str(x).strip().replace(',', '').replace('%', '')
    if s == '' or s in ('-', '—', 'NA', 'na', 'N/A', 'null'):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def as_date(v):
    """把 x 轴取值转成可比较的数值：数字直接用；日期按常见格式转序数"""
    f = to_float(v)
    if f is not None:
        return f
    s = str(v).strip()
    seps = ['-', '/', '.', '年', '月']
    parts = [s]
    for sep in seps:
        if sep in s:
            parts = [p for p in s.replace('日', '').split(sep) if p.strip() != '']
            break
    try:
        nums = [int(float(p)) for p in parts]
    except ValueError:
        return None
    if len(nums) >= 3:
        return nums[0] * 372 + nums[1] * 31 + nums[2]
    if len(nums) == 2:
        return nums[0] * 12 + nums[1]
    return float(nums[0])


# ---------------------------------------------------------------- CSV 读取

def read_table(path):
    """读 CSV，返回 (header or None, rows)。自动识别有无表头。"""
    if not os.path.isfile(path):
        raise IOError('文件不存在：%s' % path)
    with io.open(path, 'r', encoding='utf-8-sig', newline='') as f:
        rows = [r for r in csv.reader(f) if any((c or '').strip() != '' for c in r)]
    if not rows:
        raise ValueError('CSV 为空')
    header = None
    first = rows[0]
    # 判定表头：第二列起出现一个"非数值"单元格即认为第一行是表头
    if len(first) >= 2 and all(to_float(c) is None for c in first[1:]) \
            and any(to_float(c) is not None for r in rows[1:2] for c in r[1:]):
        header, rows = first, rows[1:]
    elif len(first) >= 2 and to_float(first[1]) is None:
        header, rows = first, rows[1:]
    elif len(first) == 1 and to_float(first[0]) is None and len(rows) > 1:
        header, rows = first, rows[1:]     # 单列文件也可能有表头
    return header, rows


def col_index(header, names, default):
    """按列名找索引；找不到返回 default（可为 None）"""
    if not names:
        return default
    if header:
        for i, h in enumerate(header):
            if str(h).strip() == names.strip():
                return i
    return default


# ---------------------------------------------------------------- SVG 画布

class Canvas(object):
    def __init__(self, w=W_DEFAULT, h=H_DEFAULT, title='', xlab='', ylab=''):
        self.w, self.h = w, h
        self.parts = []
        self.title = title
        self.xlab = xlab
        self.ylab = ylab

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, size=13, anchor='middle', fill=C_TEXT, weight='normal',
             rotate=None):
        tr = ' transform="rotate(%.1f %.1f %.1f)"' % (rotate, x, y) if rotate else ''
        self.add('<text x="%.1f" y="%.1f" font-size="%s" font-family="%s" '
                 'text-anchor="%s" fill="%s" font-weight="%s"%s>%s</text>'
                 % (x, y, size, FONT, anchor, fill, weight, tr, esc(s)))

    def line(self, x1, y1, x2, y2, stroke=C_FRAME, width=1.2, dash=None, op=1.0):
        d = ' stroke-dasharray="%s"' % dash if dash else ''
        self.add('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" '
                 'stroke-width="%s" opacity="%s"%s/>'
                 % (x1, y1, x2, y2, stroke, width, op, d))

    def rect(self, x, y, w, h, fill='none', stroke='none', width=1.0, op=1.0):
        self.add('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" '
                 'stroke="%s" stroke-width="%s" opacity="%s"/>'
                 % (x, y, w, h, fill, stroke, width, op))

    def circle(self, cx, cy, r, fill=C_MAIN, stroke='none', width=1.0):
        self.add('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s" stroke="%s" '
                 'stroke-width="%s"/>' % (cx, cy, r, fill, stroke, width))

    def polyline(self, pts, stroke=C_MAIN, width=2.0, fill='none', dash=None):
        d = ' stroke-dasharray="%s"' % dash if dash else ''
        p = ' '.join('%.1f,%.1f' % (x, y) for x, y in pts)
        self.add('<polyline points="%s" fill="%s" stroke="%s" stroke-width="%s" '
                 'stroke-linejoin="round"%s/>' % (p, fill, stroke, width, d))

    def polygon(self, pts, fill=C_MAIN, stroke='none', width=1.0, op=1.0):
        p = ' '.join('%.1f,%.1f' % (x, y) for x, y in pts)
        self.add('<polygon points="%s" fill="%s" stroke="%s" stroke-width="%s" '
                 'opacity="%s"/>' % (p, fill, stroke, width, op))

    def raw(self, s):
        self.add(s)

    def render(self):
        head = ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
                'viewBox="0 0 %d %d">' % (self.w, self.h, self.w, self.h))
        body = ('<rect width="100%" height="100%" fill="#ffffff"/>'
                + ''.join(self.parts))
        t = ''
        if self.title:
            t = '<text x="%.1f" y="26" font-size="16" font-family="%s" ' \
                'text-anchor="middle" fill="%s" font-weight="bold">%s</text>' \
                % (self.w / 2.0, FONT, C_TEXT, esc(self.title))
        return head + body + t + '</svg>'


class Panel(object):
    """一个绘图区：负责坐标映射与轴/网格"""

    def __init__(self, cv, x0, y0, w, h, xs, ys=None):
        self.cv = cv
        self.x0, self.y0, self.w, self.h = x0, y0, w, h
        self.xa, self.xb = xs
        if ys is None:
            ys = (0.0, 1.0)
        self.ya, self.yb = ys
        if self.yb - self.ya < 1e-12:
            self.yb = self.ya + 1.0

    def sx(self, v):
        if self.xb - self.xa < 1e-12:
            return self.x0 + self.w / 2.0
        return self.x0 + (v - self.xa) / (self.xb - self.xa) * self.w

    def sy(self, v):
        return self.y0 + self.h - (v - self.ya) / (self.yb - self.ya) * self.h

    def frame(self, xlab='', ylab='', xticks=None, yticks=None, xlabels=None,
              yfmt=fmt, grid=True):
        cv = self.cv
        cv.rect(self.x0, self.y0, self.w, self.h, fill='#ffffff',
                stroke=C_FRAME, width=1.2)
        if yticks is None:
            yticks = nice_ticks(self.ya, self.yb, 5)
        yf = yfmt if yfmt is not fmt else tick_fmt(yticks)
        for t in yticks:
            y = self.sy(t)
            if not (self.y0 - 0.5 <= y <= self.y0 + self.h + 0.5):
                continue
            if grid:
                cv.line(self.x0, y, self.x0 + self.w, y, stroke=C_GRID, width=0.8)
            cv.text(self.x0 - 8, y + 4, yf(t), size=11, anchor='end', fill=C_MUTED)
        if xticks:
            step = max(1, len(xticks) // 14)
            for i, t in enumerate(xticks):
                x = self.sx(t)
                lab = xlabels[i] if (xlabels and i < len(xlabels)) else fmt(t)
                lab = str(lab)
                if len(lab) > 8:
                    lab = lab[:7] + '…'
                cv.line(x, self.y0 + self.h, x, self.y0 + self.h + 5,
                        stroke=C_FRAME, width=1.0)
                if i % step == 0:
                    cv.text(x, self.y0 + self.h + 19, lab, size=11, fill=C_MUTED)
        if xlab:
            cv.text(self.x0 + self.w / 2.0, self.y0 + self.h + 40, xlab, size=12.5)
        if ylab:
            cv.text(self.x0 - 52, self.y0 + self.h / 2.0, ylab, size=12.5,
                    rotate=-90)

    def hline(self, v, label='', dash='5,4', stroke=C_LIMIT, label_side='right'):
        y = self.sy(v)
        if not (self.y0 - 0.5 <= y <= self.y0 + self.h + 0.5):
            return
        self.cv.line(self.x0, y, self.x0 + self.w, y, stroke=stroke, width=1.1,
                     dash=dash)
        if label:
            if label_side == 'right':
                self.cv.text(self.x0 + self.w - 4, y - 5, label, size=11,
                             anchor='end', fill=stroke)
            else:
                self.cv.text(self.x0 + 6, y - 5, label, size=11, anchor='start',
                             fill=stroke)


# ---------------------------------------------------------------- 各图实现

def _xy_num(rows, xi=0, yi=1):
    """抽出 (xs, ys, labels, warns)：X/Y 数值与 X 原文本。
    退化策略（避免中文期次被整行静默丢弃）：
      · 全部行 X 都可解析 → 用真实数值；
      · 全部行 X 都解析失败 → 退化为行序号 1..n，并 warn「已按期次序号绘制」；
      · 部分成功 → 跳过失败行并 warn 列出被跳过的原始文本（不静默）。
    y 不可解析的行始终跳过（没法画）。"""
    pairs = []
    for r in rows:
        if len(r) <= max(xi, yi):
            continue
        yv = to_float(r[yi])
        if yv is None:
            continue
        pairs.append((str(r[xi]).strip(), yv))
    if not pairs:
        return [], [], [], ['没解析出数值列，检查 CSV 是否 x,y 两列']
    xv = [as_date(x) for x, _ in pairs]
    ys = [y for _, y in pairs]
    labels = [x for x, _ in pairs]
    ok = [i for i, v in enumerate(xv) if v is not None]
    warns = []
    if len(ok) == len(xv):
        return [xv[i] for i in ok], ys, labels, warns
    if not ok:
        warns.append('X 列「%s」等 %d 个取值无法解析为日期/数值，已按行序号（期次序号）'
                     '绘制；要按真实时间顺序请把 X 列改成「2025-01」这类可排序格式'
                     % (labels[0], len(labels)))
        return list(range(1, len(pairs) + 1)), ys, labels, warns
    bad = [labels[i] for i in range(len(xv)) if xv[i] is None]
    warns.append('X 列有 %d 行无法解析为日期/数值，已跳过：%s'
                 % (len(bad), '、'.join('「%s」' % b for b in bad)))
    return [xv[i] for i in ok], [ys[i] for i in ok], [labels[i] for i in ok], warns


def _dup_x_warn(xs):
    """X 轴出现重复取值时给出提示（跨年期次命名重复会让折线自我交叉）"""
    dup = len(xs) - len(set(xs))
    if dup > 0:
        return ['X 轴有 %d 个重复取值（例如两个「2025-01」），折线会自我交叉、'
                '时间顺序也会错乱；请改用「2025-01…2026-12」这类跨年不重复的期次命名' % dup]
    return []


def _xaxis(xs, labels, want=10):
    """从长序列里抽稀出 X 轴刻度值与标签（保证等长、顺序一致）"""
    n = len(xs)
    if n <= want:
        return list(xs), list(labels)
    step = max(1, n // want)
    sel = list(range(0, n, step))
    if sel[-1] != n - 1:
        sel.append(n - 1)
    return [xs[i] for i in sel], [labels[i] for i in sel]


def chart_runchart(rows, header, args):
    """运行图：趋势 + 均值/±2σ/±3σ 控制限，标出越界点"""
    xl = col_index(header, args.x, 0)
    yl = col_index(header, args.y, 1)
    xs, ys, labels, pw = _xy_num(rows, xl, yl)
    warns = pw
    if len(ys) < 5:
        warns.append('数据点 %d 个，少于 5 个，控制限没有统计意义' % len(ys))
    if not ys:
        raise ValueError('没解析出数值列，检查 CSV 是否 x,y 两列')
    mu = sum(ys) / len(ys)
    var = sum((v - mu) ** 2 for v in ys) / (len(ys) - 1) if len(ys) > 1 else 0.0
    sd = math.sqrt(var)
    lo = min(min(ys), mu - 3.2 * sd)
    hi = max(max(ys), mu + 3.2 * sd)
    if args.usl is not None:
        hi = max(hi, args.usl)
    if args.lsl is not None:
        lo = min(lo, args.lsl)
    cv = Canvas(args.width, args.height, args.title)
    p = Panel(cv, PAD_L, PAD_T, args.width - PAD_L - PAD_R,
              args.height - PAD_T - PAD_B, (min(xs), max(xs)), (lo, hi))
    xt, xlab = _xaxis(xs, labels)
    p.frame(args.xlab or (header[xl] if header else '期次'),
            args.ylab or (header[yl] if header else '数值'), xt, None, xlab)
    if sd > 0:
        p.hline(mu + 3 * sd, 'UCL (+3σ)')
        p.hline(mu + 2 * sd, '+2σ', stroke='#c98a2a', dash='4,4')
        p.hline(mu, 'CL %.4g' % mu, stroke=C_MUTED, dash='6,4')
        p.hline(mu - 2 * sd, '-2σ', stroke='#c98a2a', dash='4,4')
        p.hline(mu - 3 * sd, 'LCL (-3σ)')
    if args.usl is not None:
        p.hline(args.usl, '标准上限 USL', stroke='#7a3fb0', dash='2,3', label_side='right')
    if args.lsl is not None:
        p.hline(args.lsl, '标准下限 LSL', stroke='#7a3fb0', dash='2,3', label_side='right')
    pts = [(p.sx(x), p.sy(y)) for x, y in zip(xs, ys)]
    cv.polyline(pts, stroke=C_MAIN, width=2.0)
    out = 0
    for i, (x, y) in enumerate(zip(xs, ys)):
        bad = sd > 0 and abs(y - mu) > 3 * sd
        cv.circle(p.sx(x), p.sy(y), 4.0 if bad else 2.6,
                  fill=C_LIMIT if bad else C_MAIN)
        if bad:
            out += 1
            cv.text(p.sx(x), p.sy(y) - 10, fmt(y), size=10, fill=C_LIMIT)
    if out:
        warns.append('有 %d 个点越出 ±3σ，需在正文中说明原因（不要直接删点）' % out)
    if args.usl is not None or args.lsl is not None:
        warns.append('已叠加外部标准限值（USL/LSL，紫色虚线）——它与控制限（UCL/LCL，数据算出）'
                     '是两回事：控制限看过程稳不稳，标准限看规格达不达标')
    _footer(cv, args, '运行图' + ('（含 ±2σ/±3σ 控制限）' if sd > 0 else ''))
    return cv, warns


def chart_trend(rows, header, args):
    """折线 + 最小二乘趋势线"""
    xl = col_index(header, args.x, 0)
    yl = col_index(header, args.y, 1)
    xs, ys, labels, pw = _xy_num(rows, xl, yl)
    warns = pw + _dup_x_warn(xs)
    if len(ys) < 2:
        raise ValueError('趋势图至少需要 2 个数据点')
    if len(ys) < 6:
        warns.append('数据点 %d 个，趋势线的斜率不稳定，建议谨慎解读' % len(ys))
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    slope = (sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den) if den else 0.0
    b = my - slope * mx
    y0, y1 = min(ys), max(ys)
    lo, hi = min(y0, slope * min(xs) + b), max(y1, slope * max(xs) + b)
    pad = (hi - lo) * 0.12 or 1.0
    cv = Canvas(args.width, args.height, args.title)
    p = Panel(cv, PAD_L, PAD_T, args.width - PAD_L - PAD_R,
              args.height - PAD_T - PAD_B, (min(xs), max(xs)), (lo - pad, hi + pad))
    xt, xlab = _xaxis(xs, labels)
    p.frame(args.xlab or (header[xl] if header else ''), args.ylab or (header[yl] if header else ''),
            xt, None, xlab)
    pts = [(p.sx(x), p.sy(y)) for x, y in zip(xs, ys)]
    cv.polyline(pts, stroke=C_MAIN, width=2.0)
    for x, y in zip(xs, ys):
        cv.circle(p.sx(x), p.sy(y), 2.6)
    cv.polyline([(p.sx(min(xs)), p.sy(slope * min(xs) + b)),
                 (p.sx(max(xs)), p.sy(slope * max(xs) + b))],
                stroke=C_ALT, width=2.0, dash='7,5')
    cv.text(p.x0 + 8, p.y0 + 16, '趋势线 y=%.4g·x%+.4g' % (slope, b), size=11,
            anchor='start', fill=C_MUTED)
    _footer(cv, args, '趋势图')
    return cv, warns


_PARETO_FILL = ['#2b2b2b', '#9a9a9a', '#ffffff', '#e6e6e6']


def _pareto_multi(rows, header, args):
    """多期对比 Pareto：每期一根柱（同类别并列）+ 合计累计百分比曲线。
    用于「改进前 vs 改进后」同一张图对比 —— 只看得到柱子矮了多少，看不出结构变没变。"""
    li = col_index(header, args.label, 0)
    pi = col_index(header, args.period, None)
    if pi is None:
        raise ValueError('多期对比需要指定期次列 --period')
    if args.y:
        vi = col_index(header, args.y, None)
    else:
        vi = 2 if pi == 1 else 1
    if vi is None or vi in (li, pi):
        raise ValueError('多期对比需要「类别, 期次, 频数」三列；'
                         '请用 --label / --period / --y 分别指定列名')
    cats, periods, cell = [], [], {}
    for r in rows:
        if len(r) <= max(li, pi, vi):
            continue
        v = to_float(r[vi])
        if v is None:
            continue
        c = str(r[li]).strip() or '未分类'
        p = str(r[pi]).strip() or '未分期'
        if c not in cell:
            cell[c] = {}
            cats.append(c)
        if p not in periods:
            periods.append(p)
        cell[c][p] = cell[c].get(p, 0.0) + v
    if not cats or not periods:
        raise ValueError('没解析出多期数据，检查 --label / --period / --y 是否指对列')
    warns = []
    if len(periods) > 4:
        warns.append('期次 %d 个超过 4 个，分组柱会拥挤 —— 建议按两两对比分期出图'
                     % len(periods))
    tot = sum(sum(d.values()) for d in cell.values()) or 1.0
    cats.sort(key=lambda c: -sum(cell[c].values()))
    if len(cats) > 10:
        head = cats[:9]
        rest = cats[9:]
        merged = {}
        for c in rest:
            for p, v in cell[c].items():
                merged[p] = merged.get(p, 0.0) + v
        cats = head + ['其他']
        cell['其他'] = merged
        warns.append('类别超过 10 个，已合并尾部为「其他」')
    totals = [sum(cell[c].values()) for c in cats]
    vmax = max(max(cell[c].values()) for c in cats) * 1.2
    cv = Canvas(args.width, args.height, args.title)
    w = args.width - PAD_L - PAD_R
    h = args.height - PAD_T - PAD_B
    p = Panel(cv, PAD_L, PAD_T, w, h, (0, len(cats)), (0, vmax))
    p.frame(args.xlab or (header[li] if header and li < len(header) else '类别'),
            args.ylab or (header[vi] if header and vi < len(header) else '频数'),
            [i + 0.5 for i in range(len(cats))],
            nice_ticks(0, vmax, 5), cats)
    k = len(periods)
    slot = w / len(cats)
    bw = slot * 0.78 / k
    for i, c in enumerate(cats):
        base = p.x0 + i * slot + slot * 0.11
        for j, per in enumerate(periods):
            v = cell[c].get(per, 0.0)
            x = base + j * bw
            y = p.sy(v)
            cv.rect(x, y, bw * 0.92, p.sy(0) - y,
                    fill=_PARETO_FILL[j % 4],
                    stroke='none' if j < 2 else C_FRAME, width=1.1)
        cv.text(base + k * bw / 2.0, p.sy(0) + 19, '', size=10)
    # 合计累计线（在合计口径上做 Pareto）
    run, cum = 0.0, []
    for t in totals:
        run += t
        cum.append(run / tot * 100.0)
    cum[-1] = 100.0

    def sy2(pct):
        return p.sy(pct / 100.0 * vmax)
    pts = [(p.sx(i + 0.5), sy2(c)) for i, c in enumerate(cum)]
    cv.polyline(pts, stroke=C_LIMIT, width=1.8)
    if len(cum) <= 10:
        for (x, y), c in zip(pts, cum):
            cv.circle(x, y, 3.0, fill=C_LIMIT)
            cv.text(x, y - 8, '%.0f%%' % c, size=10, fill=C_LIMIT)
    y80 = sy2(80)
    cv.line(p.x0, y80, p.x0 + p.w, y80, stroke=C_LIMIT, width=1.0, dash='6,4')
    cv.text(p.x0 + p.w - 4, y80 - 5, '80% 累计线', size=10.5, anchor='end',
            fill=C_LIMIT)
    # 图例
    lx = p.x0 + 6
    ly = p.y0 + 14
    for j, per in enumerate(periods):
        cv.rect(lx, ly - 8 + j * 16, 13, 10, fill=_PARETO_FILL[j % 4],
                stroke='none' if j < 2 else C_FRAME, width=1.1)
        cv.text(lx + 19, ly + j * 16, per, size=10.5, anchor='start', fill=C_MUTED)
    key = [i for i, c in enumerate(cum) if c >= 80.0]
    if key:
        warns.append('前 %d 类贡献了 80%% 的合计问题，改进应优先落在这些类别上'
                     % (key[0] + 1))
    else:
        warns.append('没有类别累计达到 80%，说明问题分布很分散，'
                     '「抓关键少数」的思路在这个场景不成立')
    warns.append('多期对比要同时报告「总量」与「结构」：总量降了但结构没变，'
                 '说明改进只是压了规模，没解决根因')
    _footer(cv, args, '帕累托图 · 多期对比（%d 期，柱=各期频数，线=合计累计）'
            % len(periods))
    return cv, warns


def chart_pareto(rows, header, args):
    """帕累托图：降序柱 + 累积百分比折线 + 80% 参考线；给了 --period 出多期对比"""
    if args.period:
        return _pareto_multi(rows, header, args)
    li = col_index(header, args.label, 0)
    vi = col_index(header, args.y, 1)
    items = []
    for r in rows:
        if len(r) <= max(li, vi):
            continue
        v = to_float(r[vi])
        if v is None:
            continue
        items.append((str(r[li]).strip(), v))
    if not items:
        raise ValueError('没解析出「类别, 频数」两列')
    warns = []
    items.sort(key=lambda t: -t[1])
    if len(items) > 12:
        head = items[:11]
        rest = sum(v for _, v in items[11:])
        items = head + [('其他', rest)]
        warns.append('类别超过 12 个，已合并尾部为「其他」（Pareto 图建议 ≤ 10 类）')
    tot = sum(v for _, v in items) or 1.0
    cum, run = [], 0.0
    for _, v in items:
        run += v
        cum.append(run / tot * 100.0)
    cum[-1] = 100.0
    cv = Canvas(args.width, args.height, args.title)
    w = args.width - PAD_L - PAD_R
    h = args.height - PAD_T - PAD_B
    p = Panel(cv, PAD_L, PAD_T, w, h, (0, len(items)), (0, max(v for _, v in items) * 1.18))
    p.frame(args.xlab or (header[li] if header else '类别'), args.ylab or (header[vi] if header else '频数'),
            [i + 0.5 for i in range(len(items))],
            nice_ticks(0, max(v for _, v in items) * 1.18, 5),
            [t[0] for t in items])
    bw = w / len(items) * 0.62
    for i, (name, v) in enumerate(items):
        cx = p.sx(i + 0.5)
        y = p.sy(v)
        cv.rect(cx - bw / 2, y, bw, p.sy(0) - y, fill=C_MAIN if i < 3 else C_MUTED)
        cv.text(cx, y - 6, fmt(v), size=10.5, fill=C_TEXT)
    # 累积线（右边 0-100%）
    def sy2(pct):
        return p.sy(pct / 100.0 * max(v for _, v in items) * 1.18)
    pts = [(p.sx(i + 0.5), sy2(c)) for i, c in enumerate(cum)]
    cv.polyline(pts, stroke=C_LIMIT, width=1.8)
    for (x, y), c in zip(pts, cum):
        cv.circle(x, y, 3.0, fill=C_LIMIT)
        cv.text(x, y - 8, '%.0f%%' % c, size=10, fill=C_LIMIT)
    y80 = sy2(80)
    cv.line(p.x0, y80, p.x0 + p.w, y80, stroke=C_LIMIT, width=1.0, dash='6,4')
    cv.text(p.x0 + p.w - 4, y80 - 5, '80% 累计线', size=10.5, anchor='end', fill=C_LIMIT)
    key = [i for i, c in enumerate(cum) if c >= 80.0]
    if key:
        warns.append('前 %d 类贡献了 80%% 的问题，改进应优先落在这些类别上'
                     % (key[0] + 1))
    _footer(cv, args, '帕累托图（柱=频数，折线=累计占比）')
    return cv, warns


# ---------------------------------------------------------------- 判异准则
#
# 为什么必须做这一步
# ------------------
# 只标「越界点」（超 3σ）只能发现 8 类失控形态里的 1 类。国内质量管理教材与
# GB/T 4091 / ISO 7870 给出的是**八条判异准则**（俗称「西方电气规则」的完整版）：
#   ① 1 点落在 A 区之外（超出 3σ）
#   ② 连续 9 点落在中心线同一侧
#   ③ 连续 6 点递增或递减
#   ④ 连续 14 点中相邻点交替上下
#   ⑤ 连续 3 点中有 2 点落在 A 区（同侧，即超出 2σ）
#   ⑥ 连续 5 点中有 4 点落在 B 区之外（同侧，即超出 1σ）
#   ⑦ 连续 15 点落在 C 区（1σ 以内）
#   ⑧ 连续 8 点落在中心线两侧、且无一点落在 C 区
# 答辩时被问「你怎么判断过程受控」，只答「看有没有超出控制限」是会被追着问的。
#
# 分区（每侧）：C 区 = 中心线~1σ，B 区 = 1σ~2σ，A 区 = 2σ~3σ。

_WE_RULE_DESC = {
    1: '1 点超出 3σ（A 区外）',
    2: '连续 9 点落在中心线同侧',
    3: '连续 6 点递增或递减',
    4: '连续 14 点交替上下',
    5: '连续 3 点中有 2 点超出 2σ 且同侧',
    6: '连续 5 点中有 4 点超出 1σ 且同侧',
    7: '连续 15 点都落在 1σ 以内',
    8: '连续 8 点都在 1σ 之外',
}


def _we_rules(stat, cl, sigmas):
    """按八条判异准则扫描序列。

    stat   : 逐点统计量（子组均值 / 不合格品率 / …）
    cl     : 中心线
    sigmas : 逐点的 1σ（长度同 stat；计数型控制图逐期 σ 不等，故用列表）
    返回   : {规则号: [命中窗口的结束下标, ...]}，只含被触发的规则。
    """
    k = len(stat)
    hits = {}

    def add(rule, idxs):
        if idxs:
            hits.setdefault(rule, [])
            hits[rule].extend(idxs)

    dev = [(v - cl) / s if (s and s > 0) else 0.0 for v, s in zip(stat, sigmas)]

    # ① 超 3σ（A 区之外）
    add(1, [i for i, d in enumerate(dev) if abs(d) > 3])

    # ② 连续 9 点同侧
    run = 1
    for i in range(1, k):
        run = run + 1 if dev[i] * dev[i - 1] > 0 else 1
        if run >= 9:
            add(2, [i])

    # ③ 连续 6 点递增或递减
    run = 1
    for i in range(1, k):
        d1 = stat[i] - stat[i - 1]
        d0 = stat[i - 1] - stat[i - 2] if i >= 2 else 0.0
        run = run + 1 if (i >= 2 and d1 * d0 > 0) else 1
        if run >= 6:
            add(3, [i])

    # ④ 连续 14 点交替上下
    run = 1
    for i in range(2, k):
        a = stat[i] - stat[i - 1]
        b = stat[i - 1] - stat[i - 2]
        run = run + 1 if a * b < 0 else 1
        if run >= 14:
            add(4, [i])

    # ⑤ 连续 3 点中 2 点超出 2σ 且同侧
    for i in range(2, k):
        w = dev[i - 2:i + 1]
        if any(sum(1 for d in w if sgn * d > 2) >= 2 for sgn in (1, -1)):
            add(5, [i])

    # ⑥ 连续 5 点中 4 点超出 1σ 且同侧
    for i in range(4, k):
        w = dev[i - 4:i + 1]
        if any(sum(1 for d in w if sgn * d > 1) >= 4 for sgn in (1, -1)):
            add(6, [i])

    # ⑦ 连续 15 点落在 1σ 以内
    run = 0
    for i in range(k):
        run = run + 1 if abs(dev[i]) < 1 else 0
        if run >= 15:
            add(7, [i])

    # ⑧ 连续 8 点都落在 1σ 之外（两侧均可）
    run = 0
    for i in range(k):
        run = run + 1 if abs(dev[i]) > 1 else 0
        if run >= 8:
            add(8, [i])
    return hits


def _we_summary(hits):
    """把判异结果压成一句话，供告警文本用"""
    if not hits:
        return ''
    parts = []
    for r in sorted(hits):
        parts.append('第%d条（%s）命中 %d 处' % (r, _WE_RULE_DESC[r], len(hits[r])))
    return '；'.join(parts)


def _we_report(cv, panel, xs, stat, hits, sigmas, cl):
    """在图上把命中的判异点圈出来（用方框区分于越界点的实心圆）"""
    marks = set()
    for r, idxs in hits.items():
        if r == 1:
            continue                      # ① 已由越界实心圆表示，不重复标
        marks.update(idxs)
    for i in sorted(marks):
        if i >= len(xs) or i >= len(stat):
            continue
        x, y = panel.sx(xs[i]), panel.sy(stat[i])
        cv.circle(x, y, 5.4, fill='none', stroke=C_LIMIT, width=1.3)


def chart_control(rows, header, args):
    """X̄-R 控制图：均值图 + 极差图"""
    gi = col_index(header, args.group, None)
    vi = col_index(header, args.value, None)
    two_col = (header and len(header) >= 2) or (rows and len(rows[0]) >= 2)
    if gi is None and vi is None and two_col:
        gi, vi = 0, 1          # 两列且未指定：第 1 列作组号、第 2 列作值
    groups = []
    gnames = []
    if gi is not None and vi is not None and gi != vi:
        bucket = {}
        order = []
        for r in rows:
            if len(r) <= max(gi, vi):
                continue
            v = to_float(r[vi])
            if v is None:
                continue
            g = str(r[gi]).strip() or '未分组'
            if g not in bucket:
                bucket[g] = []
                order.append(g)
            bucket[g].append(v)
        groups = [bucket[g] for g in order]
        gnames = order
    else:
        # 单列模式：CSV 只有「值」一列 → 用 --n 连续切分
        ci = vi if vi is not None else 0
        vals = []
        for r in rows:
            if len(r) <= ci:
                continue
            v = to_float(r[ci])
            if v is not None:
                vals.append(v)
        n = max(2, int(args.n or 5))
        groups = [vals[i:i + n] for i in range(0, len(vals), n)
                  if len(vals[i:i + n]) == n]
        gnames = [str(i + 1) for i in range(len(groups))]
    warns = []
    single = [g for g in groups if len(g) < 2]
    if single:
        groups = [g for g in groups if len(g) >= 2]
        warns.append('有 %d 个子组只含 1 个观测值，已剔除（控制图子组需 ≥ 2 个值）'
                     % len(single))
    if len(groups) < 2:
        raise ValueError('子组数不足 2，无法做控制图（检查 --group/--value 或 --n）')
    ns = set(len(g) for g in groups)
    if len(ns) > 1:
        warns.append('各子组样本量不一致（%s），控制限系数按子组 %d 计算'
                     % ('/'.join(str(x) for x in sorted(ns)), len(groups[0])))
    n = len(groups[0])
    A2 = {2: 1.880, 3: 1.023, 4: 0.729, 5: 0.577, 6: 0.483, 7: 0.419, 8: 0.373,
          9: 0.337, 10: 0.308}
    D3 = {2: 0, 3: 0, 4: 0, 5: 0, 6: 0, 7: 0.076, 8: 0.136, 9: 0.184, 10: 0.223}
    D4 = {2: 3.267, 3: 2.574, 4: 2.282, 5: 2.114, 6: 2.004, 7: 1.924, 8: 1.864,
          9: 1.816, 10: 1.777}
    if n > 10:
        warns.append('子组 n=%d > 10，超出常用系数表范围，已按 n=10 系数近似' % n)
        nn = 10
    else:
        nn = n
    means = [sum(g) / len(g) for g in groups]
    rngs = [max(g) - min(g) for g in groups]
    xbar = sum(means) / len(means)
    rbar = sum(rngs) / len(rngs)
    ucl_x, lcl_x = xbar + A2[nn] * rbar, xbar - A2[nn] * rbar
    ucl_r, lcl_r = D4[nn] * rbar, D3[nn] * rbar
    if len(means) < 20:
        warns.append('子组数 %d < 20，控制限可靠性有限（建议 ≥ 25 组）' % len(means))

    cv = Canvas(args.width, args.height if args.height >= 760 else 820, args.title)
    pad = 56
    ph = (cv.h - PAD_T - 60 - pad) / 2.0
    xs = list(range(1, len(groups) + 1))
    # 均值图
    lo = min(min(means), lcl_x)
    hi = max(max(means), ucl_x)
    if args.usl is not None:
        hi = max(hi, args.usl)
    if args.lsl is not None:
        lo = min(lo, args.lsl)
    m = (hi - lo) * 0.15 or 1.0
    p1 = Panel(cv, PAD_L, PAD_T + 16, cv.w - PAD_L - PAD_R, ph, (0.5, len(groups) + 0.5),
               (lo - m, hi + m))
    p1.frame('', args.ylab or '子组均值', xs if len(xs) <= 25 else None,
             None)
    p1.hline(ucl_x, 'UCL %.5g' % ucl_x)
    p1.hline(xbar, 'X̄ %.5g' % xbar, stroke=C_MUTED, label_side='left')
    p1.hline(lcl_x, 'LCL %.5g' % lcl_x)
    if args.usl is not None:
        p1.hline(args.usl, '标准上限 USL', stroke='#7a3fb0', dash='2,3', label_side='right')
    if args.lsl is not None:
        p1.hline(args.lsl, '标准下限 LSL', stroke='#7a3fb0', dash='2,3', label_side='right')
    pts = [(p1.sx(x), p1.sy(v)) for x, v in zip(xs, means)]
    cv.polyline(pts, stroke=C_MAIN, width=1.8)
    out1 = 0
    for x, v in zip(xs, means):
        bad = v > ucl_x + 1e-12 or v < lcl_x - 1e-12
        cv.circle(p1.sx(x), p1.sy(v), 3.6 if bad else 2.4, fill=C_LIMIT if bad else C_MAIN)
        if bad:
            out1 += 1
    # ★ 八条判异准则（均值图）：1σ = (UCL - CL)/3
    sig_x = A2[nn] * rbar / 3.0
    hits1 = _we_rules(means, xbar, [sig_x] * len(means))
    _we_report(cv, p1, xs, means, hits1, [sig_x] * len(means), xbar)
    cv.text(PAD_L + 4, PAD_T + 6, '① 均值图 X̄  (n=%d)' % n, size=12.5, anchor='start',
            weight='bold')
    # 极差图
    lo2 = min(min(rngs), lcl_r)
    hi2 = max(max(rngs), ucl_r)
    m2 = (hi2 - lo2) * 0.15 or 1.0
    p2 = Panel(cv, PAD_L, PAD_T + 16 + ph + pad, cv.w - PAD_L - PAD_R, ph,
               (0.5, len(groups) + 0.5), (lo2 - m2, hi2 + m2))
    p2.frame(args.xlab or '子组序号', args.ylab or '子组极差 R',
             xs if len(xs) <= 25 else None, None)
    p2.hline(ucl_r, 'UCL %.5g' % ucl_r)
    p2.hline(rbar, 'R̄ %.5g' % rbar, stroke=C_MUTED, label_side='left')
    if lcl_r > 0:
        p2.hline(lcl_r, 'LCL %.5g' % lcl_r)
    pts2 = [(p2.sx(x), p2.sy(v)) for x, v in zip(xs, rngs)]
    cv.polyline(pts2, stroke=C_MAIN, width=1.8)
    out2 = 0
    for x, v in zip(xs, rngs):
        bad = v > ucl_r + 1e-12 or (lcl_r > 0 and v < lcl_r - 1e-12)
        cv.circle(p2.sx(x), p2.sy(v), 3.6 if bad else 2.4, fill=C_LIMIT if bad else C_MAIN)
        if bad:
            out2 += 1
    # ★ 八条判异准则（极差图）：1σ = (UCL_R - R̄)/3
    sig_r = rbar * (D4[nn] - 1.0) / 3.0
    hits2 = _we_rules(rngs, rbar, [sig_r] * len(rngs)) if sig_r > 0 else {}
    if sig_r > 0:
        _we_report(cv, p2, xs, rngs, hits2, [sig_r] * len(rngs), rbar)
    cv.text(PAD_L + 4, PAD_T + 16 + ph + pad - 10, '② 极差图 R', size=12.5,
            anchor='start', weight='bold')
    if out1:
        warns.append('均值图有 %d 个子组越界（判异准则①），说明过程受特殊原因影响'
                     '（先查原因再算 Cpk）' % out1)
    if out2:
        warns.append('极差图有 %d 个子组越界（判异准则①），说明组内波动不稳定' % out2)
    if args.usl is not None or args.lsl is not None:
        warns.append('已叠加外部标准限值（USL/LSL，紫色虚线）——注意它和控制限（UCL/LCL，由数据算出）'
                     '是两回事：控制限判断「过程稳不稳」，标准限判断「规格达不达标」；极差图不叠加规格限')
    # 除①之外的判异命中：这些点都没越界，只看越界是发现不了的
    extra1 = {r: v for r, v in hits1.items() if r != 1}
    extra2 = {r: v for r, v in hits2.items() if r != 1}
    if extra1:
        warns.append('均值图判异（未越界但已异常）：%s —— 论文里不能只写'
                     '"无点超出控制限即受控"' % _we_summary(extra1))
    if extra2:
        warns.append('极差图判异（未越界但已异常）：%s' % _we_summary(extra2))
    if not hits1 and not hits2:
        warns.append('八条判异准则均未命中，可判定过程处于统计受控状态'
                     '（论文里建议写明用了 GB/T 4091 八条准则，而不是只说"看图"）')
    _footer(cv, args, 'X̄-R 控制图（n=%d，共 %d 组）· 含八条判异准则' % (n, len(groups)))
    return cv, warns


def chart_scurve(rows, header, args):
    """S 曲线 / EVM：累积计划 vs 累积实际"""
    xi = col_index(header, args.x, 0)
    ycols = [1] if len(rows[0]) > 1 else []
    if args.y:
        idx = [col_index(header, n, None) for n in args.y.split(',') if n.strip()]
        idx = [i for i in idx if i is not None]
        if idx:
            ycols = idx
    elif header and len(header) > 2:
        ycols = list(range(1, len(header)))
    xs, xraw, series, names = [], [], [], []
    for j, ci in enumerate(ycols):
        acc, col = 0.0, []
        for r in rows:
            if len(r) <= ci:
                col.append(None)
                continue
            v = to_float(r[ci])
            acc += (v or 0.0)
            col.append(acc)
        series.append(col)
        names.append(header[ci] if header and ci < len(header) else '序列%d' % (j + 1))
    xparsed = [as_date(r[xi]) if len(r) > xi else None for r in rows]
    if not any(xparsed):
        xs = list(range(1, len(rows) + 1))
        xraw = [str(r[xi]).strip() if len(r) > xi else str(i + 1) for i, r in enumerate(rows)]
        warns = ['S 曲线 X 列无法解析为日期/数值，已按行序号（期次序号）绘制；'
                 '要按真实时间顺序请把 X 列改成「2025-01」这类可排序格式']
    else:
        ok = [i for i, x in enumerate(xparsed) if x is not None]
        xs = [xparsed[i] for i in ok]
        xraw = [str(r[xi]).strip() if len(r) > xi else '' for i in ok]
        series = [[s[i] for i in ok] for s in series]
        warns = []
        if len(ok) < len(rows):
            bad = [str(r[xi]).strip() for i, r in enumerate(rows) if xparsed[i] is None]
            warns.append('S 曲线 X 列有 %d 行无法解析为日期/数值，已跳过：%s'
                         % (len(bad), '、'.join('「%s」' % b for b in bad)))
    if len(xs) < 2:
        raise ValueError('S 曲线至少需要 2 个期次')
    warns = warns + ['S 曲线按「逐期值累加」计算；若你的 CSV 里已是累计值，请改用 runchart/trend'] \
        + _dup_x_warn(xs)
    hi = max(max(s) for s in series)
    cv = Canvas(args.width, args.height, args.title)
    p = Panel(cv, PAD_L, PAD_T, args.width - PAD_L - PAD_R,
              args.height - PAD_T - PAD_B, (min(xs), max(xs)), (0, hi * 1.12))
    n = len(xs)
    xt, xlab = _xaxis(xs, xraw)
    p.frame(args.xlab or (header[xi] if header else '期次'),
            args.ylab or '累计值', xt, None, xlab)
    for j, s in enumerate(series):
        col = C_MAIN if j == 0 else C_ALT
        cv.polyline([(p.sx(x), p.sy(v)) for x, v in zip(xs, s)], stroke=col, width=2.2)
        for x, v in zip(xs, s):
            cv.circle(p.sx(x), p.sy(v), 2.6, fill=col)
        cv.text(p.sx(xs[-1]) - 6, p.sy(s[-1]) - 8, names[j], size=11, anchor='end',
                fill=col)
    if len(series) >= 2:
        d = series[1][-1] - series[0][-1]
        warns.append('末期累计偏差 = %s（实际−计划）；正文需说明偏差原因' % fmt(d))
    _footer(cv, args, 'S 曲线（累计曲线）')
    return cv, warns


def chart_gantt(rows, header, args):
    """甘特图"""
    ni = col_index(header, args.label, 0)
    si = col_index(header, args.start, 1)
    ei = col_index(header, args.end, 2)
    tasks = []
    lab_of = {}
    for r in rows:
        if len(r) <= max(ni, si, ei):
            continue
        s, e = as_date(r[si]), as_date(r[ei])
        if s is None or e is None:
            continue
        tasks.append((str(r[ni]).strip(), s, e))
        lab_of[s] = str(r[si]).strip()
        lab_of[e] = str(r[ei]).strip()
    if not tasks:
        raise ValueError('没解析出「任务名, 开始, 结束」三列')
    warns = []
    if len(tasks) > 18:
        warns.append('任务 %d 条过多，建议拆成多张图或只保留关键路径' % len(tasks))
    lo = min(t[1] for t in tasks)
    hi = max(t[2] for t in tasks)
    h = max(280, 96 + 30 * len(tasks))
    cv = Canvas(args.width, h, args.title)
    p = Panel(cv, 232, PAD_T - 10, args.width - 232 - 60, h - PAD_T - 46,
              (lo, hi), (0, len(tasks)))
    cv.rect(p.x0, p.y0, p.w, p.h, fill='#ffffff', stroke=C_FRAME, width=1.2)
    keys = sorted(lab_of)
    step = max(1, len(keys) // 7)
    for t in keys[::step]:
        x = p.sx(t)
        if p.x0 - 0.5 <= x <= p.x0 + p.w + 0.5:
            cv.line(x, p.y0, x, p.y0 + p.h, stroke=C_GRID, width=0.8)
            cv.text(x, p.y0 + p.h + 18, lab_of[t], size=10.5, fill=C_MUTED,
                    rotate=-28 if len(keys) > 8 else None)
    for i, (name, s, e) in enumerate(tasks):
        y = p.y0 + p.h - (i + 0.5) * (p.h / len(tasks))
        bh = min(16.0, p.h / len(tasks) * 0.55)
        x1, x2 = p.sx(s), p.sx(max(e, s + (hi - lo) * 0.004))
        cv.rect(x1, y - bh / 2, max(2.0, x2 - x1), bh,
                fill=C_MAIN if i % 2 == 0 else C_MUTED)
        cv.text(p.x0 - 10, y + 4, name, size=11.5, anchor='end', fill=C_TEXT)
    if args.xlab:
        cv.text(p.x0 + p.w / 2.0, p.y0 + p.h + 34, args.xlab, size=12)
    _footer(cv, args, '甘特图')
    return cv, warns


def chart_ipa(rows, header, args):
    """IPA 象限图（重要性-满意度）"""
    ni = col_index(header, args.label, 0)
    ii = col_index(header, args.group, 1)
    si = col_index(header, args.value, 2)
    items = []
    for r in rows:
        if len(r) <= max(ni, ii, si):
            continue
        a, b = to_float(r[ii]), to_float(r[si])
        if a is None or b is None:
            continue
        items.append((str(r[ni]).strip(), a, b))
    if not items:
        raise ValueError('没解析出「名称, 重要性, 满意度」三列')
    warns = []
    if len(items) < 5:
        warns.append('指标只有 %d 个，IPA 象限图建议 ≥ 8 个指标才好看' % len(items))
    mx = sum(t[1] for t in items) / len(items)
    my = sum(t[2] for t in items) / len(items)
    cv = Canvas(args.width, args.height, args.title)
    p = Panel(cv, PAD_L + 10, PAD_T, args.width - PAD_L - PAD_R - 10,
              args.height - PAD_T - PAD_B, (min(t[1] for t in items) * 0.98,
                                            max(t[1] for t in items) * 1.02),
              (min(t[2] for t in items) * 0.98, max(t[2] for t in items) * 1.02))
    # 象限底色
    xm, ym = p.sx(mx), p.sy(my)
    cv.rect(p.x0, p.y0, xm - p.x0, ym - p.y0, fill='#f7f7f7')
    cv.rect(xm, ym, p.x0 + p.w - xm, p.y0 + p.h - ym, fill='#f7f7f7')
    p.frame(args.xlab or '重要性', args.ylab or '满意度', None, None)
    p.hline(my, '均值 %.4g' % my, stroke=C_MUTED, dash='5,4')
    cv.line(xm, p.y0, xm, p.y0 + p.h, stroke=C_MUTED, width=1.1, dash='5,4')
    for tag, x, y, anch in (
            ('Ⅱ 优先改进区', p.x0 + 8, p.y0 + 18, 'start'),
            ('Ⅰ 继续保持区', p.x0 + p.w - 8, p.y0 + 18, 'end'),
            ('Ⅳ 次要改进区', p.x0 + 8, p.y0 + p.h - 10, 'start'),
            ('Ⅲ 供给过度区', p.x0 + p.w - 8, p.y0 + p.h - 10, 'end')):
        cv.text(x, y, tag, size=12, fill=C_MUTED, weight='bold', anchor=anch)
    for name, a, b in items:
        cv.circle(p.sx(a), p.sy(b), 5.0, fill=C_MAIN)
        cv.text(p.sx(a) + 8, p.sy(b) + 4, name, size=10.5, anchor='start')
    q2 = [t[0] for t in items if t[1] >= mx and t[2] < my]
    q4 = [t[0] for t in items if t[1] < mx and t[2] < my]
    if q2:
        warns.append('落在「优先改进区」的有：%s（改进方案应优先覆盖）' % '、'.join(q2[:6]))
    elif q4:
        warns.append('无指标落在「优先改进区」；最低优先级的为：%s' % '、'.join(q4[:6]))
    _footer(cv, args, 'IPA 象限图（横轴重要性，纵轴满意度）')
    return cv, warns


def chart_radar(rows, header, args):
    """雷达图：多维评价结果"""
    li = col_index(header, args.label, 0)
    dims, series, names = [], [], []
    cols = [i for i in range(1, len(rows[0]))] if rows else []
    for r in rows:
        if len(r) <= li:
            continue
        dims.append(str(r[li]).strip())
    for j, ci in enumerate(cols):
        col, ok = [], True
        for r in rows:
            v = to_float(r[ci]) if len(r) > ci else None
            if v is None:
                ok = False
                break
            col.append(v)
        if ok and col:
            series.append(col)
            names.append(header[ci] if header and ci < len(header) else '序列%d' % (j + 1))
    if len(dims) < 3 or not series:
        raise ValueError('雷达图至少需要 3 个维度，且每行末列是数值')
    warns = []
    if len(dims) > 10:
        warns.append('维度 %d 个偏多，雷达图建议 5-8 个维度' % len(dims))
    hi = max(max(s) for s in series)
    hi = hi * 1.05 if hi else 1.0
    cv = Canvas(args.width, args.height, args.title)
    cx = args.width / 2.0
    cy = PAD_T + (args.height - PAD_T - PAD_B) / 2.0
    R = min(args.width, args.height - PAD_T - PAD_B) / 2.0 - 46
    n = len(dims)
    for lv in (0.25, 0.5, 0.75, 1.0):
        pts = []
        for i in range(n):
            ang = -math.pi / 2 + 2 * math.pi * i / n
            pts.append((cx + math.cos(ang) * R * lv, cy + math.sin(ang) * R * lv))
        cv.polygon(pts, fill='none', stroke=C_GRID, width=1.0)
    for i in range(n):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        cv.line(cx, cy, cx + math.cos(ang) * R, cy + math.sin(ang) * R,
                stroke=C_GRID, width=1.0)
        lx = cx + math.cos(ang) * (R + 16)
        ly = cy + math.sin(ang) * (R + 16) + 4
        anchor = 'middle'
        if math.cos(ang) > 0.3:
            anchor = 'start'
        elif math.cos(ang) < -0.3:
            anchor = 'end'
        cv.text(lx, ly, dims[i], size=11)
    for j, s in enumerate(series):
        pts = []
        for i, v in enumerate(s[:n]):
            ang = -math.pi / 2 + 2 * math.pi * i / n
            pts.append((cx + math.cos(ang) * R * (v / hi), cy + math.sin(ang) * R * (v / hi)))
        col = C_MAIN if j == 0 else C_ALT
        cv.polygon(pts, fill=col, stroke=col, width=1.6, op=0.18 if j == 0 else 0.0)
        cv.polyline(pts + [pts[0]], stroke=col, width=2.0,
                    dash=None if j == 0 else '7,4')
        for x, y in pts:
            cv.circle(x, y, 2.6, fill=col)
        cv.text(cv.w - 20, 54 + j * 18, names[j], size=11.5, fill=col,
                anchor='end')
    _footer(cv, args, '雷达图')
    return cv, warns


def chart_burndown(rows, header, args):
    """燃尽图：理想剩余 vs 实际剩余"""
    xi = col_index(header, args.x, 0)
    series, names = [], []
    for ci in range(1, len(rows[0]) if rows else 1):
        col, ok = [], True
        for r in rows:
            v = to_float(r[ci]) if len(r) > ci else None
            if v is None:
                ok = False
                break
            col.append(v)
        if ok and col:
            series.append(col)
            names.append(header[ci] if header and ci < len(header) else '序列%d' % (ci))
    if len(series) < 2:
        raise ValueError('燃尽图需要两列：理想剩余、实际剩余')
    n = len(series[0])
    xs = list(range(n))
    hi = max(max(s) for s in series)
    warns = []
    tp = series[1][-1] - series[0][-1]
    if tp > 0:
        warns.append('期末仍有 %s 未完成（实际−理想），正文需解释剩余量' % fmt(tp))
    cv = Canvas(args.width, args.height, args.title)
    p = Panel(cv, PAD_L, PAD_T, args.width - PAD_L - PAD_R,
              args.height - PAD_T - PAD_B, (0, max(1, n - 1)), (0, hi * 1.08))
    labels = [str(r[xi]).strip() if len(r) > xi else str(i) for i, r in enumerate(rows)]
    p.frame(args.xlab or (header[xi] if header else '迭代日'),
            args.ylab or '剩余工作量', xs, None, labels)
    cv.polyline([(p.sx(x), p.sy(v)) for x, v in zip(xs, series[0])],
                stroke=C_ALT, width=1.8, dash='7,5')
    cv.polyline([(p.sx(x), p.sy(v)) for x, v in zip(xs, series[1])],
                stroke=C_MAIN, width=2.2)
    for x, v in zip(xs, series[1]):
        cv.circle(p.sx(x), p.sy(v), 2.8)
    cv.text(p.x0 + 8, p.y0 + 16, '虚线=理想剩余  实线=实际剩余', size=11,
            anchor='start', fill=C_MUTED)
    _footer(cv, args, '燃尽图')
    return cv, warns


# ------------------------------------------------- 计数型控制图（p / np / c / u）
#
# 什么时候用计数型，什么时候用 X̄-R：
#   X̄-R（chart_control）—— 能测出「数值」的指标：外径、时长、金额、温度
#   p / np / c / u       —— 只能数「个数」的指标：不合格品数、差错件数、故障次数、缺陷点
# 政务办件差错率、支付失败率、物流破损率、软件缺陷密度 全是计数型，用 X̄-R 是外行错误。

def _attr_items(rows, header, args):
    """抽出 (标签, 不良/缺陷数, 样本量)；样本量缺失记 None。
    默认列序：第 1 列期次、第 2 列计数、第 3 列样本量（可用 --x/--value/--ncol 覆盖）"""
    li = col_index(header, args.x, 0)
    di = col_index(header, args.value, 1)
    ni = col_index(header, args.ncol, None)
    out = []
    for i, r in enumerate(rows):
        if len(r) <= di:
            continue
        d = to_float(r[di])
        if d is None:
            continue
        lab = str(r[li]).strip() if len(r) > li else str(i + 1)
        n = None
        if ni is not None:
            n = to_float(r[ni]) if len(r) > ni else None
        elif len(r) > di + 1:
            n = to_float(r[di + 1])      # 第三列自动当样本量
        out.append((lab, d, n))
    return out


def _attr_calc(items, kind, args):
    """按图种算出中心线与逐期控制限。返回 (标签, 统计量, CL, UCL[], LCL[], y轴名, warns)"""
    labs = [t[0] for t in items]
    ds = [t[1] for t in items]
    ns = [t[2] for t in items]
    k = len(ds)
    warns = []
    if k < 20:
        warns.append('期数 %d < 20，控制限可靠性有限（计数型控制图建议 ≥ 20~25 期）' % k)
    if kind in ('p', 'np', 'z'):
        if any(n is None or n <= 0 for n in ns):
            raise ValueError('p 图 / np 图 / z 图必须给「样本量」列（第 3 列，或用 --ncol 指定列名）——'
                             '不给样本量就算不出不合格品率')
        if kind == 'np':
            if len(set(ns)) > 1:
                warns.append('np 图要求各期样本量恒定，实测有 %d 种取值，结果不可靠 ——'
                             '样本量不等请改用 p 图' % len(set(ns)))
            n0 = ns[0]
            pbar = sum(ds) / (n0 * k)
            if pbar <= 0:
                raise ValueError('不合格数为 0，算不出 np 图控制限')
            sd = math.sqrt(n0 * pbar * (1 - pbar))
            stat = list(ds)
            cl = n0 * pbar
            ucls = [cl + 3 * sd] * k
            raws = [cl - 3 * sd] * k
            yname = '不合格品数 np'
        else:
            pbar = sum(ds) / sum(ns)
            if pbar <= 0:
                raise ValueError('不合格数为 0，算不出 p 图控制限')
            ratio = (max(ns) / min(ns)) if min(ns) > 0 else float('inf')
            if kind == 'z':
                # ★ 标准化 z 图：z_i = (p_i - p̄)/√(p̄(1-p̄)/n_i)
                # 各期样本量悬殊时，p 图的限宽随 n 变化、点之间不可比；
                # z 图把每期都换算到「均值 0、1σ=1」的同一尺度，限固定为 ±3。
                stat = [(d / n - pbar) / math.sqrt(pbar * (1 - pbar) / n)
                        for d, n in zip(ds, ns)]
                cl = 0.0
                ucls = [3.0] * k
                raws = [-3.0] * k
                yname = '标准化 z'
                warns.append('z 图已按各期样本量标准化，控制限固定为 ±3 —— '
                             '八条判异准则按等限情形直接适用')
                if ratio <= 3:
                    warns.append('各期样本量最大/最小仅 %.1f 倍（并不悬殊），'
                                 '用 p 图即可，不必用 z 图' % ratio)
            else:
                stat = [d / n for d, n in zip(ds, ns)]
                cl = pbar
                ucls = [pbar + 3 * math.sqrt(pbar * (1 - pbar) / n) for n in ns]
                raws = [pbar - 3 * math.sqrt(pbar * (1 - pbar) / n) for n in ns]
                yname = '不合格品率 p'
                if min(ns) < 50:
                    warns.append('最小样本量 %g < 50，p 图控制限不稳定（建议每期 ≥ 50）'
                                 % min(ns))
                if ratio > 3:
                    warns.append('★ 各期样本量悬殊（最大/最小 = %.1f 倍）：p 图的控制限宽度'
                                 '随样本量变化，点与点之间不可横向比较 —— '
                                 '建议改用 --type zchart（标准化 z 图）' % ratio)
    else:
        if kind == 'c':
            if any(n is not None for n in ns) and len(set(ns)) > 1:
                warns.append('c 图要求各期样本单位数恒定，实测不等 —— 请改用 u 图')
            cbar = sum(ds) / k
            stat = list(ds)
            cl = cbar
            s = math.sqrt(cbar)
            ucls = [cbar + 3 * s] * k
            raws = [cbar - 3 * s] * k
            yname = '缺陷数 c'
        else:
            if all(n is None for n in ns):
                warns.append('u 图未给样本单位数，按 n=1 处理（此时等价于 c 图）')
            ns_eff = [n if (n and n > 0) else 1.0 for n in ns]
            ubar = sum(ds) / sum(ns_eff)
            stat = [d / n for d, n in zip(ds, ns_eff)]
            cl = ubar
            ucls = [ubar + 3 * math.sqrt(ubar / n) for n in ns_eff]
            raws = [ubar - 3 * math.sqrt(ubar / n) for n in ns_eff]
            yname = '单位缺陷数 u'
        if cl < 5:
            warns.append('中心线 %.4g < 5，Poisson 的正态近似较差，控制限仅供参考' % cl)
    if kind == 'z':
        lcls = list(raws)        # z 图的下控制限本来就是负值（−3），不能截断到 0
    else:
        lcls = [max(0.0, v) for v in raws]
        if any(v < 0 for v in raws):
            warns.append('有 %d 期算出的 LCL 为负，已按惯例截断为 0'
                         % sum(1 for v in raws if v < 0))
    return labs, stat, cl, ucls, lcls, yname, warns


def _attr_chart(rows, header, args, kind):
    items = _attr_items(rows, header, args)
    if len(items) < 2:
        raise ValueError('解析出的期数不足 2，检查 CSV 是否为「期次, 计数[, 样本量]」')
    labs, stat, cl, ucls, lcls, yname, warns = _attr_calc(items, kind, args)

    cv = Canvas(args.width, args.height, args.title)
    lo = min(min(stat), min(lcls))
    hi = max(max(stat), max(ucls))
    m = (hi - lo) * 0.16 or 1.0
    xs = list(range(1, len(stat) + 1))
    p = Panel(cv, PAD_L, PAD_T, args.width - PAD_L - PAD_R,
              args.height - PAD_T - PAD_B, (0.5, len(stat) + 0.5), (lo - m, hi + m))
    xt = xs if len(xs) <= 25 else None
    p.frame(args.xlab or '期次', args.ylab or yname, xt, None, labs if xt else None)

    # 控制限：逐期限不等时画成折线（等限时退化为一条水平线，同一套代码）
    for arr, nm, side in ((ucls, 'UCL', 'end'), (lcls, 'LCL', 'end')):
        cv.polyline([(p.sx(x), p.sy(v)) for x, v in zip(xs, arr)],
                    stroke=C_LIMIT, width=1.2, dash='5,4')
        cv.text(p.sx(xs[-1]) - 2, p.sy(arr[-1]) - 6, nm, size=10.5,
                anchor=side, fill=C_LIMIT)
    p.hline(cl, 'CL %.5g' % cl, stroke=C_MUTED, dash='6,4', label_side='left')

    cv.polyline([(p.sx(x), p.sy(v)) for x, v in zip(xs, stat)],
                stroke=C_MAIN, width=1.8)
    out = 0
    for x, v, u, l in zip(xs, stat, ucls, lcls):
        bad = v > u + 1e-12 or v < l - 1e-12
        cv.circle(p.sx(x), p.sy(v), 3.6 if bad else 2.4,
                  fill=C_LIMIT if bad else C_MAIN)
        if bad:
            out += 1
            cv.text(p.sx(x), p.sy(v) - 10, fmt(v), size=10, fill=C_LIMIT)
    # ★ 八条判异准则：1σ = (UCL − CL)/3（p / u 图逐期限不等，故逐点算 σ）
    sigmas = [(u - cl) / 3.0 for u in ucls]
    hits = _we_rules(stat, cl, sigmas)
    _we_report(cv, p, xs, stat, hits, sigmas, cl)
    if out:
        warns.append('有 %d 期越界（判异准则①），过程受特殊原因影响 —— 先查明原因，'
                     '不要在论文里直接删点' % out)
    extra = {r: v for r, v in hits.items() if r != 1}
    if extra:
        warns.append('判异（未越界但已异常）：%s —— 只写「无越界即受控」是不完整的'
                     % _we_summary(extra))
    names = {'p': 'p 控制图（不合格品率）', 'np': 'np 控制图（不合格品数）',
             'c': 'c 控制图（缺陷数）', 'u': 'u 控制图（单位缺陷数）',
             'z': 'z 控制图（标准化不合格品率）'}
    _footer(cv, args, '%s · %d 期 · 含八条判异准则' % (names[kind], len(stat)))
    return cv, warns


def chart_pchart(rows, header, args):
    return _attr_chart(rows, header, args, 'p')


def chart_npchart(rows, header, args):
    return _attr_chart(rows, header, args, 'np')


def chart_cchart(rows, header, args):
    return _attr_chart(rows, header, args, 'c')


def chart_uchart(rows, header, args):
    return _attr_chart(rows, header, args, 'u')


def chart_zchart(rows, header, args):
    return _attr_chart(rows, header, args, 'z')


# ---------------------------------------------------------------- 过程能力分析

# d2 系数（子组内极差法估计 σ-within），n=2..10
_D2 = {2: 1.128, 3: 1.693, 4: 2.059, 5: 2.326, 6: 2.534, 7: 2.704, 8: 2.847,
       9: 2.970, 10: 3.078}


def _cap_groups(rows, header, args):
    """返回 (子组列表, 全部观测值)。子组可能为空列表（单列/单值数据 → 用移动极差估 σ）"""
    vi = col_index(header, args.value, None)
    gi = col_index(header, args.group, None)
    ncol = max((len(r) for r in rows), default=0)
    if vi is None:
        vi = 0 if ncol <= 1 else ncol - 1
    if gi is None and ncol >= 2 and vi != 0 and to_float(rows[0][0]) is None:
        gi = 0                       # 第 1 列是非数值（组号/期次）→ 自然当分组列
    if gi is not None and gi == vi:
        gi = None
    groups, vals = [], []
    if gi is not None and ncol > max(gi, vi):
        bucket, order = {}, []
        for r in rows:
            if len(r) <= max(gi, vi):
                continue
            v = to_float(r[vi])
            if v is None:
                continue
            g = str(r[gi]).strip() or '未分组'
            if g not in bucket:
                bucket[g] = []
                order.append(g)
            bucket[g].append(v)
            vals.append(v)
        groups = [bucket[g] for g in order]
        groups = [g for g in groups if len(g) >= 2]
    else:
        for r in rows:
            if len(r) <= vi:
                continue
            v = to_float(r[vi])
            if v is not None:
                vals.append(v)
    return groups, vals


def _normality(vals, mu, sd):
    """偏度 / 峰度联合检验（D'Agostino 简化版，纯标准库）。

    为什么要做：Cp / Cpk 的前提是「过程受控 + 近似正态」，直接把偏态数据代进
    Cpk 公式，算出的数会系统性偏乐观 —— 这是过程能力分析最常见的隐性错误。
    返回 (g1, g2, z1, z2, ok)；ok=True 表示在 α=0.05 下未显著偏离正态。
    """
    k = len(vals)
    if k < 8 or sd <= 0:
        return 0.0, 0.0, 0.0, 0.0, True
    g1 = sum(((v - mu) / sd) ** 3 for v in vals) / k
    g2 = sum(((v - mu) / sd) ** 4 for v in vals) / k - 3.0
    if k > 3:                     # 偏度的无偏化修正
        g1 = math.sqrt(k * (k - 1.0)) / (k - 2.0) * g1
    if k > 4:                     # 峰度的无偏化修正（Fisher 定义）
        g2 = ((k - 1.0) / ((k - 2.0) * (k - 3.0))) * \
             ((k + 1.0) * (g2 + 3.0) - 3.0 * (k - 1.0)) - 3.0
    se1 = (math.sqrt(6.0 * k * (k - 1.0) / ((k - 2.0) * (k + 1.0) * (k + 3.0)))
           if k > 3 else 0.0)
    se2 = (math.sqrt(24.0 * k * (k - 1.0) ** 2 /
                     ((k - 3.0) * (k - 2.0) * (k + 3.0) * (k + 5.0)))
           if k > 5 else 0.0)
    z1 = g1 / se1 if se1 > 0 else 0.0
    z2 = g2 / se2 if se2 > 0 else 0.0
    return g1, g2, z1, z2, (abs(z1) <= 1.96 and abs(z2) <= 1.96)


def _boxcox(vals, fixed=None, extra=()):
    """Box-Cox 变换：极大似然法选 λ（网格搜索 −2~2，步长 0.05）。

    Box-Cox 要求变量全为正 → 出现 ≤0 时先整体平移（shift 会一并返回，
    写论文时要说明平移量，否则读者无法复现）。

    extra：除数据之外、稍后还要用同一 shift 变换的值（典型是规格限）。
    **必须一起参与决定平移量**——否则会出现「数据全为正、但因下规格限恰为 0，
    变换规格限时 0**λ（λ<0）直接算爆」的情况（已实测踩到）。

    返回 (lam, shift, ys)。ys 为变换后的数据；fixed 给了就直接用该 λ。
    """
    lo = min(list(vals) + list(extra))
    shift = (1.0 - lo) if lo <= 0 else 0.0
    xs = [v + shift for v in vals]
    k = len(xs)
    lnx = [math.log(x) for x in xs]
    if fixed is not None:
        lam = float(fixed)
        ys = (lnx[:] if abs(lam) < 1e-9
              else [(x ** lam - 1.0) / lam for x in xs])
        return round(lam, 2), shift, ys
    best_ll, best_lam = None, 1.0
    lam = -2.0
    while lam <= 2.0001:
        ys = (lnx[:] if abs(lam) < 1e-9
              else [(x ** lam - 1.0) / lam for x in xs])
        m = sum(ys) / k
        ss = sum((y - m) ** 2 for y in ys)
        if ss > 0:
            # Box-Cox 对数似然（省去与 λ 无关的常数项）
            ll = -0.5 * k * math.log(ss / k) + (lam - 1.0) * sum(lnx)
            if best_ll is None or ll > best_ll:
                best_ll, best_lam = ll, lam
        lam += 0.05
    lam = round(best_lam, 2)
    ys = (lnx[:] if abs(lam) < 1e-9
          else [(x ** lam - 1.0) / lam for x in xs])
    return lam, shift, ys


def _bc_apply(v, lam, shift):
    """按已定 λ 变换单个值（规格限要同步变换才能和变换后的 σ 比较）。

    返回 None 表示该值无法变换（v + shift ≤ 0），调用方跳过即可、不要崩栈。
    """
    v = v + shift
    if v <= 0:
        return None
    return math.log(v) if abs(lam) < 1e-9 else (v ** lam - 1.0) / lam


def _quantile(sorted_vals, q):
    """线性插值分位数（输入必须已升序排序）"""
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    i = int(math.floor(pos))
    j = min(n - 1, i + 1)
    return sorted_vals[i] + (sorted_vals[j] - sorted_vals[i]) * (pos - i)


def chart_capability(rows, header, args):
    """过程能力分析：直方图 + 正态曲线 + 规格限 + Cp / Cpk / Pp / Ppk"""
    usl, lsl = args.usl, args.lsl
    if usl is None and lsl is None:
        raise ValueError('过程能力分析必须给规格限：--usl 和/或 --lsl，'
                         '否则 Cp / Cpk 无从计算（这是最常见的一个误解）')
    if usl is not None and lsl is not None and usl <= lsl:
        raise ValueError('规格上限 --usl 必须大于规格下限 --lsl')
    groups, vals = _cap_groups(rows, header, args)
    k = len(vals)
    if k < 20:
        raise ValueError('有效数据点仅 %d 个，不足以做过程能力分析（建议 ≥ 100）' % k)
    mu = sum(vals) / k
    var_o = sum((v - mu) ** 2 for v in vals) / (k - 1) if k > 1 else 0.0
    sd_o = math.sqrt(var_o)
    if sd_o <= 0:
        raise ValueError('全部数据相同，无法计算过程能力')

    warns = []
    # σ-within：有子组用 R̄/d2；无子组用移动极差 MR̄/1.128
    if groups:
        rbar = sum(max(g) - min(g) for g in groups) / len(groups)
        ns = sorted(len(g) for g in groups)
        n_rep = ns[len(ns) // 2]
        n_use = min(10, max(2, n_rep))
        if len(set(ns)) > 1:
            warns.append('子组样本量不一致（%s），σ-within 按中位数 n=%d 的 d2 计算'
                         % ('/'.join(str(x) for x in sorted(set(ns))), n_rep))
        sd_w = rbar / _D2[n_use] if rbar > 0 else sd_o
        src = '组内极差法 R̄/d2（n=%d，%d 组）' % (n_rep, len(groups))
        if rbar <= 0:
            warns.append('各组极差均为 0，σ-within 退回用总体标准差代替')
    else:
        mrs = [abs(vals[i] - vals[i - 1]) for i in range(1, k)]
        mrbar = sum(mrs) / len(mrs)
        sd_w = mrbar / 1.128 if mrbar > 0 else sd_o
        src = '移动极差法 MR̄/1.128'
        if mrbar <= 0:
            warns.append('移动极差均为 0，σ-within 退回用总体标准差代替')

    def idx(sd, both=True):
        cp = ((usl - lsl) / (6 * sd)) if (both and usl is not None and lsl is not None) else None
        cpu = (usl - mu) / (3 * sd) if usl is not None else None
        cpl = (mu - lsl) / (3 * sd) if lsl is not None else None
        pair = [v for v in (cpu, cpl) if v is not None]
        return cp, (min(pair) if pair else None), cpu, cpl

    cp, cpk, cpu, cpl = idx(sd_w)
    pp, ppk, ppu, ppl = idx(sd_o)

    # ---- ★ 正态性检验 → 非参数指数（ISO 22514-2 口径）/ Box-Cox 变换
    g1, g2, z1, z2, normal_ok = _normality(vals, mu, sd_o)
    sv = sorted(vals)
    mdn = _quantile(sv, 0.5)
    sd_up = (_quantile(sv, 0.99865) - mdn) / 3.0      # 用 0.135% / 99.865%
    sd_dn = (mdn - _quantile(sv, 0.00135)) / 3.0      # 分位数代替 ±3σ
    cnpu = (usl - mdn) / (3 * sd_up) if (usl is not None and sd_up > 0) else None
    cnpl = (mdn - lsl) / (3 * sd_dn) if (lsl is not None and sd_dn > 0) else None
    _pp = [v for v in (cnpu, cnpl) if v is not None]
    cnpk = min(_pp) if _pp else None
    cnp = ((usl - lsl) / (3 * (sd_up + sd_dn))
           if (usl is not None and lsl is not None and sd_up > 0 and sd_dn > 0)
           else None)

    lam = None
    cp_bc = cpk_bc = None
    if (not normal_ok) or getattr(args, 'lambda_bc', None) is not None:
        lam, shift_bc, ys = _boxcox(
            vals, getattr(args, 'lambda_bc', None),
            extra=[v for v in (lsl, usl) if v is not None])
        my = sum(ys) / len(ys)
        sdy = math.sqrt(sum((y - my) ** 2 for y in ys) / (len(ys) - 1))
        if sdy > 0:
            usl_t = _bc_apply(usl, lam, shift_bc) if usl is not None else None
            lsl_t = _bc_apply(lsl, lam, shift_bc) if lsl is not None else None
            if usl_t is not None and lsl_t is not None and usl_t > lsl_t:
                cp_bc = (usl_t - lsl_t) / (6 * sdy)
            _pu = (usl_t - my) / (3 * sdy) if usl_t is not None else None
            _pl = (my - lsl_t) / (3 * sdy) if lsl_t is not None else None
            _q = [v for v in (_pu, _pl) if v is not None]
            cpk_bc = min(_q) if _q else None
        if shift_bc:
            _why = ('数据最小值' if min(vals) <= 0 else '规格限')
            warns.append('Box-Cox 前存在非正值（%s ≤ 0），已整体平移 %.4g 后变换 —— '
                         '论文里要写明平移量，否则读者无法复现' % (_why, shift_bc))
        if normal_ok:
            warns.append('数据未显著偏离正态，但你手动指定了 λ=%.2f —— '
                         '这种情况通常不必做 Box-Cox，直接报告 Cp/Cpk 更好解释' % lam)

    if not normal_ok:
        diff_txt = ''
        if lam is not None and cpk_bc is not None and cpk is not None and cpk != 0:
            diff_txt = ('；本例实测差异：原 Cpk=%.3f → 变换后 %.3f'
                        % (cpk, cpk_bc))
        warns.append('★ 分布显著偏离正态（偏度 g1=%.3f / z=%.2f，峰度 g2=%.3f / z=%.2f）：'
                     'Cp/Cpk 的「近似正态」前提不成立，直接报告会失真 —— '
                     '偏乐观还是偏悲观取决于规格限的位置，不要猜%s。'
                     '建议改报非参数指数 Cnp/Cnpk（已算在图上），'
                     '或报告 Box-Cox 变换后的能力指数（最优 λ=%.2f，变换后 Cpk=%s）'
                     % (g1, z1, g2, z2, diff_txt, lam,
                        '—' if cpk_bc is None else '%.3f' % cpk_bc))

    if lsl is None:
        warns.append('未给规格下限 --lsl，Cp / Pp 无法计算，只报告单侧指数（Cpu / Cpl）')
    if k < 100:
        warns.append('数据点 %d < 100，过程能力指数不稳定（建议 ≥ 100，最好 ≥ 125）' % k)
    if cpk is not None:
        if cpk < 1.0:
            warns.append('Cpk=%.3f < 1.0，过程能力不足，改进措施必须落到降低波动上' % cpk)
        elif cpk < 1.33:
            warns.append('Cpk=%.3f < 1.33，未达常见的过程能力下限要求（1.33）'
                         '—— 汽车/电子行业常要求 ≥ 1.67' % cpk)
    over = [v for v in vals if (usl is not None and v > usl) or (lsl is not None and v < lsl)]
    if over:
        warns.append('有 %d 个观测值超出规格限，论文里要如实报告而不是剔除' % len(over))
    warns.append('Cp/Cpk 的前提是「过程受控 + 近似正态」—— 出图前先跑 '
                 'scripts/fallback/assumption_checks.py 做正态性与异常值检查')

    # ---- 绘图：直方图 + 正态曲线 + 规格限
    lo = min(min(vals), lsl if lsl is not None else min(vals))
    hi = max(max(vals), usl if usl is not None else max(vals))
    pad = (hi - lo) * 0.08 or 1.0
    xa, xb = lo - pad, hi + pad
    bins = max(6, min(20, int(round(math.sqrt(k)))))
    width = (xb - xa) / bins
    counts = [0] * bins
    for v in vals:
        b = int((v - xa) / width)
        b = min(bins - 1, max(0, b))
        counts[b] += 1
    ymax = max(counts) * 1.28

    cv = Canvas(args.width, args.height, args.title)
    p = Panel(cv, PAD_L, PAD_T, args.width - PAD_L - PAD_R,
              args.height - PAD_T - PAD_B, (xa, xb), (0, ymax))
    p.frame(args.xlab or '测量值', args.ylab or '频数', None,
            nice_ticks(0, ymax, 5))
    for i, c in enumerate(counts):
        if c <= 0:
            continue
        x0 = p.sx(xa + i * width)
        cv.rect(x0, p.sy(c), p.sx(xa + (i + 1) * width) - x0, p.sy(0) - p.sy(c),
                fill=C_MAIN, stroke=C_MAIN, width=0.6, op=0.82)
    # 正态曲线（用总体 σ，与直方图同一尺度）
    if sd_o > 0:
        pts = []
        steps = 120
        for i in range(steps + 1):
            x = xa + (xb - xa) * i / steps
            z = (x - mu) / sd_o
            dens = math.exp(-0.5 * z * z) / (sd_o * math.sqrt(2 * math.pi))
            pts.append((p.sx(x), p.sy(dens * k * width)))
        cv.polyline(pts, stroke=C_LIMIT, width=1.8)
    for val, nm in ((lsl, 'LSL'), (usl, 'USL')):
        if val is None:
            continue
        x = p.sx(val)
        cv.line(x, p.y0, x, p.y0 + p.h, stroke=C_LIMIT, width=1.6, dash='6,4')
        cv.text(x + 4, p.y0 + 14, '%s %g' % (nm, val), size=11, anchor='start',
                fill=C_LIMIT)

    # ---- 指标框
    box = [('n', str(k)),
           ('均值 x̄', '%.4g' % mu),
           ('σ-within', '%.4g' % sd_w),
           ('σ-overall', '%.4g' % sd_o),
           ('Cp', '—' if cp is None else '%.3f' % cp),
           ('Cpk', '—' if cpk is None else '%.3f' % cpk),
           ('Pp', '—' if pp is None else '%.3f' % pp),
           ('Ppk', '—' if ppk is None else '%.3f' % ppk),
           ('Cnp', '—' if cnp is None else '%.3f' % cnp),
           ('Cnpk', '—' if cnpk is None else '%.3f' % cnpk)]
    if lam is not None:
        box.append(('Box-Cox λ', '%.2f' % lam))
        box.append(('Cp(变换)', '—' if cp_bc is None else '%.3f' % cp_bc))
        box.append(('Cpk(变换)', '—' if cpk_bc is None else '%.3f' % cpk_bc))
    bx = p.x0 + p.w - 150
    by = p.y0 + 10
    cv.rect(bx, by, 140, 14 + 14 * len(box), fill='#ffffff', stroke=C_FRAME, width=1.0)
    for i, (nm, val) in enumerate(box):
        yy = by + 16 + 14 * i
        cv.text(bx + 7, yy, nm, size=10, anchor='start', fill=C_MUTED)
        cv.text(bx + 133, yy, val, size=10, anchor='end', weight='bold')
    cv.text(p.x0 + 4, p.y0 - 8,
            'σ-within 来源：%s　|　偏度 g1=%.3f，峰度 g2=%.3f%s'
            % (src, g1, g2, '（显著偏离正态）' if not normal_ok else '（未见显著偏离）'),
            size=10, anchor='start', fill=C_MUTED)
    if not normal_ok:
        cv.text(p.x0 + 4, p.y0 + p.h + 14,
                '注：曲线为正态假设下的拟合，实际分布已显著偏离 —— '
                '论文中请同时报告 Cnp/Cnpk（不依赖正态假设）', size=10,
                anchor='start', fill=C_LIMIT)
    _footer(cv, args, '过程能力分析（直方图 + 正态曲线 + 规格限 + 非参数指数）')
    return cv, warns


# ---------------------------------------------------------------- MSA / GR&R
#
# 为什么论文里常缺这张图
# ----------------------
# 任何「先测量、再分析」的研究（外径、工时、评分、满意度打分）都隐含一个前提：
# 测量系统本身的波动可以忽略。答辩评委（尤其制造/质量方向）很爱追这一句：
# 「你的量具可靠吗？换个人测结果一样吗？」
# GR&R = 重复性（同一人、同一件、多次测量的波动）
#      + 再现性（不同评价人之间的波动）
# 判定（AIAG MSA 手册）：%GRR < 10% 可接受；10~30% 视情况；> 30% 不可接受；
#                        ndc（可区分类别数）≥ 5 才够分辨零件间的真实差异。
# 本实现用 ANOVA 法（AIAG MSA 第 4 版），纯公式，不需要查 d2* 系数表。

def _grr_calc(rows, header, args):
    """ANOVA 法 GR&R。返回各变差分量与判定结果。"""
    pi = col_index(header, args.part, 0)
    oi = col_index(header, args.operator, 1)
    vi = col_index(header, args.value, 2)
    ncol = max((len(r) for r in rows), default=0)
    if ncol < 3:
        raise ValueError('GR&R 需要三列：零件、评价人、测量值'
                         '（列名可用 --part / --operator / --value 指定）')
    cell, parts, ops = {}, [], []
    for r in rows:
        if len(r) <= max(pi, oi, vi):
            continue
        v = to_float(r[vi])
        if v is None:
            continue
        p = str(r[pi]).strip() or 'P'
        o = str(r[oi]).strip() or 'A'
        if p not in parts:
            parts.append(p)
        if o not in ops:
            ops.append(o)
        cell.setdefault((p, o), []).append(v)
    n, a = len(parts), len(ops)
    if n < 2 or a < 2:
        raise ValueError('零件数=%d、评价人数=%d —— GR&R 至少要 2 个零件 × 2 个评价人'
                         '（AIAG 建议 10 零件 × 2~3 评价人 × 2~3 次）' % (n, a))
    rs = sorted(set(len(v) for v in cell.values()))
    r = rs[0] if rs else 0
    if r < 2:
        raise ValueError('每个「零件 × 评价人」单元至少重复测量 2 次'
                         '（只有 1 次就无法区分重复性）')
    warns = []
    if len(rs) > 1:
        warns.append('各单元重复次数不一致（%s），按最小次数 r=%d 截断'
                     % ('/'.join(str(x) for x in rs), r))
    if n < 10 or r < 2:
        warns.append('样本结构 %d 零件 × %d 评价人 × %d 次，未达 AIAG 建议的 '
                     '10×2~3×2~3，结果仅供参考' % (n, a, r))
    full = [k for k in cell if len(cell[k]) < r]
    if full:
        warns.append('有 %d 个「零件×评价人」单元数据缺失，已排除' % len(full))
    cell = {k: v[:r] for k, v in cell.items() if len(v) >= r}

    def mean(xs):
        return sum(xs) / len(xs)

    keys = sorted(cell.keys())
    cm = {k: mean(cell[k]) for k in keys}
    gm = mean(list(cm.values()))
    pmean = {p: mean([cm[(p, o)] for o in ops if (p, o) in cm]) for p in parts}
    omean = {o: mean([cm[(p, o)] for p in parts if (p, o) in cm]) for o in ops}

    ss_p = sum(a * r * (pmean[p] - gm) ** 2 for p in parts)
    ss_o = sum(n * r * (omean[o] - gm) ** 2 for o in ops)
    ss_c = sum(r * (cm[k] - gm) ** 2 for k in keys)
    ss_io = max(0.0, ss_c - ss_p - ss_o)
    ss_e = sum(sum((v - cm[k]) ** 2 for v in cell[k]) for k in keys)
    df_p, df_o = n - 1, a - 1
    df_io, df_e = df_p * df_o, len(keys) * (r - 1)
    ms_p = ss_p / df_p if df_p > 0 else 0.0
    ms_o = ss_o / df_o if df_o > 0 else 0.0
    ms_io = ss_io / df_io if df_io > 0 else 0.0
    ms_e = ss_e / df_e if df_e > 0 else 0.0

    var_e = max(0.0, ms_e)
    var_io = max(0.0, (ms_io - ms_e) / r)
    var_o = max(0.0, (ms_o - ms_io) / (n * r))
    var_p = max(0.0, (ms_p - ms_io) / (a * r))

    ev = math.sqrt(var_e)
    av = math.sqrt(var_o + var_io)
    grr = math.sqrt(var_e + var_o + var_io)
    pv = math.sqrt(var_p)
    tv = math.sqrt(grr ** 2 + pv ** 2)
    if tv <= 0:
        raise ValueError('所有测量值相同，无法做 GR&R 分析')

    pct = lambda x: 100.0 * x / tv
    ndc = (1.41 * pv / grr) if grr > 1e-12 else float('inf')
    pg = pct(grr)
    if pg > 30:
        warns.append('★ %%GRR=%.1f%% > 30%%，测量系统不可接受 —— '
                     '论文结论里的差异可能来自量具/评价人，而不是真实现象' % pg)
    elif pg > 10:
        warns.append('%%GRR=%.1f%% 落在 10%%~30%%，测量系统有条件可接受 —— '
                     '需在局限里说明，并给出改进措施（培训评价人、固化测量方法）' % pg)
    else:
        warns.append('%%GRR=%.1f%% < 10%%，测量系统可接受' % pg)
    if ndc < 5:
        warns.append('ndc=%.1f < 5，测量系统分辨不出零件间的真实差异 —— '
                     '用它做的排序/分组结论不成立' % ndc)
    if var_o <= 0 and var_io <= 0:
        warns.append('评价人之间的波动为 0，无法评估再现性（换人测结果完全一致，'
                     '这在实际中很少见，请确认数据是否按同一人重复填的）')
    warns.append('GR&R 要求「先校准量具、并明确测量方法」—— 论文方法章要交代 '
                 '量具型号、精度、校准状态与测量规程，否则 %GRR 无从解释')

    return {'n': n, 'a': a, 'r': r, 'parts': parts, 'ops': ops, 'cm': cm,
            'pmean': pmean, 'omean': omean, 'ev': ev, 'av': av, 'grr': grr,
            'pv': pv, 'tv': tv, 'pct_ev': pct(ev), 'pct_av': pct(av),
            'pct_grr': pg, 'pct_pv': pct(pv), 'ndc': ndc, 'warns': warns}


def chart_grr(rows, header, args):
    """MSA / GR&R：变差分量分解 + 各评价人 × 零件的均值图"""
    d = _grr_calc(rows, header, args)
    warns = d['warns']
    cv = Canvas(args.width, max(args.height, 620), args.title)
    ph1 = 178.0                                     # 上面板：评价人一致性
    gap = 62.0
    ph2 = cv.h - PAD_T - PAD_B - ph1 - gap

    # ---- 上面板：各评价人对每个零件的均值（看评价人之间是否平行/重合）
    n, a = d['n'], d['a']
    ys = [d['cm'][k] for k in d['cm']]
    lo, hi = min(ys), max(ys)
    m = (hi - lo) * 0.18 or 1.0
    p1 = Panel(cv, PAD_L, PAD_T + 14, cv.w - PAD_L - PAD_R - 156, ph1,
               (-0.5, n - 0.5), (lo - m, hi + m))
    p1.frame('零件（按 %s 分列）' % '评价人', args.ylab or '测量值', None, None)
    styles = ((C_MAIN, ''), (C_ALT, ''), (C_LIMIT, '5,3'), ('#4a6fa5', '5,3'))
    for i, o in enumerate(d['ops']):
        col, dash = styles[i % len(styles)]
        pts = []
        for j, p in enumerate(d['parts']):
            if (p, o) in d['cm']:
                pts.append((p1.sx(j), p1.sy(d['cm'][(p, o)])))
        if len(pts) >= 2:
            cv.polyline(pts, stroke=col, width=1.8, dash=dash or None)
        for x, y in pts:
            cv.circle(x, y, 2.6, fill=col)
        cv.text(p1.x0 + 6, p1.y0 + 14 + 15 * i, '● %s' % o, size=10.5,
                anchor='start', fill=col)
    cv.text(PAD_L + 4, PAD_T + 4, '① 各评价人 × 零件的测量均值', size=12,
            anchor='start', weight='bold')
    cv.text(p1.x0 + 4, p1.y0 - 8,
            '线条互相平行 → 评价人一致性好；某条明显偏高/偏低的 → 该评价人有系统偏差',
            size=10, anchor='start', fill=C_MUTED)

    # ---- 下面板：变差分量柱状图
    comps = [('重复性\nEV', d['ev'], d['pct_ev']),
             ('再现性\nAV', d['av'], d['pct_av']),
             ('GRR', d['grr'], d['pct_grr']),
             ('零件变差\nPV', d['pv'], d['pct_pv']),
             ('总变差\nTV', d['tv'], 100.0)]
    top = max(c[1] for c in comps) * 1.22 or 1.0
    p2 = Panel(cv, PAD_L, PAD_T + 14 + ph1 + gap, cv.w - PAD_L - PAD_R - 156, ph2,
               (-0.5, len(comps) - 0.5), (0, top))
    p2.frame(None, args.ylab or '标准差分量', None, nice_ticks(0, top, 5))
    bw = p2.w / (len(comps) + 1)
    for i, (nm, val, pc) in enumerate(comps):
        x0 = p2.sx(i) - bw / 2
        cv.rect(x0, p2.sy(val), bw, p2.sy(0) - p2.sy(val),
                fill=C_MAIN if nm.startswith(('重复性', '再现性')) else C_ALT,
                stroke=C_FRAME, width=0.8, op=0.85)
        cv.text(p2.sx(i), p2.sy(val) - 8, '%.4g' % val, size=10.5,
                anchor='middle', weight='bold')
        cv.text(p2.sx(i), p2.sy(0) + 15, '%.1f%%' % pc, size=10, anchor='middle',
                fill=C_MUTED)
    for i, (nm, _v, _p) in enumerate(comps):
        for j, ln in enumerate(nm.split('\n')):
            cv.text(p2.sx(i), p2.sy(0) + 30 + 13 * j, ln, size=10.5,
                    anchor='middle', fill=C_TEXT)
    cv.text(PAD_L + 4, PAD_T + 14 + ph1 + gap - 10, '② 变差分量分解（标准差）',
            size=12, anchor='start', weight='bold')

    # ---- 指标框
    box = [('零件数 n', str(n)),
           ('评价人数 a', str(a)),
           ('重复次数 r', str(d['r'])),
           ('EV 重复性', '%.4g' % d['ev']),
           ('AV 再现性', '%.4g' % d['av']),
           ('GRR', '%.4g' % d['grr']),
           ('PV 零件变差', '%.4g' % d['pv']),
           ('TV 总变差', '%.4g' % d['tv']),
           ('%EV', '%.1f%%' % d['pct_ev']),
           ('%AV', '%.1f%%' % d['pct_av']),
           ('%GRR', '%.1f%%' % d['pct_grr']),
           ('%PV', '%.1f%%' % d['pct_pv']),
           ('ndc', '∞' if d['ndc'] == float('inf') else '%.1f' % d['ndc']),
           ('判定', '不可接受' if d['pct_grr'] > 30 else
            ('有条件接受' if d['pct_grr'] > 10 else '可接受'))]
    bx = cv.w - PAD_R - 148
    by = PAD_T + 14
    cv.rect(bx, by, 148, 14 + 15 * len(box), fill='#ffffff', stroke=C_FRAME, width=1.0)
    for i, (nm, val) in enumerate(box):
        yy = by + 16 + 15 * i
        cv.text(bx + 7, yy, nm, size=10, anchor='start', fill=C_MUTED)
        cv.text(bx + 141, yy, val, size=10, anchor='end', weight='bold')
    _footer(cv, args, 'MSA / GR&R（ANOVA 法，n=%d × a=%d × r=%d）' % (n, a, d['r']))
    return cv, warns


def _footer(cv, args, note):
    cv.text(cv.w - 6, cv.h - 8, 'industry_charts.py · %s' % note, size=10,
            anchor='end', fill='#a0a0a0')


CHARTS = {
    'control': chart_control,
    'capability': chart_capability,
    'pchart': chart_pchart,
    'npchart': chart_npchart,
    'cchart': chart_cchart,
    'uchart': chart_uchart,
    'zchart': chart_zchart,
    'grr': chart_grr,
    'pareto': chart_pareto,
    'scurve': chart_scurve,
    'gantt': chart_gantt,
    'ipa': chart_ipa,
    'radar': chart_radar,
    'burndown': chart_burndown,
    'runchart': chart_runchart,
    'trend': chart_trend,
}


def main(argv=None):
    ap = argparse.ArgumentParser(
        description='MEM 论文行业专属图表生成（纯标准库 → SVG）',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('data', help='输入 CSV 路径', nargs='?')
    ap.add_argument('-d', '--data', dest='data_opt', default=None,
                    help='输入 CSV 路径（与位置参数等价，二选一）')
    ap.add_argument('--type', required=False, choices=sorted(CHARTS),
                    help='图表类型（%s）' % ' / '.join(sorted(CHARTS)))
    ap.add_argument('--list', action='store_true', help='列出支持的图表类型')
    ap.add_argument('-o', '--output', default=None, help='输出 SVG 路径（默认与 CSV 同目录同名）')
    ap.add_argument('--title', default='', help='图题')
    ap.add_argument('--xlab', default='', help='X 轴标题')
    ap.add_argument('--ylab', default='', help='Y 轴标题')
    ap.add_argument('--x', default=None, help='X 列列名（默认第 1 列）')
    ap.add_argument('--y', default=None, help='Y 列列名（多列用逗号分隔）')
    ap.add_argument('--label', default=None, help='类别/名称列列名')
    ap.add_argument('--group', default=None, help='组列（control）或重要性列（ipa）')
    ap.add_argument('--value', default=None, help='值列（control 的值 / ipa 的满意度 / grr 的测量值）')
    ap.add_argument('--start', default=None, help='开始列（gantt）')
    ap.add_argument('--end', default=None, help='结束列（gantt）')
    ap.add_argument('--part', default=None, help='零件列列名（grr，默认第 1 列）')
    ap.add_argument('--operator', default=None, help='评价人列列名（grr，默认第 2 列）')
    ap.add_argument('--ncol', default=None,
                    help='样本量列列名（pchart / npchart / cchart / uchart / zchart，默认第 3 列）')
    ap.add_argument('--usl', type=float, default=None, help='规格上限 USL（capability / control / runchart）')
    ap.add_argument('--lsl', type=float, default=None, help='规格下限 LSL（capability / control / runchart）')
    ap.add_argument('--lambda', dest='lambda_bc', type=float, default=None,
                    help='Box-Cox 变换的 λ（capability）；不给则按极大似然自动选最优 λ')
    ap.add_argument('--period', default=None,
                    help='期次列列名（pareto 多期对比；给了就出分组柱）')
    ap.add_argument('--n', type=int, default=5, help='控制图子组大小（默认 5）')
    ap.add_argument('--warn-as-error', action='store_true', dest='warn_as_error',
                    help='图生成但有警告时以退出码 1 结束（默认警告只打印、退出码 0）')
    ap.add_argument('--width', type=int, default=W_DEFAULT, help='画布宽（默认 820）')
    ap.add_argument('--height', type=int, default=H_DEFAULT, help='画布高（默认 480）')
    args = ap.parse_args(argv)
    if args.data_opt:
        args.data = args.data_opt

    if args.list:
        print('支持的图表类型：')
        tips = {
            'control': 'X̄-R 控制图（计量型：制造/电子/化工/医药/医疗IT/环保/物流）· 含八条判异准则',
            'capability': '过程能力分析 Cp/Cpk/Pp/Ppk + 非参数 Cnp/Cnpk（需 --usl/--lsl）',
            'pchart': 'p 控制图（不合格品率，样本量可变：政务/支付/物流/软件）',
            'npchart': 'np 控制图（不合格品数，样本量恒定）',
            'cchart': 'c 控制图（缺陷数，样本单位恒定：设备故障次数/缺陷点）',
            'uchart': 'u 控制图（单位缺陷数，样本量可变：缺陷密度）',
            'zchart': 'z 控制图（标准化不合格品率）—— 各期样本量悬殊时用这张替代 p 图',
            'grr': 'MSA / GR&R 量具重复性与再现性（零件, 评价人, 测量值）',
            'pareto': '帕累托图（全行业：缺陷/异常主次分布；--period 可出多期对比）',
            'scurve': 'S 曲线 / EVM 累计曲线（建筑/轨交/通信/军工）',
            'gantt': '甘特图（工期计划与里程碑）',
            'ipa': 'IPA 象限图（服务/教育/政务/金融/医疗）',
            'radar': '雷达图（多维评价结果）',
            'burndown': '燃尽图（软件迭代）',
            'runchart': '运行图（趋势 + ±2σ/±3σ 控制限）',
            'trend': '折线 + 趋势线',
        }
        for k in sorted(tips):
            print('  %-9s %s' % (k, tips[k]))
        return 0

    if not args.type or not args.data:
        ap.print_help()
        print('\n错误：--type 与 data(CSV 路径) 均为必需', file=sys.stderr)
        return 2

    try:
        header, rows = read_table(args.data)
    except Exception as e:
        print('读取失败：%s' % e, file=sys.stderr)
        return 2
    if len(rows) < 2:
        print('数据行不足 2 行，无法绘图', file=sys.stderr)
        return 2

    # ★ 列名显式校验：用户给了列名但表头里找不到 → 报错退出，绝不静默回退画错图。
    # （此前行为：col_index 找不到就退回默认列，control 图会拿样本编号当测量值，
    #   产出一张"看似正常"的错图 —— 比报错危险得多。）
    if header:
        _col_args = [('x', args.x), ('y', args.y), ('label', args.label),
                     ('group', args.group), ('value', args.value),
                     ('start', args.start), ('end', args.end),
                     ('part', args.part), ('operator', args.operator),
                     ('ncol', args.ncol), ('period', args.period)]
        _missing = []
        _multi = []
        for _nm, _v in _col_args:
            if not _v:
                continue
            _parts = [_c.strip() for _c in str(_v).split(',')]
            if _nm != 'y' and len(_parts) > 1:
                _multi.append('--%s「%s」' % (_nm, _v))
            for _c in _parts:
                if _c and _c not in header:
                    _missing.append('--%s「%s」' % (_nm, _c))
        if _multi:
            print('错误：以下参数只支持单个列名，却传了多个：%s' % '；'.join(_multi),
                  file=sys.stderr)
            print('     以 control 控制图为例：要的是长表 —— 两列「组号, 检验值」，每行一个测量值'
                  '（如 25 组 × 每组 5 件 = 125 行）；', file=sys.stderr)
            print('     或只给一列检验值再配 --n 5。多列宽表请先在 Excel 里转成长表再传入。',
                  file=sys.stderr)
            return 2
        if _missing:
            print('错误：以下指定的列名在 CSV 表头里找不到：%s' % '；'.join(_missing),
                  file=sys.stderr)
            print('     现有表头列：%s' % '、'.join(str(h) for h in header), file=sys.stderr)
            print('     列名须与表头完全一致；若只想按位置取列，去掉对应 --列名 参数即可（脚本会用默认列）。',
                  file=sys.stderr)
            return 2

    fn = CHARTS[args.type]
    try:
        cv, warns = fn(rows, header, args)
    except Exception as e:
        print('绘图失败（%s）：%s' % (args.type, e), file=sys.stderr)
        return 2

    out = args.output
    if not out:
        base = os.path.splitext(args.data)[0]
        out = base + '_' + args.type + '.svg'
    try:
        with io.open(out, 'w', encoding='utf-8') as f:
            f.write(cv.render())
    except Exception as e:
        print('写出失败：%s' % e, file=sys.stderr)
        return 2

    print('✅ 已生成：%s' % out)
    print('   类型：%s ｜ 数据：%s（表头%s）｜ 行数：%d'
          % (args.type, os.path.basename(args.data),
             '有' if header else '无', len(rows)))
    if warns:
        print('   ⚠️ 需注意 %d 项：' % len(warns))
        for w in warns:
            print('      · %s' % w)
        print('   → 这些提示建议写进论文的「局限」或图下注释，不要忽略。')
        if args.warn_as_error:
            print('   （--warn-as-error 已开启：有警告按失败处理，退出码 1）')
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
