#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 05（数据计算）配套脚本：分析前的假设检查（Assumption Checks）。
纯 Python 标准库，零依赖（不需要 pandas / numpy / scipy）。

用途：参数检验（t / ANOVA / 回归）都有前提——正态性、方差齐性、独立性、无极端异常值。
      前提不满足还用参数检验，结论就不可靠。本脚本把「判断前提所需的数字」全部算出来，
      **但不给 p 值、不下「是否正态」的结论** —— 严格检验需要 scipy，
      这里只把事实摆在桌面上，由你（或装了 scipy 的环境）来判定。

用法：
    python assumption_checks.py 数据.csv
    python assumption_checks.py 数据.csv -o 假设检查报告.md
    python assumption_checks.py 数据.csv --group 岗位 --max-outliers 8

也可作为模块 import 复用（顶层保留了全部统计函数，import 无副作用）：
    from assumption_checks import skew_kurt, outliers_iqr, outliers_madz, mean, stdev
    g1, g2 = skew_kurt([1, 2, 3, 4, 5])
    out, lo, hi = outliers_iqr(values)

依赖：仅 Python 3 标准库
输出：Markdown 报告。退出码 0 = 无「需注意」项，1 = 有需注意项，2 = 运行错误

覆盖的检查：
    ① 数据质量 —— 缺失率、有效样本数
    ② 分布形态 —— 偏度 g1、超额峰度 g2（附经验判据，不下结论）
    ③ 异常值   —— IQR 法（1.5 倍）与修正 Z 分数（MAD，阈值 3.5）双标
    ④ 方差齐性 —— 分组方差比（最大/最小），比值 > 3 提示方差不齐
    ⑤ 共线性   —— 相关矩阵求逆得 VIF（>10 严重，>5 留意）
    ⑥ 样本量   —— 按方法给出经验门槛提示（回归 / SEM / t 检验）

为什么这么写（勿改成「自动判正态」）：
    1. 判定正态性应当用 Shapiro-Wilk 等正式检验；用偏度峰度直接下结论会误导。
       本脚本只给偏度峰度数值与公开的经验判据，把判断权交回给人。
    2. 方差比是「方差齐性」的粗筛，不能替代 Levene 检验，但足以提示要不要换 Welch。
    3. 异常值两个方法并列输出：IQR 对偏态分布更稳，MAD 修正 Z 对极端值更敏感，
       两者不一致时正是需要你人工看一眼的地方。
