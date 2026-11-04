#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 03（研究设计）/ 卡 05（数据计算）配套脚本：研究方法适用性自查。

对应卡03 附录「第七步：方法选择决策树」与卡05「新方法专用流程」。

用途：**在动手跑分析之前**，按你手上数据的规模与类型，把方法筛一遍，回答三个问题：
    ① 我的数据能支撑哪些方法？（可支撑）
    ② 哪些方法数据不够、硬上会被答辩追问？（不建议）
    ③ 哪些方法是缺某类数据、而不是数据量不够？（不适用，需要先补数据源）

⚠️ 本脚本**只报事实与门槛比对结果，不替你决定研究方法**。门槛值来自
   `stages/03-研究设计.md` 各方法表，均为学科惯例值，不同学校/期刊可能有差异；
   最终选哪些方法属研究设计决策，须结合文献先例与导师意见。

用法（按你手上的数据填参数，缺的就不填）：

    # 例：软件项目经理，有 3 年禅道数据（60 个月度记录）、12 个项目的横向对比
    python method_fit_check.py --rows 60 --units 12 --periods 3 --data-type panel

    # 例：医院信息科，有 3200 条运维工单文本
    python method_fit_check.py --texts 3200 --data-type text

    # 例：想专门核验两个方法能不能做
    python method_fit_check.py --cases 30 --conditions 4 --want fsQCA,DEA

参数速查：
    --rows        样本行数（问卷份数 / 记录条数 / 观测数）
    --cases       案例数（定性案例 / 项目数 / 工单数，用于 fsQCA、过程挖掘）
    --texts       文本条数（工单描述 / 需求描述 / 访谈转录）
    --units       对象数（网点 / 门店 / 项目 / 决策单元 DMU / 面板对象）
    --periods     期数（时间点个数；面板数据的期数）
    --groups      组数（处理组 + 对照组共几组，通常 2）
    --indicators  指标个数（评价指标 / 自变量个数 / 投入产出指标数）
    --conditions  fsQCA 条件变量个数
    --experts     可参与的专家人数
    --nodes       网络节点数（干系人网络等）
    --steps       流程步骤数
    --has-causal  有明确因果关系与回路（文献/访谈支持）→ 加此项
    --data-type   数据类型，可多选逗号分隔：likert / ratio / text / eventlog / panel / qualitative
    --want        只核验指定方法（逗号分隔，支持模糊匹配）

