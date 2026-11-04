#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 05（数据计算）配套脚本：系统动力学（System Dynamics）简化仿真。

对应卡05「新方法专用流程 · 系统动力学（SD）」。
纯 Python 标准库实现「存量—流量 + 辅助变量 + 参数」的欧拉法仿真，
不依赖 Vensim / Stella / PySD。

做四件事：
    ① 因果回路图（以「依赖边」形式列出：谁影响谁）
    ② 仿真轨迹表（存量随时间的取值，可直接画折线图）
    ③ 终值对比（情景 vs 基线）
    ④ 参数敏感性（每个参数 ±20% 对终值的影响，用于找「杠杆点」）

为什么 MEM 论文值得用：
    「改进措施 A 会不会在半年后失效？」这类**动态**问题，用前后对比答不了，
    系统动力学能给出「先降后升」这类非直觉结论，是很好的论文亮点。

门槛与失效条件（卡03 §6 表）：需明确的**因果关系与回路**（由文献/访谈支持）；
不适用纯横截面数据；参数无依据时结果只能当"方向性判断"，不能当预测。

⚠️ 本脚本只报数字与位置、不下对错结论：参数取值是否合理、回路是否成立、
   模拟结果能否外推，全部由人判断。

用法（配置文件为 JSON）：
    python system_dynamics_template.py --demo
    python system_dynamics_template.py --spec 模型.json --samples 12 --output sd报告.md

模型 JSON 结构：
{
  "name": "项目风险存量模型",
  "unit_time": "周",
  "start": 0, "end": 52, "dt": 0.5,
  "params":  { "风险化解率": 0.15, "控制投入强度": 0.5 },
  "aux":     { "新增风险": "0.08 * 风险存量 + 2",
               "风险化解": "风险化解率 * 风险存量 * 控制投入强度" },
  "stocks":  { "风险存量": { "init": 10, "inflows": ["新增风险"], "outflows": ["风险化解"] } },
  "scenarios": { "加强管控": { "控制投入强度": 0.8 } }
}
  · aux 里可以用 + - * / ** 与 exp/sqrt/log/abs/min/max/pow，变量名直接用中文亦可
  · 时间变量名为 t（当前时刻），可用在表达式中