"""
import sys
import os
import io
import re
import csv
import math
import collections


# ================================================================ 读取


def read_table(path):
    """读 CSV/TSV，自动嗅探分隔符与编码（utf-8-sig / gbk 兜底）。"""
    text = None
    for enc in ('utf-8-sig', 'utf-8', 'gbk', 'gb18030'):
        try:
            text = io.open(path, encoding=enc).read()
            break
        except (UnicodeDecodeError, LookupError):
            continue
    if text is None:
        sys.stderr.write('无法识别文件编码，请另存为 UTF-8 或 GBK 编码的 CSV。\n')
        sys.exit(2)

    sample = text[:4096]
    delim = ','
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=',\t;|').delimiter
    except Exception:
        for d in ('\t', ';', ','):
            if sample.count(d) > sample.count(delim):
                delim = d

    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    if len(rows) < 3:
        sys.stderr.write('数据行太少（<3 行），无法做假设检查。\n')
        sys.exit(2)
    header = [c.strip() for c in rows[0]]
    body = [r for r in rows[1:]]
    return header, body


def to_float(s):
    if s is None:
        return None
    t = str(s).strip().replace(',', '').replace('%', '').replace('\u3000', '')
    if not t or t in ('-', '—', 'NA', 'N/A', 'na', 'null', 'NULL', '无', '缺失'):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def mean(xs):
    return sum(xs) / len(xs)


def median(xs):
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def stdev(xs):
    """样本标准差（n-1）。"""
    n = len(xs)
    if n < 2:
        return None
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))


def skew_kurt(xs):
    """样本偏度 g1 与超额峰度 g2（Fisher-Pearson 标准化矩）。"""
    n = len(xs)
    if n < 4:
        return None, None
    m = mean(xs)
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 <= 0:
        return None, None
    m3 = sum((x - m) ** 3 for x in xs) / n
    m4 = sum((x - m) ** 4 for x in xs) / n
    g1 = m3 / (m2 ** 1.5)
    g2 = m4 / (m2 ** 2) - 3.0
    return g1, g2


def outliers_iqr(xs):
    """IQR 法：落在 [Q1-1.5IQR, Q3+1.5IQR] 之外。"""
    s = sorted(xs)
    n = len(s)
    if n < 4:
        return [], None, None
    q1 = s[int(n * 0.25)]
    q3 = s[int(n * 0.75)]
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return [x for x in xs if x < lo or x > hi], lo, hi


def outliers_madz(xs, thr=3.5):
    """修正 Z 分数（MAD 法）：0.6745*(x-median)/MAD，|z| > thr（默认 3.5）。"""
    med = median(xs)
    devs = [abs(x - med) for x in xs]
    mad = median(devs)
    if not mad:
        return [], 0.0
    out = [x for x in xs if abs(0.6745 * (x - med) / mad) > thr]
    return out, mad


def inv_matrix(a):
    """高斯-约当消元求逆；奇异返回 None。"""
    n = len(a)
    m = [list(row) + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(a)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        if abs(m[p][i]) < 1e-12:
            return None
        m[i], m[p] = m[p], m[i]
        pv = m[i][i]
        m[i] = [v / pv for v in m[i]]
        for r in range(n):
            if r != i and abs(m[r][i]) > 1e-15:
                f = m[r][i]
                m[r] = [v - f * w for v, w in zip(m[r], m[i])]
    return [row[n:] for row in m]




def main(argv=None):
    # ================================================================ 参数解析
    if argv is None:
        argv = sys.argv[1:]


    def usage(code=0):
        sys.stderr.write(__doc__)
        sys.exit(code)


    if not argv or argv[0] in ('-h', '--help'):
        usage(0)

    SRC = None
    OUT = None
    GROUP = None
    MAX_OUT = 8
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ('-o', '--output'):
            i += 1
            OUT = argv[i] if i < len(argv) else None
        elif a in ('--group', '-g'):
            i += 1
            GROUP = argv[i] if i < len(argv) else None
        elif a == '--max-outliers':
            i += 1
            try:
                MAX_OUT = int(argv[i])
            except (IndexError, ValueError):
                pass
        elif SRC is None:
            SRC = a
        i += 1

    if not SRC or not os.path.isfile(SRC):
        sys.stderr.write('找不到文件：%s\n' % SRC)
        return 2

    if SRC.lower().endswith(('.xlsx', '.xls')):
        sys.stderr.write('暂不支持 Excel 文件，请先在 Excel 里「另存为 CSV」。\n')
        return 2

    if not OUT:
        base = os.path.splitext(os.path.basename(SRC))[0]
        OUT = os.path.join(os.path.dirname(os.path.abspath(SRC)), base + '_假设检查报告.md')

    # ================================================================ 主流程

    header, body = read_table(SRC)
    n_rows = len(body)

    cols = []
    for ci, name in enumerate(header):
        vals = [to_float(r[ci]) if ci < len(r) else None for r in body]
        ok = [v for v in vals if v is not None]
        cols.append(dict(index=ci, name=name or ('第%d列' % (ci + 1)), vals=vals,
                         ok=ok, is_num=(len(ok) / float(n_rows) >= 0.8 and len(ok) >= 3)))

    num_cols = [c for c in cols if c['is_num']]
    text_cols = [c for c in cols if not c['is_num']]

    # 标识列（项目编号 / 序号 / ID）不是分析变量：留着会把编号混进 VIF 表与方差比表，
    # 也会让「处理时长与编号相关」这类无意义结论冒出来。按列名识别后剔除。
    ID_HINT = re.compile(r'编号|序号|^id$|_id$|^no\.?$|^code$', re.I)
    id_cols = [c for c in num_cols if ID_HINT.search(c['name'])]
    if id_cols:
        num_cols = [c for c in num_cols if c not in id_cols]

    # 分组列：显式指定优先，否则自动找唯一值 2~10 的文本列
    group_col = None
    if GROUP:
        for c in cols:
            if c['name'] == GROUP:
                group_col = c
                break
        if group_col is None:
            sys.stderr.write('指定的分组列「%s」不存在，已改为自动识别。\n' % GROUP)
    if group_col is None:
        for c in text_cols:
            uniq = set(str(r[c['index']]).strip() for r in body if c['index'] < len(r))
            uniq.discard('')
            if 2 <= len(uniq) <= 10:
                group_col = c
                break

    warn = []          # [项目, 说明]
    lines = []


    def w(s=''):
        lines.append(s)


    w('# 分析前假设检查报告')
    w()
    w('- 数据文件：`%s`' % os.path.basename(SRC))
    w('- 样本行数：%d；识别到数值列 %d 个%s'
      % (n_rows, len(num_cols),
         ('；分组列：`%s`' % group_col['name']) if group_col else '；未识别到分组列'))
    if id_cols:
        w('- 已自动排除疑似标识列（不参与分析）：%s'
          % '、'.join('`%s`' % c['name'] for c in id_cols))
    w()
    w('> 本脚本**只报数字与位置，不给 p 值、不下「是否正态/是否齐性」的结论**。')
    w('> 严格检验（Shapiro-Wilk、Levene、Bartlett）需 scipy，请另行执行；')
    w('> 下面的「经验判据」均为公开的粗筛阈值，用于提示该不该换方法，不能当正式检验结果。')
    w()

    # ① 数据质量
    w('## 一、数据质量')
    w()
    w('| 变量 | 有效样本 | 缺失 | 缺失率 | 判定 |')
    w('|:--|--:|--:|--:|:--|')
    for c in num_cols:
        miss = n_rows - len(c['ok'])
        rate = miss / float(n_rows) * 100 if n_rows else 0
        mark = '✅' if rate == 0 else ('⚠️ 需说明' if rate > 5 else '提示')
        w('| %s | %d | %d | %.1f%% | %s |' % (c['name'], len(c['ok']), miss, rate, mark))
        if rate > 5:
            warn.append(['缺失率', '列「%s」缺失率 %.1f%%，处理方法必须在论文里写明（删除/插补/忽略）' % (c['name'], rate)])
    w()
    w('> 缺失率 > 5% 时，论文里必须交代处理方式；> 20% 该变量基本不可用。')
    w()

    # ② 分布形态
    w('## 二、分布形态（偏度 / 峰度）')
    w()
    w('| 变量 | n | 均值 | 中位数 | 标准差 | 偏度 g1 | 峰度 g2 | 形态提示 |')
    w('|:--|--:|--:|--:|--:|--:|--:|:--|')
    shape_rows = []
    for c in num_cols:
        xs = c['ok']
        if len(xs) < 4:
            continue
        g1, g2 = skew_kurt(xs)
        tips = []
        if g1 is None or g2 is None:
            tips.append('样本太少，无法判断')
        else:
            if abs(g1) > 1:
                tips.append('偏斜明显')
            if abs(g2) > 2:
                tips.append('峰态突出')
            if abs(g1) <= 1 and abs(g2) <= 2:
                tips.append('可用参数检验粗筛')
            if len(xs) < 30:
                tips.append('n<30，正态假设要格外谨慎')
        w('| %s | %d | %s | %s | %s | %s | %s | %s |'
          % (c['name'], len(xs),
             '%.4g' % mean(xs), '%.4g' % median(xs) if median(xs) is not None else '—',
             '%.4g' % stdev(xs) if stdev(xs) is not None else '—',
             '%.3f' % g1 if g1 is not None else '—',
             '%.3f' % g2 if g2 is not None else '—',
             '；'.join(tips) or '—'))
        if g1 is not None and abs(g1) > 1:
            warn.append(['分布形态', '列「%s」偏度 g1 = %.2f（|g1| > 1），建议考虑非参数检验或数据变换'
                         % (c['name'], g1)])
        shape_rows.append(c['name'])
    w()
    w('> 经验判据（粗筛用，非正式检验）：|g1| < 1 且 |g2| < 2 时可近似按正态处理；')
    w('> 超出时应考虑 Mann-Whitney / Kruskal-Wallis 等非参数检验，或说明理由后仍用参数检验。')
    w()

    # ③ 异常值
    any_out = False
    w('## 三、异常值（双方法并列）')
    w()
    for c in num_cols:
        xs = c['ok']
        if len(xs) < 4:
            continue
        out_iqr, lo, hi = outliers_iqr(xs)
        out_mad, mad = outliers_madz(xs)
        if not out_iqr and not out_mad:
            continue
        any_out = True
        w('### 变量：%s（n = %d）' % (c['name'], len(xs)))
        w()
        w('- **IQR 法**（1.5 倍）：超出 [%s, %s] 的有 **%d** 个%s'
          % ('%.4g' % lo, '%.4g' % hi, len(out_iqr),
             '：' + '、'.join('%.4g' % v for v in sorted(out_iqr)[:MAX_OUT]) if out_iqr else ''))
        w('- **修正 Z 分数**（MAD 法，阈值 3.5）：有 **%d** 个%s（MAD = %s）'
          % (len(out_mad),
             '：' + '、'.join('%.4g' % v for v in sorted(out_mad)[:MAX_OUT]) if out_mad else '',
             '%.4g' % mad))
        if len(out_iqr) != len(out_mad):
            w('- ⚠️ 两种方法结果不同 —— 偏态或尾部较厚的分布上常见，也可能只是阈值差异；'
              '**需人工看一眼原始记录**（是真异常，还是真实的极端情况）')
        w()
        rate = len(out_iqr) / float(len(xs)) * 100
        if rate > 5:
            warn.append(['异常值', '列「%s」IQR 法标记 %d 个（%.1f%%），需在论文里说明保留或剔除的理由'
                         % (c['name'], len(out_iqr), rate)])
    if not any_out:
        w('> ✅ 两种方法均未标记出异常值。')
        w()
    w('> **不要机械删除异常值**。先判断它是不是录入错误：是错误 → 改正或剔除并说明；')
    w('> 是真实的极端情况（如一个特别差的项目）→ 通常应保留，并在分析中讨论。')
    w()

    # ④ 方差齐性（按分组）
    w('## 四、方差齐性（分组方差比）')
    w()
    if not group_col:
        w('> ⚠️ 未识别到分组列（取值 2–10 个的文本列）。若要检查方差齐性，请用 `--group 列名` 指定。')
        w()
    else:
        gi = group_col['index']
        gmap = collections.OrderedDict()
        for r in body:
            if gi >= len(r):
                continue
            k = str(r[gi]).strip()
            if not k:
                continue
            gmap.setdefault(k, {})
            for c in num_cols:
                v = to_float(r[c['index']]) if c['index'] < len(r) else None
                if v is not None:
                    gmap[k].setdefault(c['name'], []).append(v)

        keys = list(gmap.keys())
        w('分组列：`%s`（%d 组：%s）' % (group_col['name'], len(keys), '、'.join(keys[:10])))
        w()
        w('| 变量 | 各组 n | 各组方差 | 方差比(最大/最小) | 提示 |')
        w('|:--|:--|:--|--:|:--|')
        for c in num_cols:
            ns, vs, detail = [], [], []
            for k in keys:
                xs = gmap[k].get(c['name'], [])
                if len(xs) < 2:
                    continue
                sd = stdev(xs)
                ns.append(len(xs))
                vs.append(sd ** 2 if sd is not None else 0)
                detail.append('%s:%.4g' % (k, sd ** 2 if sd is not None else 0))
            if len(vs) < 2:
                continue
            lo_v = min(v for v in vs if v > 0) if any(v > 0 for v in vs) else 0
            ratio = (max(vs) / lo_v) if lo_v else float('inf')
            tip = '✅' if ratio <= 3 else '⚠️ 方差不齐，考虑 Welch 或非参数'
            w('| %s | %s | %s | %s | %s |'
              % (c['name'], '/'.join(str(x) for x in ns), '；'.join(detail),
                 '%.2f' % ratio if ratio != float('inf') else '∞', tip))
            if ratio > 3:
                warn.append(['方差齐性', '列「%s」组间方差比 %.2f（> 3），参数检验建议改用 Welch t 或非参数检验'
                             % (c['name'], ratio)])
        w()
        w('> 方差比 > 3 是粗筛阈值（不能替代 Levene 检验）：提示两组离散程度差别大，')
        w('> 直接用普通 t 检验会高估显著性，改用 Welch t 检验更稳妥。')
        w()

    # ⑤ 共线性（VIF）
    w('## 五、共线性（VIF，做回归时看）')
    w()
    if len(num_cols) < 3:
        w('> 数值列少于 3 个，不做共线性检查。')
        w()
    else:
        names = [c['name'] for c in num_cols]
        data = []
        for r in body:
            row = []
            ok = True
            for c in num_cols:
                v = to_float(r[c['index']]) if c['index'] < len(r) else None
                if v is None:
                    ok = False
                    break
                row.append(v)
            if ok:
                data.append(row)
        if len(data) < 10:
            w('> 完整数值样本不足 10 行，VIF 结果不可靠，已跳过。')
            w()
        else:
            k = len(names)
            means = [mean([row[j] for row in data]) for j in range(k)]
            sds = [stdev([row[j] for row in data]) for j in range(k)]
            if any((s is None or s == 0) for s in sds):
                w('> 存在取值恒定的列（标准差为 0），无法计算相关矩阵。')
                w()
            else:
                R = []
                for a in range(k):
                    row = []
                    for b in range(k):
                        num = sum((data[i][a] - means[a]) * (data[i][b] - means[b]) for i in range(len(data)))
                        row.append(num / ((len(data) - 1) * sds[a] * sds[b]))
                    R.append(row)
                Rinv = inv_matrix(R)
                w('| 变量 | VIF | 提示 |')
                w('|:--|--:|:--|')
                if Rinv is None:
                    w('> ❌ 相关矩阵奇异（存在完全共线的变量），无法计算 VIF —— '
                      '**这本身就是严重共线性信号**，请检查是否有变量互为线性组合。')
                    w()
                    warn.append(['共线性', '相关矩阵奇异，存在完全共线变量，必须处理后再做回归'])
                else:
                    for j, nm in enumerate(names):
                        v = Rinv[j][j]
                        tip = ('🔴 严重共线' if v > 10 else ('🟠 留意' if v > 5 else '✅'))
                        w('| %s | %.2f | %s |' % (nm, v, tip))
                        if v > 10:
                            warn.append(['共线性', '变量「%s」VIF = %.2f（> 10），回归系数不稳定，'
                                                   '需删除或合并该变量' % (nm, v)])
                    w()
                    w('> 经验判据：VIF > 10 严重共线（必须处理）；> 5 需留意；< 5 一般可接受。')
                    w()

    # ⑥ 样本量提示
    w('## 六、样本量与方法匹配（经验门槛）')
    w()
    w('| 方法 | 经验门槛 | 本数据 | 提示 |')
    w('|:--|:--|--:|:--|')
    nmin = min([len(c['ok']) for c in num_cols]) if num_cols else 0
    w('| 描述统计 / 频次分析 | 无硬门槛 | %d | ✅ |' % n_rows)
    w('| 相关 / 回归 | 每个自变量 ≥ 10–20 例 | %d | %s |'
      % (n_rows, '✅' if n_rows >= 60 else ('⚠️ 自变量数需控制在 %d 个以内' % max(1, n_rows // 20))))
    w('| SEM / 因子分析 | 题项 × 5～10，且 ≥ 200 | %d | %s |'
      % (n_rows, '✅' if n_rows >= 200 else '⚠️ 样本不足，建议降级为相关分析或如实写入局限'))
    w('| 两组 t 检验 | 每组 ≥ 30（中效应量） | %d | %s |'
      % (n_rows, '✅' if n_rows >= 60 else '⚠️ 样本偏小，效应量小可能检验不出（第二类错误风险）'))
    w()
    if n_rows < 60:
        warn.append(['样本量', '总样本 %d，做回归/SEM 前请先确认样本量是否够；不够就降级分析并写入局限' % n_rows])
    w('> 需要精确估算时用 G*Power 或 `statsmodels.stats.power`。MEM 论文不强制，')
    w('> 但写一句「按中等效应量估算需要 N ≥ XX，实际回收 YY」会明显提升方法章节的可信度。')
    w()

    # 汇总
    w('## 七、需注意项汇总')
    w()
    if warn:
        w('| # | 项目 | 说明 |')
        w('|--:|:--|:--|')
        for idx, (item, msg) in enumerate(warn, 1):
            w('| %d | %s | %s |' % (idx, item, msg))
    else:
        w('> ✅ 未发现需要特别处理的项。')
    w()
    w()
    w('---')
    w()
    w('**必须由人判断的项**（脚本判不了）：')
    w()
    w('- [ ] 偏度/峰度提示「可用参数检验」不等于已经验证正态，正式结论请用 Shapiro-Wilk')
    w('- [ ] 方差比是粗筛，不等于 Levene 检验结果')
    w('- [ ] 被标记的异常值：先分清是「录入错误」还是「真实的极端情况」，再决定保留或剔除')
    w('- [ ] 缺失值的处理方法（删除 / 均值插补 / 多重插补）及其对结论的影响')
    w('- [ ] 样本量不足时，是降级分析还是补数据——这属于研究设计决策')
    w()
    w('> 报告由 `assumption_checks.py` 生成（纯标准库），规则对应 `stages/05-数据计算.md`。')

    io.open(OUT, 'w', encoding='utf-8').write('\n'.join(lines))

    print('假设检查报告已生成：%s' % OUT)
    print('数值列 %d 个；需注意项 %d 项' % (len(num_cols), len(warn)))
    for item, msg in warn:
        print('  · [%s] %s' % (item, msg))
    return 1 if warn else 0


if __name__ == '__main__':
    sys.exit(main())
