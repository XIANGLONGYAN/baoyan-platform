#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 05（数据计算）配套脚本：fsQCA 模糊集定性比较分析（简化可跑版）。

对应卡05「新方法专用流程 · fsQCA」。
**不依赖 fsQCA 3.0 / R / Stata**，纯 Python 标准库走完三段：
    ① 校准（直接校准法简化为三点线性锚：完全不隶属 / 交叉点 / 全隶属）
    ② 必要性分析（单条件一致性 ≥ 0.9 报为「可能是必要条件」）
    ③ 真值表构建 + 充分性分析（一致性 / PRI / 原始覆盖度 / 唯一覆盖度）
       + 布尔最小化（Quine-McCluskey，对应「简约解」思路）

门槛与失效条件（卡03 §6 表）：案例数建议 20–80；< 20 只作探索性演示，不要写进结论。

⚠️ 本脚本**只报事实与位置、不下对错结论、不评分**：
   - 线性校准是对数理 logistic 校准的近似，正式结论请用 fsQCA 软件做直接校准法
   - 「必要条件」只是数值 ≥ 0.9 的提示，是否成立要结合理论与文献判断
   - 中间解需要人工指定反事实假设，脚本不代拍
   报告末尾固定列出「必须由人判断的项」。

数据格式：CSV，一行一个案例，一列一个变量（条件 + 结果），首行表头。
    case,X1,X2,X3,Y
    项目A,4.2,3.8,5.0,4.5
    项目B,2.1,4.4,3.3,3.9
    ...

用法：
    python fsqca_template.py 案例表.csv --conditions X1,X2,X3 --outcome Y
    python fsqca_template.py 案例表.csv --conditions X1,X2,X3 --outcome Y \\
        --calib 0.05,0.5,0.95 --freq 1 --consist 0.8 --output fsqca报告.md

