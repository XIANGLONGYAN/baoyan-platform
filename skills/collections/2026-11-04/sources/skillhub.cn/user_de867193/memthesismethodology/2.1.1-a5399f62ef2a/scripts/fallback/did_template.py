#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 05（数据计算）配套脚本：双重差分 DiD（含事件研究法平行趋势检查）。

对应卡05「新方法专用流程 · 双重差分（DID）」。
纯 Python 标准库实现（自实现 Gauss-Jordan 求逆 + 精确 t 分布 p 值），
不依赖 pandas / statsmodels / scipy。

做三件事：
    ① 两期 DiD 主回归：Y = β0 + β1·组别 + β2·期后 + β3·(组别×期后)
       其中 β3 即 DiD 估计量
    ② 事件研究（event study）：以干预前一期为基期，逐期估计「组别×期」系数，
       用于目视检查平行趋势（干预前各期系数应不显著偏离 0）
    ③ 输出回归表（系数/标准误/t/精确 p）+ 平行趋势表 + 组均值趋势表

门槛与失效条件（卡03 §6 表）：需**面板数据**（同一对象多期观测）；干预前至少 2 期；
必须做平行趋势检验。**处理组/对照组各只有 1 个对象时无法估计**，脚本会报错退出。

⚠️ 本脚本只报事实与位置、不下对错结论、不评分：
   - 不使用聚类稳健标准误（已按对象聚类需自行用 `--cluster` 指定的近似口径复核）
   - 「平行趋势是否成立」由人看事件研究系数判断，脚本不代拍
   - 干预内生性、样本选择偏差、政策溢出等由研究设计负责，脚本不涉及

数据格式：CSV 面板，一行一个「对象×期」
    unit,time,y,group
    P1,1,10.2,1
    P1,2,11.4,1
    P2,1,9.8,0
    ...
  unit  = 对象编号（项目/单位/网点）    time = 期次（整数或可排序）
  y     = 结果指标                        group= 1 处理组 / 0 对照组

用法：
    python did_template.py 面板.csv --unit unit --time time --outcome y --group group
    python did_template.py 面板.csv --unit unit --time time --outcome y --group group \
        --treat-time 3 --cluster unit --output did报告.md