退出码：0 = 无高优先级提示；1 = 有需注意项；2 = 运行错误
"""
import sys
import os
import io
import json
import math
import re
from argparse import ArgumentParser

FUNCS = {
    'exp': math.exp, 'sqrt': math.sqrt, 'log': math.log, 'log10': math.log10,
    'abs': abs, 'min': min, 'max': max, 'pow': pow, 'round': round,
}

IDENT = re.compile(r'[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*')

DEMO = {
    "name": "项目风险存量模型（演示）",
    "unit_time": "周",
    "start": 0, "end": 52, "dt": 0.5,
    "params": {"风险新增率": 0.08, "风险化解率": 0.15, "控制投入强度": 0.5},
    "aux": {
        "新增风险": "风险新增率 * 风险存量 + 2",
        "风险化解": "风险化解率 * 风险存量 * 控制投入强度",
    },
    "stocks": {
        "风险存量": {"init": 10, "inflows": ["新增风险"], "outflows": ["风险化解"]}
    },
    "scenarios": {"加强管控（投入强度 0.8）": {"控制投入强度": 0.8}}
}


def idents_of(expr):
    return set(IDENT.findall(expr or ''))


def validate_names(names, kind):
    for n in names:
        if not n.isidentifier():
            raise ValueError('%s「%s」不是合法的变量名（不能含空格、括号、运算符）' % (kind, n))


def topo_order(aux):
    """辅助变量求值顺序（按依赖关系拓扑排序）；有环则报错"""
    deps = {k: (idents_of(v) & set(aux.keys())) for k, v in aux.items()}
    order, seen, stack = [], set(), []

    def visit(n):
        if n in seen:
            return
        if n in stack:
            raise ValueError('辅助变量存在循环依赖（回路）：%s'
                             % ' → '.join(stack[stack.index(n):] + [n]))
        stack.append(n)
        for d in sorted(deps[n]):
            visit(d)
        stack.pop()
        seen.add(n)
        order.append(n)

    for n in aux:
        visit(n)
    return order


def simulate(spec, param_override=None):
    """返回 (times, series{stock: [值]}, final{stock: 值})"""
    params = dict(spec.get('params', {}))
    if param_override:
        params.update(param_override)
    stocks_spec = spec['stocks']
    aux = spec.get('aux', {})
    order = topo_order(aux)
    start, end, dt = float(spec['start']), float(spec['end']), float(spec['dt'])
    if dt <= 0:
        raise ValueError('dt 必须 > 0')

    state = {s: float(stocks_spec[s].get('init', 0.0)) for s in stocks_spec}
    known = set(stocks_spec) | set(aux) | set(params) | {'t'}

    def ev(node, ctx):
        expr = ctx['expr']
        unknown = idents_of(expr) - known - set(FUNCS)
        if unknown:
            raise ValueError('表达式「%s」里有未定义符号：%s'
                             % (expr, '、'.join(sorted(unknown))))
        env = dict(FUNCS)
        env.update(params)
        env.update(state)
        env.update(ctx['computed'])
        env['t'] = ctx['t']
        return float(eval(expr, {'__builtins__': {}}, env))

    times, series = [], {s: [] for s in stocks_spec}
    t = start
    guard = 0
    while t <= end + 1e-9:
        computed = {}
        for nm in order:
            computed[nm] = ev(nm, {'expr': aux[nm], 'computed': computed, 't': t})
        net = {}
        for s, sp in stocks_spec.items():
            inflow = sum(ev(f, {'expr': f if f not in aux else aux[f],
                                'computed': computed, 't': t}) if f not in aux else computed[f]
                         for f in sp.get('inflows', []))
            outflow = sum(ev(f, {'expr': f if f not in aux else aux[f],
                                 'computed': computed, 't': t}) if f not in aux else computed[f]
                          for f in sp.get('outflows', []))
            net[s] = inflow - outflow
        times.append(t)
        for s in stocks_spec:
            series[s].append(state[s])
        for s in stocks_spec:
            state[s] = state[s] + dt * net[s]
        t = round(t + dt, 10)
        guard += 1
        if guard > 200000:
            raise ValueError('仿真步数超过 20 万步，请增大 dt 或缩小时间跨度')
    final = {s: series[s][-1] for s in stocks_spec}
    return times, series, final


def main(argv=None):
    ap = ArgumentParser(description='系统动力学简化仿真（存量-流量 + 敏感性，纯标准库）')
    ap.add_argument('--spec', default=None, help='模型 JSON 文件路径')
    ap.add_argument('--demo', action='store_true', help='用内置演示模型（项目风险存量）运行')
    ap.add_argument('--samples', type=int, default=12, help='轨迹表抽样行数（默认 12）')
    ap.add_argument('--sens', type=float, default=0.2, help='敏感性扰动比例（默认 ±0.2）')
    ap.add_argument('--no-sens', action='store_true', help='跳过敏感性分析')
    ap.add_argument('--output', default=None, help='报告输出路径（.md）')
    args = ap.parse_args(argv)

    warn = []
    if args.demo or not args.spec:
        spec = DEMO
        src = '内置演示模型'
    else:
        if not os.path.isfile(args.spec):
            print('文件不存在：%s' % args.spec, file=sys.stderr)
            return 2
        try:
            with io.open(args.spec, 'r', encoding='utf-8-sig') as f:
                spec = json.load(f)
        except Exception as e:
            print('模型 JSON 解析失败：%s' % e, file=sys.stderr)
            return 2
        src = os.path.basename(args.spec)

    for key in ('start', 'end', 'dt', 'stocks'):
        if key not in spec:
            print('模型缺少必需字段：%s' % key, file=sys.stderr)
            return 2
    if not spec['stocks']:
        print('stocks 为空，没有任何存量可仿真', file=sys.stderr)
        return 2
    if not spec.get('aux'):
        warn.append(['模型结构', '没有 aux（辅助变量），模型退化为纯线性累加；'
                     '建议至少写出一条非线性的流量方程（含乘除或幂）'])

    try:
        validate_names(list(spec['stocks'].keys()) + list(spec.get('aux', {}).keys())
                       + list(spec.get('params', {}).keys()), '变量')
        times, series, final = simulate(spec)
    except ValueError as e:
        print('仿真失败：%s' % e, file=sys.stderr)
        return 2

    allvals = [v for s in series for v in series[s]]
    if any(abs(v) > 1e12 for v in allvals):
        warn.append(['数值发散', '轨迹出现 >1e12 的取值，模型很可能缺少「上限约束」'
                     '（如 O(N-x) 型的容量限制），结果不可用'])
    if any(v < 0 for v in allvals):
        warn.append(['负值', '轨迹出现负值。存量在现实中不能为负，'
                     '说明流量方程缺少边界条件（如化解量不应超过存量本身）'])

    n = len(times)
    step = max(1, n // max(1, args.samples))
    idxs = list(range(0, n, step))
    if idxs[-1] != n - 1:
        idxs.append(n - 1)

    L = []
    L.append('# 系统动力学仿真报告（简化版）')
    L.append('')
    L.append('- 模型来源：`%s`' % src)
    L.append('- 模型名称：%s' % spec.get('name', '（未命名）'))
    L.append('- 时间设定：%g → %g，步长 dt = %g（%s），共 %d 步'
             % (spec['start'], spec['end'], spec['dt'], spec.get('unit_time', '时间单位'), n))
    L.append('- 存量：%s' % '、'.join(spec['stocks'].keys()))
    L.append('- 参数：%s' % ('、'.join('%s=%g' % (k, v) for k, v in spec.get('params', {}).items())
                             or '（无）'))
    L.append('')

    L.append('## 一、因果回路（依赖边，可据此画因果回路图）')
    L.append('')
    L.append('| 来源 | 影响 | 关系式 |')
    L.append('|:--|:--|:--|')
    aux = spec.get('aux', {})
    for k in aux:
        for d in sorted(idents_of(aux[k])):
            if d in aux or d in spec['stocks'] or d in spec.get('params', {}):
                L.append('| %s | %s | %s |' % (d, k, aux[k]))
    for s, sp in spec['stocks'].items():
        for f in sp.get('inflows', []):
            L.append('| %s | %s（流入） | %s |' % (f, s, aux.get(f, f)))
        for f in sp.get('outflows', []):
            L.append('| %s | %s（流出） | %s |' % (f, s, aux.get(f, f)))
    L.append('')
    L.append('> 写论文时把上表画成因果回路图：箭头上的 + / − 号表示「同向放大 / 反向抑制」。'
             '**正反馈回路（+）会放大，负反馈回路（−）会收敛**——'
             '你的改进措施之所以「先有效后失效」，通常就是负反馈被正反馈追上。')
    L.append('')

    L.append('## 二、仿真轨迹（基线）')
    L.append('')
    L.append('| 时刻 | %s |' % ' | '.join(spec['stocks'].keys()))
    L.append('|--:|%s' % ('--:|' * len(spec['stocks'])))
    for i in idxs:
        L.append('| %g | %s |' % (times[i], ' | '.join('%.4f' % series[s][i] for s in spec['stocks'])))
    L.append('')

    L.append('## 三、情景对比（终值）')
    L.append('')
    scen = spec.get('scenarios', {})
    if scen:
        L.append('| 情景 | 参数改动 | %s |' % ' | '.join(spec['stocks'].keys()))
        L.append('|:--|:--|%s' % ('--:|' * len(spec['stocks'])))
        base_str = ' | '.join('%.4f' % final[s] for s in spec['stocks'])
        L.append('| 基线 | — | %s |' % base_str)
        for name, ov in scen.items():
            try:
                _, _, f2 = simulate(spec, ov)
            except ValueError as e:
                warn.append(['情景', '情景「%s」仿真失败：%s' % (name, e)])
                continue
            chg = []
            for s in spec['stocks']:
                d = (f2[s] - final[s]) / abs(final[s]) * 100 if abs(final[s]) > 1e-12 else float('nan')
                chg.append('%.4f（%+.1f%%）' % (f2[s], d))
            L.append('| %s | %s | %s |'
                     % (name, '、'.join('%s=%g' % (k, v) for k, v in ov.items()), ' | '.join(chg)))
        L.append('')
    else:
        L.append('> 模型未定义 scenarios。建议至少设一个「改进措施情景」'
                 '（如把某个控制参数提高 20%），否则无法回答「改进有用吗」。')
        L.append('')

    L.append('## 四、参数敏感性（±%d%%，看终值变化）' % int(args.sens * 100))
    L.append('')
    sens_rows = []
    if args.no_sens:
        L.append('> 已跳过（--no-sens）。')
        L.append('')
    elif not spec.get('params'):
        L.append('> 模型没有参数，无法做敏感性分析。')
        L.append('')
    else:
        L.append('| 参数 | 扰动 | %s |' % ' | '.join('%s 变化率' % s for s in spec['stocks']))
        L.append('|:--|:--|%s' % ('--:|' * len(spec['stocks'])))
        for p, v0 in spec['params'].items():
            for sign, tag in ((1 + args.sens, '+%d%%' % int(args.sens * 100)),
                              (1 - args.sens, '−%d%%' % int(args.sens * 100))):
                try:
                    _, _, f3 = simulate(spec, {p: v0 * sign})
                except ValueError as e:
                    warn.append(['敏感性', '参数 %s 扰动 %s 时仿真失败：%s' % (p, tag, e)])
                    continue
                cells = []
                for s in spec['stocks']:
                    d = (f3[s] - final[s]) / abs(final[s]) * 100 if abs(final[s]) > 1e-12 else float('nan')
                    cells.append('%+.2f%%' % d)
                    sens_rows.append((p, s, abs(d)))
                L.append('| %s | %s | %s |' % (p, tag, ' | '.join(cells)))
        L.append('')
        if sens_rows:
            sens_rows.sort(key=lambda z: -z[2])
            L.append('灵敏度最高的三项（＝模型结论最依赖的假设，也是**最需要找文献依据**的三个数）：')
            L.append('')
            for p, s, d in sens_rows[:3]:
                L.append('- 参数 `%s` 对 `%s` 终值的影响幅度约 %.2f%%' % (p, s, d))
            L.append('')
            top = sens_rows[0]
            if top[2] < 2.0:
                warn.append(['灵敏度', '所有参数的 ±%d%% 扰动对终值影响都 < 2%%，'
                             '说明模型对参数不敏感——多半是方程结构太弱（线性、无回路），'
                             '这样的模型支撑不了「动态」结论' % int(args.sens * 100)])
            elif top[2] > 60.0:
                warn.append(['灵敏度', '参数 `%s` 的 ±%d%% 扰动就让终值变动 %.1f%%，'
                             '模型高度依赖该参数取值；论文里必须给出它的来源依据'
                             % (top[0], int(args.sens * 100), top[2])])

    L.append('---')
    L.append('')
    L.append('## 五、需注意项汇总')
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
    L.append('- [ ] 因果回路的每一条边是否有文献或访谈依据（拍脑袋连边＝模型没有效度）')
    L.append('- [ ] 参数取值来源（实测/文献/专家估计），以及不确定性范围')
    L.append('- [ ] 存量初值是否有依据（不能为了曲线好看而调）')
    L.append('- [ ] 模型边界是否把关键变量排除了（边界外变量仍在变会影响结论）')
    L.append('- [ ] 结果是「方向性判断」还是「数值预测」——无参数量化依据时只能写前者')
    L.append('- [ ] 建议用 Vensim / PySD 复核，并做**极端条件测试**（参数取边界值）')
    L.append('')
    L.append('> 报告由 `system_dynamics_template.py` 生成（纯标准库，欧拉法）。'
             '规则对应 `stages/05-数据计算.md`。')
    L.append('')

    out = args.output or ('系统动力学报告.md' if args.demo else
                          (os.path.splitext(args.spec)[0] + '_sd报告.md'))
    with io.open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L))
    print('系统动力学报告已生成：%s' % out)
    print('存量终值：%s' % '，'.join('%s=%.4f' % (s, final[s]) for s in spec['stocks']))
    for item, msg in warn:
        print('  · [%s] %s' % (item, msg))
    return 1 if warn else 0


if __name__ == '__main__':
    sys.exit(main())