退出码：0 = 无高优先级提示；1 = 有需注意项；2 = 运行错误
"""
import sys
import os
import io
import csv
import math
from argparse import ArgumentParser
from itertools import product

# ---------------------------------------------------------------- 数据读取

def read_csv(path):
    """读 CSV（兼容 Excel 导出的 utf-8-sig BOM），返回 (字段名, 行列表)"""
    if not os.path.isfile(path):
        raise FileNotFoundError('文件不存在: %s' % path)
    with io.open(path, 'r', encoding='utf-8-sig', newline='') as f:
        rd = csv.DictReader(f)
        if not rd.fieldnames:
            raise ValueError('CSV 没有表头行，无法识别变量名')
        rows = [r for r in rd if any((v or '').strip() for v in r.values())]
    return [h.strip() for h in rd.fieldnames], rows


def to_float(v):
    if v is None:
        return None
    s = str(v).strip().replace('%', '').replace(',', '')
    if s == '':
        return None
    try:
        return float(s)
    except ValueError:
        return None


# ---------------------------------------------------------------- 校准

def quantile(vals, q):
    """线性插值分位数（与 numpy.percentile 默认一致）"""
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return 0.0
    if n == 1:
        return s[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return s[lo] * (1 - frac) + s[hi] * frac


def calibrate(vals, q_out, q_cross, q_in):
    """三点锚线性校准。返回 (隶属度列表, 三个锚点, 提示列表)"""
    t_out = quantile(vals, q_out)
    t_cross = quantile(vals, q_cross)
    t_in = quantile(vals, q_in)
    notes = []
    if t_in <= t_cross or t_cross <= t_out:
        notes.append('三点锚出现并列（%s / %s / %s），说明该变量取值高度集中，'
                     '校准结果会退化，建议改用理论锚点（--anchors）或换指标'
                     % (round(t_out, 4), round(t_cross, 4), round(t_in, 4)))
    out = []
    for x in vals:
        if x >= t_in:
            m = 1.0
        elif x <= t_out:
            m = 0.0
        elif x >= t_cross:
            m = 0.5 + 0.5 * (x - t_cross) / (t_in - t_cross) if t_in > t_cross else 0.5
        else:
            m = 0.5 * (x - t_out) / (t_cross - t_out) if t_cross > t_out else 0.0
        out.append(min(1.0, max(0.0, round(m, 4))))
    return out, (t_out, t_cross, t_in), notes


# ---------------------------------------------------------------- 一致性 / 覆盖度

def cons_nec(x, y):
    """必要性一致性 = Σmin(X,Y) / ΣY"""
    sy = sum(y)
    if sy <= 0:
        return float('nan')
    return sum(min(a, b) for a, b in zip(x, y)) / sy


def cov_nec(x, y):
    """必要性覆盖度 = Σmin(X,Y) / ΣX（注意分母是条件自身，不是结果）"""
    sx = sum(x)
    if sx <= 0:
        return float('nan')
    return sum(min(a, b) for a, b in zip(x, y)) / sx


def cons_suf(x, y):
    """充分性一致性 = Σmin(X,Y) / ΣX"""
    sx = sum(x)
    if sx <= 0:
        return float('nan')
    return sum(min(a, b) for a, b in zip(x, y)) / sx


def pri(x, y):
    num = sum(min(a, b) for a, b in zip(x, y)) - sum(min(a, 1.0 - b) for a, b in zip(x, y))
    den = sum(x) - sum(min(a, 1.0 - b) for a, b in zip(x, y))
    if abs(den) < 1e-12:
        return float('nan')
    return num / den


def coverage(x, y):
    sy = sum(y)
    if sy <= 0:
        return float('nan')
    return sum(min(a, b) for a, b in zip(x, y)) / sy


# ---------------------------------------------------------------- Quine-McCluskey

def quine_mccluskey(minterms, nvars, labels):
    """仅对保留行做布尔最小化（不使用逻辑余项）→ 对应 fsQCA 的「简约解」思路。
    minterms: set of tuple(0/1)；返回 (质蕴含项集合, 最小覆盖表达式列表)"""
    minterms = set(tuple(str(int(x)) for x in m) for m in minterms)
    if not minterms:
        return set(), []

    def merge_ok(a, b):
        diff = [i for i in range(nvars) if a[i] != b[i]]
        return diff[0] if len(diff) == 1 and a[diff[0]] != '-' and b[diff[0]] != '-' else None

    primes = set()
    current = set(minterms)
    while current:
        used = set()
        nxt = set()
        lst = sorted(current, key=lambda t: ''.join('-' if x == '-' else str(x) for x in t))
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                k = merge_ok(lst[i], lst[j])
                if k is None:
                    continue
                merged = tuple('-' if idx == k else lst[i][idx] for idx in range(nvars))
                nxt.add(merged)
                used.add(lst[i])
                used.add(lst[j])
        for t in current:
            if t not in used:
                primes.add(t)
        current = nxt

    def covers(p, m):
        return all(pi == '-' or pi == mi for pi, mi in zip(p, m))

    # 贪心最小覆盖（先覆盖度大、再项数少），够用且结果稳定
    remaining = set(minterms)
    chosen = []
    while remaining:
        best, best_new, best_size = None, -1, 99
        for p in primes:
            new = sum(1 for m in remaining if covers(p, m))
            size = sum(1 for pi in p if pi != '-')
            if new > best_new or (new == best_new and size < best_size):
                best, best_new, best_size = p, new, size
        if best is None or best_new <= 0:
            break
        chosen.append(best)
        remaining = {m for m in remaining if not covers(best, m)}

    def fmt(p):
        parts = []
        for pi, lb in zip(p, labels):
            parts.append(lb if pi == '1' else ('~' + lb))
        return '*'.join(parts) if parts else '(空)'

    return primes, sorted(fmt(p) for p in chosen)


# ---------------------------------------------------------------- 主流程

def analyse(vals_map, conds, out_name, neg, qs, freq, consist):
    """返回 (报告行列表, 提示列表)"""
    L = []
    warn = []

    y_raw = vals_map[out_name]
    n = len(y_raw)
    if neg:
        L.append('### 结果变量：~%s（取反，研究「什么组合导致**低**结果」）' % out_name)
    else:
        L.append('### 结果变量：%s' % out_name)
    L.append('')

    # ① 校准
    L.append('#### ① 校准（三点锚）')
    L.append('')
    L.append('| 变量 | 完全不隶属(p%.2f) | 交叉点(p%.2f) | 全隶属(p%.2f) | 校准后≥0.5 的案例数 |'
             % (qs[0], qs[1], qs[2]))
    L.append('|:--|--:|--:|--:|--:|')
    cal = {}
    for nm in conds + [out_name]:
        m, anchors, notes = calibrate(vals_map[nm], qs[0], qs[1], qs[2])
        for nt in notes:
            warn.append(['校准', '%s：%s' % (nm, nt)])
        cal[nm] = m
        L.append('| %s | %.4f | %.4f | %.4f | %d |'
                 % (nm, anchors[0], anchors[1], anchors[2], sum(1 for v in m if v >= 0.5)))
    L.append('')

    y = cal[out_name]
    if neg:
        y = [round(1.0 - v, 4) for v in y]

    # ② 必要性
    L.append('#### ② 必要性分析（单条件）')
    L.append('')
    L.append('| 条件 | 必要性一致性 | 覆盖度 | 数值提示 |')
    L.append('|:--|--:|--:|:--|')
    for nm in conds:
        for sign, x in (('', cal[nm]), ('~', [round(1.0 - v, 4) for v in cal[nm]])):
            c = cons_nec(x, y)
            cv = cov_nec(x, y)
            L.append('| %s%s | %.4f | %.4f | %s |'
                     % (sign, nm, c, cv, '≥0.9，需结合理论判断是否为必要条件' if c >= 0.9 else ''))
            if c >= 0.9:
                warn.append(['必要条件', '%s%s 必要性一致性 %.4f ≥ 0.9，'
                             '请确认它在理论上是否真的是必要条件' % (sign, nm, c)])
    L.append('')
    L.append('> 通行阈值 0.9；阈值 0.8 时误报明显变多，**不建议为凑结论下调阈值**。')
    L.append('')

    # ③ 真值表 + 充分性
    k = len(conds)
    L.append('#### ③ 真值表与充分性分析（%d 个条件 → 最多 %d 个组合）' % (k, 2 ** k))
    L.append('')
    L.append('| # | %s | 隶属案例数 | 结果一致性 | PRI | 原始覆盖度 | 是否保留 |'
             % ' | '.join(conds))
    L.append('|--:|%s--:|--:|--:|--:|--:|:--:|' % ('--:|' * k))
    rows = []
    mem_all = [cal[nm] for nm in conds]
    for combo in product([0, 1], repeat=k):
        corner = []
        for pos, bit in enumerate(combo):
            corner.append(mem_all[pos] if bit == 1 else [round(1.0 - v, 4) for v in mem_all[pos]])
        cm = [min(vals) for vals in zip(*corner)]
        cnt = sum(1 for v in cm if v >= 0.5)
        cs = cons_suf(cm, y)
        p = pri(cm, y)
        cv = coverage(cm, y)
        keep = (cnt >= freq) and (cs >= consist)
        rows.append({'bits': tuple(combo), 'cnt': cnt, 'cons': cs, 'pri': p,
                     'cov': cv, 'mem': cm, 'keep': keep})
    for ridx, r in enumerate(sorted(rows, key=lambda z: -(z['cons'] if z['cons'] == z['cons'] else -1)), 1):
        L.append('| %d | %s | %d | %.4f | %.4f | %.4f | %s |'
                 % (ridx, ' | '.join('1' if b else '0' for b in r['bits']),
                    r['cnt'], r['cons'], r['pri'], r['cov'],
                    '✅' if r['keep'] else ''))
    L.append('')

    kept = [r for r in rows if r['keep']]
    if not kept:
        warn.append(['充分性', '没有组合同时满足「频次≥%d」与「一致性≥%.2f」；'
                     '样本量或阈值需重新评估，不要为了让组合留下来而降低一致性阈值'
                     % (freq, consist)])

    # 唯一覆盖度
    L.append('#### ④ 保留组合的覆盖度拆分')
    L.append('')
    if kept:
        L.append('| 组合 | 原始覆盖度 | 唯一覆盖度 | 一致性 |')
        L.append('|:--|--:|--:|--:|')
        uq_pairs = []
        for r in sorted(kept, key=lambda z: -z['cov']):
            others = [o['mem'] for o in kept if o is not r]
            if others:
                other_union = [max(vals) for vals in zip(*others)]
            else:
                other_union = [0.0] * n
            uq_num = sum(min(cm, yy, 1.0 - ou) for cm, yy, ou in zip(r['mem'], y, other_union))
            uq = uq_num / sum(y) if sum(y) > 0 else float('nan')
            uq_pairs.append((r['cov'], uq))
            L.append('| %s | %.4f | %.4f | %.4f |'
                     % ('*'.join(nm if b else '~' + nm for nm, b in zip(conds, r['bits'])),
                        r['cov'], uq, r['cons']))
        L.append('')
        if uq_pairs and all(abs(a - b) < 1e-4 for a, b in uq_pairs):
            L.append('> 本次各组合的「唯一覆盖度」与「原始覆盖度」几乎相同，'
                     '说明组合之间几乎没有共同案例。若你预期多个组合指向同一批案例，'
                     '请回查校准锚点是否把隶属度整体压得过低。')
            L.append('')
        primes, exprs = quine_mccluskey(set(r['bits'] for r in kept), k, conds)
        L.append('#### ⑤ 布尔最小化（Quine-McCluskey，不使用逻辑余项 → 简约解思路）')
        L.append('')
        if exprs:
            for e in exprs:
                L.append('- `%s`' % e)
        else:
            L.append('> 保留组合无法进一步合并（无相邻项）。')
        L.append('')
        L.append('> ⚠️ 这只是**简约解**：中间解需人工指定「容易/困难反事实」后另行求解，'
                 '脚本不代拍。写论文时应同时报告复杂解与简约解，并说明反事实假设。')
    else:
        L.append('> 无保留组合，跳过覆盖度拆分与布尔最小化。')
    L.append('')

    # 案例数门槛
    if n < 20:
        warn.append(['样本量', '案例数 %d < 20，fsQCA 的一致性/覆盖度不稳定；'
                     '只能作探索性演示，不能作为主结论' % n])
    elif n > 80:
        warn.append(['样本量', '案例数 %d > 80，超出 fsQCA 的常见适用范围；'
                     '建议先做聚类或分样本' % n])
    return L, warn


def main(argv=None):
    ap = ArgumentParser(description='fsQCA 模糊集定性比较分析（简化可跑版，纯标准库）')
    ap.add_argument('input', help='案例表 CSV（一行一案例，一列一变量）')
    ap.add_argument('--conditions', required=True, help='条件变量名，逗号分隔，最多 6 个')
    ap.add_argument('--outcome', required=True, help='结果变量名')
    ap.add_argument('--calib', default='0.05,0.5,0.95',
                    help='三点锚分位数：完全不隶属,交叉点,全隶属（默认 0.05,0.5,0.95）')
    ap.add_argument('--freq', type=int, default=1, help='真值表频次阈值（默认 1）')
    ap.add_argument('--consist', type=float, default=0.8, help='一致性阈值（默认 0.8）')
    ap.add_argument('--no-negate', action='store_true', help='不做 ~结果 的反向分析')
    ap.add_argument('--output', default=None, help='报告输出路径（.md）')
    args = ap.parse_args(argv)

    try:
        fields, rows = read_csv(args.input)
    except Exception as e:
        print('读取失败：%s' % e, file=sys.stderr)
        return 2

    conds = [c.strip() for c in args.conditions.split(',') if c.strip()]
    if len(conds) > 6:
        print('条件数 %d > 6，真值表规模已不适用 fsQCA，请先做条件筛选' % len(conds), file=sys.stderr)
        return 2
    need = conds + [args.outcome]
    missing = [c for c in need if c not in fields]
    if missing:
        print('列不存在：%s\n可用列：%s' % (', '.join(missing), ', '.join(fields)), file=sys.stderr)
        return 2

    try:
        qs = [float(x) for x in args.calib.split(',')]
        if len(qs) != 3 or not (0 <= qs[0] < qs[1] < qs[2] <= 1):
            raise ValueError
    except ValueError:
        print('--calib 需为 0≤a<b<c≤1 的三个数，如 0.05,0.5,0.95', file=sys.stderr)
        return 2

    # 抽取数值 + 缺失处理
    vals_map = {}
    dropped = 0
    keep_idx = []
    for i, r in enumerate(rows):
        ok = True
        tmp = {}
        for c in need:
            v = to_float(r.get(c))
            if v is None:
                ok = False
                break
            tmp[c] = v
        if ok:
            keep_idx.append(i)
            for c in need:
                vals_map.setdefault(c, []).append(tmp[c])
        else:
            dropped += 1

    n = len(keep_idx)
    if n < 5:
        print('有效案例仅 %d 个，不足以做真值表分析' % n, file=sys.stderr)
        return 2
    print('读取案例 %d 行，有效 %d 行，缺失剔除 %d 行' % (len(rows), n, dropped))

    lines = []
    lines.append('# fsQCA 分析报告（简化可跑版）')
    lines.append('')
    lines.append('- 数据文件：`%s`' % os.path.basename(args.input))
    lines.append('- 条件变量：%s' % '、'.join(conds))
    lines.append('- 结果变量：%s' % args.outcome)
    lines.append('- 有效性：有效案例 %d 个（缺失剔除 %d 行）' % (n, dropped))
    lines.append('- 阈值：频次 ≥ %d，一致性 ≥ %.2f' % (args.freq, args.consist))
    lines.append('')
    if dropped:
        lines.append('> 有 %d 行含缺失值被整体剔除。若缺失比例高，'
                     '请先回卡04 处理（说明处理方式），不要默认当作「不隶属=0」。' % dropped)
        lines.append('')

    all_warn = []
    body, w = analyse(vals_map, conds, args.outcome, False, qs, args.freq, args.consist)
    lines += body
    all_warn += w
    if not args.no_negate:
        lines.append('---')
        lines.append('')
        body, w = analyse(vals_map, conds, args.outcome, True, qs, args.freq, args.consist)
        lines += body
        all_warn += w

    lines.append('---')
    lines.append('')
    lines.append('## 需注意项汇总')
    lines.append('')
    if all_warn:
        lines.append('| # | 项目 | 说明 |')
        lines.append('|--:|:--|:--|')
        for i, (item, msg) in enumerate(all_warn, 1):
            lines.append('| %d | %s | %s |' % (i, item, msg))
    else:
        lines.append('> 未发现需要特别处理的项。')
    lines.append('')
    lines.append('**必须由人判断的项**（脚本判不了）：')
    lines.append('')
    lines.append('- [ ] 三点锚是否应改用理论锚点（文献/标准给出的阈值）而不是样本分位数')
    lines.append('- [ ] 被标为「可能是必要条件」的条件，理论上是否真的是必要条件')
    lines.append('- [ ] 一致性阈值取 0.75 / 0.8 / 0.85 的依据（学校与目标期刊惯例不同）')
    lines.append('- [ ] 中间解的反事实假设（哪些逻辑余项可以假定为「结果出现」）')
    lines.append('- [ ] 组合的实质解释：这个「配方」在业务上讲得通吗？')
    lines.append('')
    lines.append('> 报告由 `fsqca_template.py` 生成（纯标准库，线性校准近似）。'
                 '正式结论请用 fsQCA 3.0 / R(`QCA`) 复核。规则对应 `stages/05-数据计算.md`。')
    lines.append('')

    text = '\n'.join(lines)
    out = args.output or (os.path.splitext(args.input)[0] + '_fsqca报告.md')
    with io.open(out, 'w', encoding='utf-8') as f:
        f.write(text)
    print('fsQCA 报告已生成：%s' % out)
    for item, msg in all_warn:
        print('  · [%s] %s' % (item, msg))
    return 1 if all_warn else 0


if __name__ == '__main__':
    sys.exit(main())