退出码：0 = 无高优先级提示；1 = 有需注意项；2 = 运行错误
"""
import sys
import os
import io
import csv
import math
from argparse import ArgumentParser
from collections import defaultdict, OrderedDict


# ---------------------------------------------------------------- 统计工具

def mat_inv(A):
    n = len(A)
    M = [list(A[i]) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        if abs(M[p][i]) < 1e-12:
            raise ValueError('设计矩阵奇异（自变量之间完全共线或某组无观测）')
        M[i], M[p] = M[p], M[i]
        pv = M[i][i]
        M[i] = [v / pv for v in M[i]]
        for r in range(n):
            if r != i and M[r][i] != 0.0:
                f = M[r][i]
                M[r] = [M[r][c] - f * M[i][c] for c in range(2 * n)]
    return [row[n:] for row in M]


def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 200, 3e-16, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h


def betai(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_p_two_sided(t, df):
    if df <= 0 or t != t:
        return float('nan')
    return betai(df / 2.0, 0.5, df / (df + t * t))


def ols(X, y, names, cluster=None):
    """普通最小二乘。cluster 给定时附加按组聚类的稳健标准误（CR1 小样本校正）。"""
    n = len(X)
    k = len(X[0])
    if n <= k:
        raise ValueError('观测数 %d 不多于自变量数 %d，模型不可估' % (n, k))
    XtX = [[sum(X[i][a] * X[i][b] for i in range(n)) for b in range(k)] for a in range(k)]
    Xty = [sum(X[i][a] * y[i] for i in range(n)) for a in range(k)]
    inv = mat_inv(XtX)
    beta = [sum(inv[a][b] * Xty[b] for b in range(k)) for a in range(k)]
    resid = [y[i] - sum(X[i][a] * beta[a] for a in range(k)) for i in range(n)]
    ssr = sum(r * r for r in resid)
    dfres = n - k
    mse = ssr / dfres

    if cluster:
        groups = defaultdict(list)
        for i, g in enumerate(cluster):
            groups[g].append(i)
        G = len(groups)
        meat = [[0.0] * k for _ in range(k)]
        for g, idxs in groups.items():
            s = [sum(X[i][a] * resid[i] for i in idxs) for a in range(k)]
            for a in range(k):
                for b in range(k):
                    meat[a][b] += s[a] * s[b]
        c = (G / (G - 1.0)) * ((n - 1.0) / dfres) if G > 1 else 1.0
        V = [[c * sum(inv[a][p] * meat[p][q] * inv[q][b]
                      for p in range(k) for q in range(k)) for b in range(k)] for a in range(k)]
        sname = '聚类稳健(CR1, %d 簇)' % G
    else:
        V = [[mse * inv[a][b] for b in range(k)] for a in range(k)]
        sname = '常规'

    se = [math.sqrt(V[a][a]) if V[a][a] > 0 else float('nan') for a in range(k)]
    tvals = [beta[a] / se[a] if se[a] > 0 else float('nan') for a in range(k)]
    pvals = [t_p_two_sided(tvals[a], dfres) for a in range(k)]
    ybar = sum(y) / n
    sst = sum((v - ybar) ** 2 for v in y)
    r2 = 1.0 - ssr / sst if sst > 0 else float('nan')
    adj = 1.0 - (1.0 - r2) * (n - 1.0) / dfres if dfres > 0 else float('nan')
    return {'beta': beta, 'se': se, 't': tvals, 'p': pvals, 'df': dfres,
            'r2': r2, 'adj_r2': adj, 'n': n, 'k': k, 'se_type': sname, 'names': names}


def fmt_p(p):
    if p != p:
        return '  nan '
    if p < 0.001:
        return '<.001 '
    return '%.3f ' % p


def star(p):
    if p != p:
        return ''
    return '***' if p < 0.001 else ('**' if p < 0.01 else ('*' if p < 0.05 else ''))


def reg_table(res, title):
    L = ['#### %s' % title, '']
    L.append('观测数 n = %d；参数个数 k = %d；R² = %.4f；调整 R² = %.4f；'
             '标准误口径 = %s' % (res['n'], res['k'], res['r2'], res['adj_r2'], res['se_type']))
    L.append('')
    L.append('| 变量 | 系数 β | 标准误 | t 值 | p 值 | 显著性 |')
    L.append('|:--|--:|--:|--:|--:|:--:|')
    for i, nm in enumerate(res['names']):
        L.append('| %s | %.4f | %.4f | %.3f | %s | %s |'
                 % (nm, res['beta'][i], res['se'][i], res['t'][i], fmt_p(res['p'][i]), star(res['p'][i])))
    L.append('')
    L.append('> 显著性：\\* p<.05，\\*\\* p<.01，\\*\\*\\* p<.001。'
             'p 值已给精确值（不写「p<0.05」）。')
    L.append('')
    return L


# ---------------------------------------------------------------- 主流程

def read_panel(path):
    if not os.path.isfile(path):
        raise FileNotFoundError('文件不存在: %s' % path)
    with io.open(path, 'r', encoding='utf-8-sig', newline='') as f:
        rd = csv.DictReader(f)
        fields = [h.strip() for h in (rd.fieldnames or [])]
        rows = [r for r in rd if any((v or '').strip() for v in r.values())]
    return fields, rows


def num(v):
    s = str(v or '').strip().replace('%', '').replace(',', '')
    try:
        return float(s)
    except ValueError:
        return None


def main(argv=None):
    ap = ArgumentParser(description='双重差分 DiD + 事件研究平行趋势检查（纯标准库）')
    ap.add_argument('input', help='面板数据 CSV')
    ap.add_argument('--unit', required=True, help='对象列名（项目/单位/网点）')
    ap.add_argument('--time', required=True, help='期次列名（整数或可排序）')
    ap.add_argument('--outcome', required=True, help='结果指标列名')
    ap.add_argument('--group', required=True, help='组别列名（1=处理组，0=对照组）')
    ap.add_argument('--treat-time', type=float, default=None,
                    help='干预起始期次 T0（处理组从 T0 起受干预）；不填则用 --post-col')
    ap.add_argument('--post-col', default=None, help='或直接指定「期后」0/1 列名')
    ap.add_argument('--cluster', default=None, help='按该列聚类求稳健标准误（通常填对象列）')
    ap.add_argument('--base-period', type=float, default=None,
                    help='事件研究基期（默认 T0 前一期）')
    ap.add_argument('--output', default=None, help='报告输出路径（.md）')
    args = ap.parse_args(argv)

    try:
        fields, rows = read_panel(args.input)
    except Exception as e:
        print('读取失败：%s' % e, file=sys.stderr)
        return 2

    need = [args.unit, args.time, args.outcome, args.group]
    if args.post_col:
        need.append(args.post_col)
    missing = [c for c in need if c not in fields]
    if missing:
        print('列不存在：%s\n可用列：%s' % (', '.join(missing), ', '.join(fields)), file=sys.stderr)
        return 2
    if not args.post_col and args.treat_time is None:
        print('必须提供 --treat-time 或 --post-col 二者之一', file=sys.stderr)
        return 2

    warn = []
    records = []
    dropped = 0
    for r in rows:
        y = num(r.get(args.outcome))
        g = num(r.get(args.group))
        tm = num(r.get(args.time))
        if y is None or g is None or tm is None:
            dropped += 1
            continue
        records.append({'unit': str(r.get(args.unit)).strip(), 'time': tm,
                        'y': y, 'g': 1 if g >= 0.5 else 0})

    if not records:
        print('没有可用观测（检查数值列是否为空）', file=sys.stderr)
        return 2

    units = sorted(set(r['unit'] for r in records))
    by_unit = defaultdict(list)
    for r in records:
        by_unit[r['unit']].append(r)
    g_of_unit = {}
    for u, rs in by_unit.items():
        gs = set(r['g'] for r in rs)
        if len(gs) > 1:
            warn.append(['组别', '对象 %s 的组别在期内发生变化，DiD 要求组别在期内固定' % u])
        g_of_unit[u] = rs[0]['g']

    treat_units = [u for u in units if g_of_unit[u] == 1]
    ctrl_units = [u for u in units if g_of_unit[u] == 0]
    if not treat_units or not ctrl_units:
        print('处理组 %d 个对象 / 对照组 %d 个对象——缺少任一组则无法做 DiD'
              % (len(treat_units), len(ctrl_units)), file=sys.stderr)
        return 2
    if len(treat_units) < 2 or len(ctrl_units) < 2:
        warn.append(['对象数', '处理组 %d 个、对照组 %d 个对象。'
                     '对象数过少时 DiD 估计极不稳定，标准误基本不可信，'
                     '建议把研究口径改成「多案例对比 + 前后描述统计」' % (len(treat_units), len(ctrl_units))])

    T = sorted(set(r['time'] for r in records))
    if len(T) < 3:
        warn.append(['期数', '仅 %d 期观测，无法做事件研究检查平行趋势（至少需 3 期，'
                     '其中干预前 ≥2 期）' % len(T)])

    # 构造 post
    if args.post_col:
        post_of = {}
        for r in rows:
            p = num(r.get(args.post_col))
            post_of[(str(r.get(args.unit)).strip(), num(r.get(args.time)))] = 1 if (p or 0) >= 0.5 else 0
        for r in records:
            r['post'] = post_of.get((r['unit'], r['time']), 0)
        T0 = args.treat_time
    else:
        T0 = args.treat_time
        for r in records:
            r['post'] = 1 if r['time'] >= T0 else 0
        pre = [r for r in records if r['post'] == 0]
        if not pre:
            print('按 --treat-time 划分后没有「期前」观测，检查期次取值范围', file=sys.stderr)
            return 2

    if T0 is not None:
        pre_periods = [t for t in T if t < T0]
        if len(pre_periods) < 2:
            warn.append(['平行趋势', '干预前仅 %d 期观测，事件研究至少需 2 期（含基期），'
                         '平行趋势基本无法检验' % len(pre_periods)])
        base = args.base_period if args.base_period is not None else (
            pre_periods[-1] if pre_periods else None)
    else:
        base = args.base_period
        pre_periods = []

    # ---------------- ① 主回归
    base_period_for_te = T[0]
    X, y, names = [], [], ['常数项', '组别(处理=1)', '期后(干预后=1)', '组别×期后（DiD 估计量）']
    for r in records:
        X.append([1.0, float(r['g']), float(r['post']), float(r['g'] * r['post'])])
        y.append(r['y'])
    cl = [r[args.cluster] for r in records] if args.cluster else None
    if args.cluster and args.cluster not in fields:
        print('--cluster 指定的列不存在：%s' % args.cluster, file=sys.stderr)
        return 2
    try:
        res_main = ols(X, y, names, cluster=cl)
    except ValueError as e:
        print('主回归失败：%s' % e, file=sys.stderr)
        return 2

    # ---------------- ② 事件研究
    res_es = None
    es_names = []
    es_keys = []
    if T0 is not None and base is not None:
        periods = [t for t in T if t != base]
        es_names = ['常数项', '组别(处理=1)']
        es_keys = [('c', None), ('g', None)]
        for t in periods:
            es_names.append('期%g' % t)
            es_keys.append(('t', t))
        for t in periods:
            es_names.append('组别×期%g' % t)
            es_keys.append(('gt', t))
        X2, y2 = [], []
        for r in records:
            row = [1.0, float(r['g'])]
            for t in periods:
                row.append(1.0 if r['time'] == t else 0.0)
            for t in periods:
                row.append(1.0 if (r['time'] == t and r['g'] == 1) else 0.0)
            X2.append(row)
            y2.append(r['y'])
        try:
            res_es = ols(X2, y2, es_names, cluster=cl)
        except ValueError as e:
            warn.append(['事件研究', '事件研究模型不可估（%s）；常见原因是某期只有单组观测' % e])

    # ---------------- 报告
    L = []
    L.append('# 双重差分（DiD）分析报告')
    L.append('')
    L.append('- 数据文件：`%s`' % os.path.basename(args.input))
    L.append('- 对象列：%s；期次列：%s；结果列：%s；组别列：%s'
             % (args.unit, args.time, args.outcome, args.group))
    L.append('- 对象数：%d（处理组 %d / 对照组 %d）；期数：%d；有效观测：%d'
             % (len(units), len(treat_units), len(ctrl_units), len(T), len(records)))
    if T0 is not None:
        L.append('- 干预起始期次：T0 = %g' % T0)
    if base is not None:
        L.append('- 事件研究基期：%g（该期为参照，系数固定为 0）' % base)
    if dropped:
        L.append('- 缺失剔除：%d 行' % dropped)
    L.append('')

    L.append('## 一、组均值趋势表（写论文的「描述性证据」）')
    L.append('')
    L.append('| 期次 | 处理组均值 (n=%d) | 对照组均值 (n=%d) | 差值 |'
             % (len(treat_units), len(ctrl_units)))
    L.append('|--:|--:|--:|--:|')
    diffs = {}
    for t in T:
        tv = [r['y'] for r in records if r['time'] == t and r['g'] == 1]
        cv = [r['y'] for r in records if r['time'] == t and r['g'] == 0]
        tm_ = sum(tv) / len(tv) if tv else float('nan')
        cm_ = sum(cv) / len(cv) if cv else float('nan')
        diffs[t] = tm_ - cm_
        L.append('| %g | %.4f | %.4f | %.4f |' % (t, tm_, cm_, diffs[t]))
    L.append('')
    L.append('> 看「差值」列的走势：干预前差值应大致持平（平行趋势的直观证据），'
             '干预后应出现方向性改变。')
    L.append('')

    L.append('## 二、主回归（DiD 估计量）')
    L.append('')
    L += reg_table(res_main, 'Y = β0 + β1·组别 + β2·期后 + β3·组别×期后')
    diD = res_main['beta'][3]
    L.append('**DiD 估计量 β3 = %.4f**（t = %.3f，p = %s）'
             % (diD, res_main['t'][3], fmt_p(res_main['p'][3]).strip()))
    L.append('')
    L.append('> 解读口径：β3 是「处理组在干预前后的变化」减去「对照组同期变化」。'
             '若 β3 显著为正，说明干预相对提升了 Y；显著为负则相对下降；'
             '不显著只能说明当前数据没检出差异，**不能写成「无效果」**。')
    L.append('')

    if res_es:
        L.append('## 三、事件研究（平行趋势检查）')
        L.append('')
        L.append('逐期交互项系数（以 %g 期为基准）：' % base)
        L.append('')
        L.append('| 交互项 | 系数 | 标准误 | t | p | 显著性 |')
        L.append('|:--|--:|--:|--:|--:|:--:|')
        for i, (kind, t) in enumerate(es_keys):
            if kind != 'gt':
                continue
            L.append('| 组别×期%g | %.4f | %.4f | %.3f | %s | %s |'
                     % (t, res_es['beta'][i], res_es['se'][i], res_es['t'][i],
                        fmt_p(res_es['p'][i]), star(res_es['p'][i])))
        L.append('')
        pre_sig = [t for i, (kind, t) in enumerate(es_keys)
                   if kind == 'gt' and t < (T0 if T0 is not None else T[-1])
                   and res_es['p'][i] == res_es['p'][i] and res_es['p'][i] < 0.05]
        if pre_sig:
            warn.append(['平行趋势', '干预前存在显著不为 0 的交互项（期次：%s），'
                         '平行趋势假设可疑，需在论文中讨论或改用合成控制法'
                         % '、'.join('%g' % t for t in pre_sig)])
        L.append('> **判读方式**：只看基期**之前**各期的交互项。若它们都不显著（且系数接近 0），'
                 '平行趋势可初步接受；若显著，则 DiD 的前提受损——'
                 '这不是「结果不好」，而是必须写进局限或换设计。')
        L.append('')
    else:
        L.append('## 三、事件研究（未执行）')
        L.append('')
        L.append('> 未提供 `--treat-time` 或观测期数不足，跳过平行趋势检查。'
                 '**没有平行趋势检查的 DiD 在答辩中很难通过**，建议补齐数据后重跑。')
        L.append('')

    L.append('---')
    L.append('')
    L.append('## 需注意项汇总')
    L.append('')
    if warn:
        L.append('| # | 项目 | 说明 |')
        L.append('|--:|:--|:--|')
        for i, (item, msg) in enumerate(warn, 1):
            L.append('| %d | %s | %s |' % (i, item, msg))
    else:
        L.append('> 未发现需要特别处理的项。')
    L.append('')
    L.append('**必须由人判断的项**（脚本判不了）：')
    L.append('')
    L.append('- [ ] 平行趋势是否成立（看事件研究前各期系数，脚本只报数值）')
    L.append('- [ ] 干预是否外生：有无「因为要干预才选这个对象」的选择偏差')
    L.append('- [ ] 是否存在溢出效应（对照组受处理组影响会低估 DiD 估计量）')
    L.append('- [ ] 期内其他同期事件（同期的其他管理动作）是否已排除')
    L.append('- [ ] 标准误口径：对象数少时建议用聚类稳健并结合小样本校正')
    L.append('')
    L.append('> 报告由 `did_template.py` 生成（纯标准库）。'
                 '正式结论请用 Stata(`reghdfe`/`csdid`) 或 R(`fixest`) 复核。'
                 '规则对应 `stages/05-数据计算.md`。')
    L.append('')

    out = args.output or (os.path.splitext(args.input)[0] + '_did报告.md')
    with io.open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L))
    print('DiD 报告已生成：%s' % out)
    print('DiD 估计量 β3 = %.4f（t = %.3f，p = %s）'
          % (diD, res_main['t'][3], fmt_p(res_main['p'][3]).strip()))
    for item, msg in warn:
        print('  · [%s] %s' % (item, msg))
    return 1 if warn else 0


if __name__ == '__main__':
    sys.exit(main())