退出码：0 = 可支撑方法 ≥ 3 且无严重冲突；1 = 有需注意项；2 = 运行错误
"""
import sys
import io
import os
from argparse import ArgumentParser

# ---------------------------------------------------------------- 方法登记表
# 每项：(方法名, 分级, 依赖的输入, 判定函数, 配套脚本/落点)
# 判定函数返回 (状态码, 说明)；状态码：ok / weak / no / na

def _mk(name, level, dep, fn, where):
    return {'name': name, 'level': level, 'dep': dep, 'fn': fn, 'where': where}


def registry():
    def simple(getter, lo, lo_msg, hard=True, unit='该项'):
        def f(d):
            v = getter(d)
            if v is None:
                return 'na', '未提供该项数据，无法判断'
            if v >= lo:
                return 'ok', lo_msg(v)
            if hard:
                return 'no', '%s需 ≥ %d，当前 %d' % (unit, lo, v)
            return 'weak', '%s略低于建议值 %d，当前 %d' % (unit, lo, v)
        return f

    M = []
    M.append(_mk('描述性统计 / 频次分析', 'L1', ['rows'], simple(lambda d: d['rows'], 10,
                                                          lambda v: '样本 %d，可直接做' % v),
                 'scripts/fallback/hypothesis_testing_template.py'))
    M.append(_mk('问卷信效度检验（Cronbach α / KMO）', 'L2', ['rows'], simple(lambda d: d['rows'], 100,
                                                                    lambda v: '问卷 %d 份，满足题项×5 的经验门槛' % v),
                 'stages/05-数据计算.md 附录 1–3'))
    M.append(_mk('相关分析', 'L2', ['rows'], simple(lambda d: d['rows'], 34,
                                                lambda v: '样本 %d，可检出大效应量相关' % v),
                 'stages/05-数据计算.md 附录 7'))
    M.append(_mk('多元回归 / 假设检验', 'L2', ['rows', 'indicators'],
                 lambda d: ('na', '未提供样本量') if d['rows'] is None else (
                     'ok', '样本 %d，自变量控制在 %d 个以内' % (d['rows'], max(1, (d['rows'] or 0) // 20)))
                 if (d['rows'] or 0) >= 20 * ((d['indicators'] or 1) + 1)
                 else ('no', '经验门槛为「每个自变量 ≥ 20 例」：样本 %s / 自变量 %s' % (d['rows'], d['indicators'])),
                 'scripts/fallback/assumption_checks.py'))
    M.append(_mk('结构方程模型 SEM', 'L2', ['rows'], simple(lambda d: d['rows'], 200,
                                                       lambda v: '样本 %d，达到 SEM 的样本门槛' % v),
                 'stages/05-数据计算.md 附录 7'))
    M.append(_mk('中介 / 调节效应（Bootstrap）', 'L2', ['rows'], simple(lambda d: d['rows'], 200,
                                                                lambda v: '样本 %d，可做 Bootstrap 中介检验' % v),
                 'stages/05-数据计算.md 附录 6'))
    M.append(_mk('前后对比 / 配对 t 检验', 'L2', ['periods'],
                 lambda d: ('na', '未提供期数') if d['periods'] is None else (
                     ('ok', '有 %d 个时间点，可做前后对比' % d['periods']) if d['periods'] >= 2
                     else ('no', '至少需要 2 个时间点（改进前 / 改进后）')),
                 'scripts/fallback/before_after_validation_template.py'))
    M.append(_mk('AHP / FAHP（主观赋权）', 'L2', ['experts'],
                 lambda d: ('na', '未提供专家人数') if d['experts'] is None else (
                     ('ok', '%d 位专家，满足 3–7 位的要求' % d['experts']) if d['experts'] >= 3
                     else ('no', '专家 ≥ 3 位才可靠，当前 %d 位' % d['experts'])),
                 'stages/05-数据计算.md 第二步'))
    M.append(_mk('熵权法 / CRITIC（客观赋权）', 'L2', ['units', 'indicators'],
                 lambda d: ('na', '未提供对象数或指标数') if (d['units'] is None or d['indicators'] is None) else (
                     ('ok', '%d 个对象 × %d 个指标，可算权重' % (d['units'], d['indicators']))
                     if d['units'] >= 3 and d['indicators'] >= 3
                     else ('no', '至少需 3 个对象 × 3 个指标')),
                 'stages/05-数据计算.md 第二步'))
    M.append(_mk('TOPSIS / 模糊综合评价', 'L2', ['units', 'indicators'],
                 lambda d: ('na', '未提供对象数或指标数') if (d['units'] is None or d['indicators'] is None) else (
                     ('ok', '%d 个对象可排序' % d['units']) if d['units'] >= 3 and d['indicators'] >= 3
                     else ('no', '至少需 3 个对象 × 3 个指标')),
                 'stages/05-数据计算.md 第二步'))
    M.append(_mk('DEA（效率评价）', 'L2', ['units', 'indicators'],
                 lambda d: ('na', '未提供对象数或指标数') if (d['units'] is None or d['indicators'] is None) else (
                     ('ok', '%d 个 DMU / %d 个投入产出指标，比例充足' % (d['units'], d['indicators']))
                     if d['units'] >= 2 * d['indicators']
                     else ('no', 'DMU 数需 ≥ 投入产出指标数之和的 2–3 倍：%d < %d'
                           % (d['units'], 2 * d['indicators']))),
                 'stages/03-研究设计.md §6.7'))
    M.append(_mk('Malmquist 指数（跨期效率）', 'L2', ['units', 'periods'],
                 lambda d: ('na', '未提供对象数或期数') if (d['units'] is None or d['periods'] is None) else (
                     ('ok', '%d 个对象 × %d 期，可做跨期效率分解' % (d['units'], d['periods']))
                     if d['units'] >= 3 and d['periods'] >= 2
                     else ('no', '需面板数据：对象 ≥ 3 且期数 ≥ 2')),
                 'stages/03-研究设计.md §6.7'))
    M.append(_mk('BWM（最优最劣法）', 'L2', ['experts'],
                 lambda d: ('na', '未提供专家人数') if d['experts'] is None else (
                     ('ok', '%d 位专家，落在 5–9 位的建议区间' % d['experts']) if 5 <= d['experts'] <= 9
                     else ('weak', '专家 %d 位；BWM 建议 5–9 位，过少会不稳定' % d['experts'])),
                 'stages/03-研究设计.md §6.4'))
    M.append(_mk('DEMATEL（因素因果关系）', 'L2', ['experts'],
                 lambda d: ('na', '未提供专家人数') if d['experts'] is None else (
                     ('ok', '%d 位专家，可做影响矩阵' % d['experts']) if d['experts'] >= 5
                     else ('weak', '建议 5–9 位专家，当前 %d 位' % d['experts'])),
                 'stages/03-研究设计.md §6.4'))
    M.append(_mk('SPC 控制图 / Cp·Cpk', 'L2', ['rows'],
                 lambda d: ('na', '未提供记录数') if d['rows'] is None else (
                     ('ok', '%d 个观测，可建控制图（建议子组 20–25 组）' % d['rows']) if d['rows'] >= 25
                     else ('no', '控制图至少需 20–25 组子组数据')),
                 'stages/05-数据计算.md 制造质量流程'))
    M.append(_mk('FMEA / 风险矩阵', 'L2', ['cases'],
                 lambda d: ('na', '未提供案例/条目数') if d['cases'] is None else (
                     ('ok', '%d 条失效模式 / 风险事件，可排序 RPN' % d['cases']) if d['cases'] >= 5
                     else ('weak', '条目偏少（%d），RPN 排序意义有限' % d['cases'])),
                 'stages/05-数据计算.md 制造/金融流程'))
    M.append(_mk('挣值法 EVM', 'L2', ['periods'],
                 lambda d: ('na', '未提供期数') if d['periods'] is None else (
                     ('ok', '有 %d 个时间点，可算 SPI/CPI 序列' % d['periods']) if d['periods'] >= 3
                     else ('no', 'EVM 至少需要 3 个时间点的 PV/EV/AC')),
                 'stages/05-数据计算.md 挣值法流程'))
    M.append(_mk('SERVQUAL / IPA（服务质量）', 'L2', ['rows'],
                 lambda d: ('na', '未提供问卷份数') if d['rows'] is None else (
                     ('ok', '问卷 %d 份，可算五维度差距分' % d['rows']) if d['rows'] >= 50
                     else ('weak', '问卷 %d 份偏少，五维度差距分不稳（建议 ≥ 50）' % d['rows'])),
                 'stages/05-数据计算.md 服务质量流程'))
    M.append(_mk('社会网络分析 SNA', 'L2', ['nodes'],
                 lambda d: ('na', '未提供网络节点数') if d['nodes'] is None else (
                     ('ok', '%d 个节点，可报密度/中心性' % d['nodes']) if d['nodes'] >= 20
                     else ('no', '网络 < 20 个节点时结构指标意义有限')),
                 'stages/03-研究设计.md §6.5'))
    M.append(_mk('系统动力学 SD ✅', 'L2', ['has_causal'],
                 lambda d: ('ok', '有因果回路依据，可建存量-流量模型') if d['has_causal']
                 else ('na', '未声明有因果回路依据——缺的不是数据量，而是「谁影响谁」的依据'),
                 'scripts/fallback/system_dynamics_template.py'))
    M.append(_mk('离散事件仿真 DES', 'L2', ['steps', 'periods'],
                 lambda d: ('na', '未提供流程步数') if d['steps'] is None else (
                     ('ok', '%d 个流程步骤，可建仿真模型（需重复运行 ≥ 100 次）' % d['steps']) if d['steps'] >= 3
                     else ('no', '流程步骤 < 3 时仿真无意义')),
                 'stages/03-研究设计.md §6.3'))
    M.append(_mk('fsQCA ✅', 'L3', ['cases', 'conditions'],
                 lambda d: _check_fsqca(d), 'scripts/fallback/fsqca_template.py'))
    M.append(_mk('NCA（必要条件分析）', 'L3', ['cases'],
                 lambda d: ('na', '未提供案例数') if d['cases'] is None else (
                     ('ok', '%d 个案例，可做必要条件分析（须与 fsQCA 配对）' % d['cases']) if d['cases'] >= 20
                     else ('no', '需 ≥ 20 个案例，当前 %d' % d['cases'])),
                 'stages/03-研究设计.md §6.2'))
    M.append(_mk('双重差分 DID ✅', 'L3', ['data_types', 'units', 'periods', 'groups'],
                 lambda d: _check_did(d), 'scripts/fallback/did_template.py'))
    M.append(_mk('过程挖掘 ✅', 'L3', ['data_types', 'cases'],
                 lambda d: _check_pm(d), 'scripts/fallback/process_mining_template.py'))
    M.append(_mk('BERTopic 文本主题挖掘 ✅', 'L3', ['data_types', 'texts'],
                 lambda d: _check_bertopic(d), 'scripts/fallback/bertopic_template.py'))
    M.append(_mk('随机森林 / XGBoost（特征重要性）', 'L3', ['rows'],
                 lambda d: ('na', '未提供样本量') if d['rows'] is None else (
                     ('ok', '样本 %d，可做特征重要性排序（须交叉验证）' % d['rows']) if d['rows'] >= 200
                     else ('no', '样本 < 200 时特征重要性顺序极不稳定')),
                 'stages/03-研究设计.md §6.1'))
    M.append(_mk('LSTM / Transformer（序列预测）', 'L3', ['periods'],
                 lambda d: ('na', '未提供时间点数') if d['periods'] is None else (
                     ('ok', '%d 个时间点，可尝试深度模型' % d['periods']) if d['periods'] >= 100
                     else ('no', '需 ≥ 100 个时间点；当前建议改用 ARIMA / 指数平滑')),
                 'stages/03-研究设计.md §6.1'))
    M.append(_mk('知识图谱', 'L3', ['texts'],
                 lambda d: ('na', '未提供文本量') if d['texts'] is None else (
                     ('ok', '文本 %d 条，可抽取实体-关系三元组（须人工校验）' % d['texts']) if d['texts'] >= 100
                     else ('weak', '文本 %d 条偏少，三元组覆盖度可能不足' % d['texts'])),
                 'stages/03-研究设计.md §6.5'))
    M.append(_mk('情感分析', 'L2', ['texts'],
                 lambda d: ('na', '未提供文本量') if d['texts'] is None else (
                     ('ok', '文本 %d 条，可做情感打分（须人工标注 ≥200 条校验）' % d['texts']) if d['texts'] >= 200
                     else ('weak', '文本 %d 条偏少；专业语料上通用词典准确率低' % d['texts'])),
                 'stages/03-研究设计.md §6.5'))
    return M


def _check_fsqca(d):
    if d['cases'] is None:
        return 'na', '未提供案例数（fsQCA 要的是"案例"，不是问卷份数）'
    if d['conditions'] is None:
        return 'weak', '未提供条件变量个数；fsQCA 需 3–6 个条件 + 1 个结果变量'
    n, k = d['cases'], d['conditions']
    if not (3 <= k <= 6):
        return 'no', '条件变量需 3–6 个，当前 %d 个（>6 时真值表规模已不适用）' % k
    if n < 20:
        return 'no', '案例 %d < 20，一致性与覆盖度不稳，只能作探索性演示' % n
    if n > 80:
        return 'weak', '案例 %d > 80，超出常见适用范围，建议先聚类或分样本' % n
    return 'ok', '%d 个案例 × %d 个条件，落在 20–80 案例的适用区间' % (n, k)


def _check_did(d):
    if not d['data_types']:
        return 'na', '未声明数据类型；DID 只适用于面板数据'
    if 'panel' not in d['data_types']:
        return 'no', 'DID 需要面板数据（同一对象多期观测），当前声明的数据类型不含 panel'
    if d['units'] is None or d['periods'] is None:
        return 'na', '未提供对象数或期数，无法判断'
    if d['periods'] < 3:
        return 'no', '期数 %d 太少，无法做事件研究（平行趋势无法检验）' % d['periods']
    if d['groups'] is None:
        return 'na', '未提供组数（--groups）；DID 必须有处理组与对照组，请确认是否两组都有数据'
    if d['groups'] < 2:
        return 'no', '缺对照组：DID 必须有处理组与对照组（当前组数 %d）' % d['groups']
    if d['units'] < 6:
        return 'weak', '对象仅 %d 个，DiD 标准误基本不可信（建议 ≥ 6，最好 ≥ 10）' % d['units']
    return 'ok', '%d 个对象 × %d 期，含处理组与对照组，可做 DiD + 平行趋势检验' % (d['units'], d['periods'])


def _check_pm(d):
    if not d['data_types'] or 'eventlog' not in d['data_types']:
        return 'na', '未声明有事件日志；过程挖掘需要「case_id + 活动 + 时间戳」三列的日志'
    if d['cases'] is None:
        return 'na', '未提供案例数（工单/流程实例数）'
    if d['cases'] < 30:
        return 'no', '案例 %d < 30，变体分布不稳定；只能作初步观察' % d['cases']
    return 'ok', '%d 个流程实例，可做变体/DFG/瓶颈/重工分析' % d['cases']


def _check_bertopic(d):
    if not d['data_types'] or 'text' not in d['data_types']:
        if d['texts'] is not None:
            return ('na', '已给 --texts %d，但 --data-type 未声明 text —— 请补上 text 再核验'
                          '（例：--data-type text，或与其他类型并列 --data-type likert,text）'
                          % d['texts'])
        return ('na', '未声明有文本数据；主题挖掘需要原始文本（工单/需求/访谈转录）；'
                      '声明方式：--data-type text')
    if d['texts'] is None:
        return 'na', '未提供文本条数'
    if d['texts'] < 200:
        return 'no', '文本 %d 条 < 200，主题划分不稳；建议改用词频 + 人工编码' % d['texts']
    if d['texts'] < 500:
        return 'weak', '文本 %d 条未达常用门槛 500 条，结论需标注「探索性」' % d['texts']
    return 'ok', '文本 %d 条，满足主题挖掘的常用门槛' % d['texts']


# ---------------------------------------------------------------- 主流程

STATUS_ORDER = {'ok': 0, 'weak': 1, 'no': 2, 'na': 3}
STATUS_LABEL = {'ok': '✅ 可支撑', 'weak': '⚠️ 勉强', 'no': '✗ 不建议', 'na': '— 缺数据'}


def main(argv=None):
    ap = ArgumentParser(description='研究方法适用性自查（按数据规模与类型筛方法，纯标准库）')
    ap.add_argument('--rows', type=int, default=None, help='样本行数（问卷份数/记录条数/观测数）')
    ap.add_argument('--cases', type=int, default=None, help='案例数（项目数/工单数，用于 fsQCA、过程挖掘）')
    ap.add_argument('--texts', type=int, default=None, help='文本条数')
    ap.add_argument('--units', type=int, default=None, help='对象数（网点/门店/DMU/面板对象）')
    ap.add_argument('--periods', type=int, default=None, help='期数（时间点个数）')
    ap.add_argument('--groups', type=int, default=None, help='组数（处理组+对照组）')
    ap.add_argument('--indicators', type=int, default=None, help='指标个数（自变量/投入产出指标）')
    ap.add_argument('--conditions', type=int, default=None, help='fsQCA 条件变量个数')
    ap.add_argument('--experts', type=int, default=None, help='可参与专家人数')
    ap.add_argument('--nodes', type=int, default=None, help='网络节点数')
    ap.add_argument('--steps', type=int, default=None, help='流程步骤数')
    ap.add_argument('--has-causal', action='store_true', help='有明确因果回路依据（文献/访谈）')
    ap.add_argument('--data-type', default=None,
                    help='数据类型，多选逗号分隔：likert,ratio,text,eventlog,panel,qualitative')
    ap.add_argument('--want', default=None, help='只核验指定方法（逗号分隔，模糊匹配）')
    ap.add_argument('--output', default=None, help='报告输出路径（.md）')
    args = ap.parse_args(argv)

    provided = any([args.rows, args.cases, args.texts, args.units, args.periods, args.groups,
                    args.indicators, args.conditions, args.experts, args.nodes, args.steps,
                    args.data_type, args.has_causal])
    if not provided:
        print(__doc__)
        print('（未提供任何数据规模参数；上面是完整用法说明。可先只填 --rows 试跑。）')
        return 2

    # v2.1.1：--data-type 枚举自校验 —— 此前裸字符串静默接受任何取值
    # （传 cross_section 也不报错，用户以为声明生效了）。
    VALID_DT = ('eventlog', 'likert', 'panel', 'qualitative', 'ratio', 'text')
    dts = set()
    if args.data_type:
        _bad = []
        for t in args.data_type.split(','):
            t = t.strip().lower()
            if not t:
                continue
            if t in VALID_DT:
                dts.add(t)
            else:
                _bad.append(t)
        if _bad:
            print('[ERROR] --data-type 含未知取值：%s' % ', '.join(sorted(set(_bad))))
            print('        合法取值：%s（多选用逗号分隔，例：--data-type panel,ratio 或 --data-type text）'
                  % ','.join(VALID_DT))
            return 2
    if (args.periods or 0) >= 3 and (args.units or 0) >= 4 and 'panel' not in dts:
        dts.add('panel')

    d = {'rows': args.rows, 'cases': args.cases, 'texts': args.texts, 'units': args.units,
         'periods': args.periods, 'groups': args.groups, 'indicators': args.indicators,
         'conditions': args.conditions, 'experts': args.experts, 'nodes': args.nodes,
         'steps': args.steps, 'has_causal': args.has_causal, 'data_types': dts}

    reg = registry()
    if args.want:
        keys = [k.strip() for k in args.want.split(',') if k.strip()]
        picked = []
        for k in keys:
            hit = [m for m in reg if k.lower() in m['name'].lower()]
            if not hit:
                print('未找到方法：%s（可用方法见 --help 或本脚本内登记表）' % k, file=sys.stderr)
                return 2
            picked.extend(hit)
        seen, uniq = set(), []
        for m in picked:
            if m['name'] not in seen:
                seen.add(m['name'])
                uniq.append(m)
        reg = uniq

    results = []
    for m in reg:
        st, note = m['fn'](d)
        results.append((m, st, note))

    order = {'ok': 0, 'weak': 1, 'no': 2, 'na': 3}
    results.sort(key=lambda z: (order[z[1]], z[0]['level'], z[0]['name']))

    n_ok = sum(1 for _, s, _ in results if s == 'ok')
    n_weak = sum(1 for _, s, _ in results if s == 'weak')
    n_no = sum(1 for _, s, _ in results if s == 'no')

    warn = []
    if n_ok < (1 if args.want else 3):
        warn.append(['可支撑方法不足', '按当前数据只有 %d 个方法「可支撑」。'
                     '一篇 MEM 论文通常至少需要"1 个主分析 + 1 个验证"两类方法，'
                     '建议先按卡01 兜底节补数据，或把选题往数据多的方向调整' % n_ok])
    if n_no:
        warn.append(['已知不可行方法', '有 %d 个方法按当前数据「不建议」——'
                     '如果你原本打算用其中某个，请现在改设计，不要等跑完数据才发现' % n_no])
    if not dts:
        warn.append(['数据类型', '未声明 --data-type。文本类/日志类/面板类方法的判定会全部落到'
                     '「缺数据」，容易误判；建议补上（如 `--data-type text,panel`）'])
    if n_ok >= 3 and not any(m['level'] == 'L3' and s == 'ok' for m, s, _ in results):
        warn.append(['方法分层', '可支撑的方法里**没有 L3 前沿方法**（全部为 L1/L2）。'
                     '本论文的方法创新点需改写到「指标构建 / 方法组合 / 应用场景」上，'
                     '不要写"引入新方法"——详见卡03 附录第六步方法分级'])

    L = []
    L.append('# 研究方法适用性自查报告')
    L.append('')
    L.append('## 一、你提供的数据规模')
    L.append('')
    L.append('| 参数 | 取值 |')
    L.append('|:--|:--|')
    L.append('| 样本行数 --rows | %s |' % (args.rows if args.rows is not None else '—'))
    L.append('| 案例数 --cases | %s |' % (args.cases if args.cases is not None else '—'))
    L.append('| 文本条数 --texts | %s |' % (args.texts if args.texts is not None else '—'))
    L.append('| 对象数 --units | %s |' % (args.units if args.units is not None else '—'))
    L.append('| 期数 --periods | %s |' % (args.periods if args.periods is not None else '—'))
    L.append('| 组数 --groups | %s |' % (args.groups if args.groups is not None else '—'))
    L.append('| 指标个数 --indicators | %s |' % (args.indicators if args.indicators is not None else '—'))
    L.append('| fsQCA 条件数 --conditions | %s |' % (args.conditions if args.conditions is not None else '—'))
    L.append('| 专家人数 --experts | %s |' % (args.experts if args.experts is not None else '—'))
    L.append('| 网络节点数 --nodes | %s |' % (args.nodes if args.nodes is not None else '—'))
    L.append('| 流程步骤数 --steps | %s |' % (args.steps if args.steps is not None else '—'))
    L.append('| 有因果回路依据 | %s |' % ('是' if args.has_causal else '否/未声明'))
    L.append('| 数据类型 | %s |' % ('、'.join(sorted(dts)) if dts else '未声明'))
    L.append('')
    L.append('> 汇总：可支撑 **%d** 个 / 勉强 %d 个 / 不建议 %d 个（共核验 %d 个方法）。'
             % (n_ok, n_weak, n_no, len(results)))
    L.append('')

    L.append('## 二、逐方法判定')
    L.append('')
    L.append('| 方法 | 分级 | 判定 | 依据（门槛 vs 你的数据） | 配套脚本 / 落点 |')
    L.append('|:--|:--:|:--|:--|:--|')
    for m, st, note in results:
        L.append('| %s | %s | %s | %s | `%s` |'
                 % (m['name'], m['level'], STATUS_LABEL[st], note, m['where']))
    L.append('')

    L.append('## 三、建议的下一步')
    L.append('')
    if n_ok:
        L.append('**可优先采用的方法**（按当前数据可直接开工）：')
        L.append('')
        for m, st, note in results:
            if st == 'ok':
                L.append('- **%s**（%s）：%s → 落点 `%s`' % (m['name'], m['level'], note, m['where']))
        L.append('')
    if n_weak:
        L.append('**勉强可用（先补数据或如实写进局限）**：')
        L.append('')
        for m, st, note in results:
            if st == 'weak':
                L.append('- %s（%s）：%s' % (m['name'], m['level'], note))
        L.append('')
    if n_no:
        L.append('**当前数据不建议做（改设计比改结论容易）**：')
        L.append('')
        for m, st, note in results:
            if st == 'no':
                L.append('- %s（%s）：%s' % (m['name'], m['level'], note))
        L.append('')
    na = [m for m, st, _ in results if st == 'na']
    if na:
        L.append('**缺数据（不是量不够，而是缺某类数据源）**：%s' % '、'.join(m['name'] for m in na))
        L.append('')

    L.append('---')
    L.append('')
    L.append('## 四、需注意项汇总')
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
    L.append('- [ ] 门槛值是学科惯例（如 SEM 需 ≥200、DEA 需 DMU ≥ 指标数 2–3 倍），不同学校/期刊口径可能不同，以你导师与目标期刊要求为准')
    L.append('- [ ] 「可支撑」只表示**数据量够**，不代表研究问题适合用这个方法——方法要与研究问题匹配（卡03 第一步）')
    L.append('- [ ] 数据质量（口径一致性、缺失率、时间戳完整性）比数据量更关键，请先跑 `assumption_checks.py`')
    L.append('- [ ] 最终方法组合属研究设计决策，须结合文献先例与导师意见，本报告不代替决策')
    L.append('')
    L.append('> 报告由 `method_fit_check.py` 生成（纯标准库）。'
             '门槛值对应 `stages/03-研究设计.md` 各方法表。')
    L.append('')

    text = '\n'.join(L)
    out = args.output
    if out is None:
        out = '方法适用性自查报告.md'
        if os.path.exists('SKILL.md') and os.path.isdir('scripts'):
            print('⚠️ 当前目录是技能包根目录：报告默认会写进技能包里。'
                  '建议先 cd 到你的论文项目目录再跑，或用 --output 指定路径。')
    with io.open(out, 'w', encoding='utf-8') as f:
        f.write(text)
    print('方法适用性自查报告已生成：%s' % out)
    print('可支撑 %d 个 / 勉强 %d 个 / 不建议 %d 个（共核验 %d 个）' % (n_ok, n_weak, n_no, len(results)))
    for item, msg in warn:
        print('  · [%s] %s' % (item, msg))
    return 1 if warn else 0


if __name__ == '__main__':
    sys.exit(main())
