#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 05（数据计算）配套脚本：过程挖掘（Process Mining）——从事件日志还原真实流程。

对应卡05「新方法专用流程 · 过程挖掘」。
纯 Python 标准库，不依赖 pm4py / pandas。

从系统导出的**事件日志**（禅道/JIRA/工单系统/审批流/运维平台）还原四件事：
    ① 流程概览：案例数、活动数、事件数、案例时长的分布
    ② 变体分析：真实走出来的路径有几种、各占多少（论文里最出彩的一张表）
    ③ 直接跟随图（DFG）：A→B 的转移频次，找主干路径与非标分支
    ④ 瓶颈与重工：每个活动的平均停留时长、平均等待时长、案例内重复次数

为什么值得用（比「访谈+主观描述流程」强在哪）：
    访谈得到的流程是「制度上应该怎么走」，日志还原的是「实际怎么走」——
    中间的差距本身就是最有价值的发现，也正好对应「问题诊断」章节。

门槛与失效条件（卡03 §6 表）：需**带时间戳的事件日志**（case_id + activity + timestamp）；
案例数建议 ≥ 30；时间戳精度需到天以内，否则停留时长全是误差。

数据格式：CSV（一行一个事件）
    case_id,activity,timestamp
    P001,提交需求,2025-01-06 09:12:00
    P001,评审,2025-01-08 14:30:00
    ...

用法：
    python process_mining_template.py 日志.csv --case case_id --activity activity --time timestamp
    python process_mining_template.py 日志.csv --case 工单号 --activity 环节 --time 时间 \
        --top-variants 10 --output 流程分析.md

退出码：0 = 无高优先级提示；1 = 有需注意项；2 = 运行错误
"""
import sys
import os
import io
import csv
import math
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import datetime

TIME_FORMATS = [
    '%Y-%m-%d %H:%M:%S', '%Y/%m/%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y/%m/%d %H:%M',
    '%Y-%m-%d', '%Y/%m/%d', '%Y%m%d%H%M%S', '%Y%m%d',
    '%d/%m/%Y %H:%M:%S', '%m/%d/%Y %H:%M:%S',
]


def parse_time(s):
    s = (s or '').strip()
    if not s:
        return None
    s2 = s.replace('T', ' ').split('+')[0].split('Z')[0].strip()
    for f in TIME_FORMATS:
        try:
            return datetime.strptime(s2, f)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s2)
    except Exception:
        return None


def hdur(sec):
    if sec != sec:
        return 'n/a'
    if sec < 60:
        return '%.0f 秒' % sec
    if sec < 3600:
        return '%.1f 分钟' % (sec / 60)
    if sec < 86400:
        return '%.1f 小时' % (sec / 3600)
    return '%.1f 天' % (sec / 86400)


def q(vals, p):
    if not vals:
        return float('nan')
    s = sorted(vals)
    if len(s) == 1:
        return s[0]
    pos = p * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] * (1 - (pos - lo)) + s[hi] * (pos - lo)


def main(argv=None):
    ap = ArgumentParser(description='过程挖掘：事件日志 → 变体 / DFG / 瓶颈 / 重工（纯标准库）')
    ap.add_argument('input', help='事件日志 CSV')
    ap.add_argument('--case', required=True, help='案例标识列名（工单号/项目号/流程实例）')
    ap.add_argument('--activity', required=True, help='活动/环节列名')
    ap.add_argument('--time', required=True, help='时间戳列名')
    ap.add_argument('--top-variants', type=int, default=10, help='输出前 N 个变体（默认 10）')
    ap.add_argument('--top-edges', type=int, default=15, help='输出前 N 条直接跟随关系（默认 15）')
    ap.add_argument('--output', default=None, help='报告输出路径（.md）')
    args = ap.parse_args(argv)

    if not os.path.isfile(args.input):
        print('文件不存在：%s' % args.input, file=sys.stderr)
        return 2
    with io.open(args.input, 'r', encoding='utf-8-sig', newline='') as f:
        rd = csv.DictReader(f)
        fields = [h.strip() for h in (rd.fieldnames or [])]
        rows = [r for r in rd if any((v or '').strip() for v in r.values())]
    missing = [c for c in (args.case, args.activity, args.time) if c not in fields]
    if missing:
        print('列不存在：%s\n可用列：%s' % (', '.join(missing), ', '.join(fields)), file=sys.stderr)
        return 2

    warn = []
    events = defaultdict(list)
    bad_time = 0
    bad_id = 0
    for r in rows:
        cid = (r.get(args.case) or '').strip()
        act = (r.get(args.activity) or '').strip()
        ts = parse_time(r.get(args.time))
        if not cid or not act:
            bad_id += 1
            continue
        if ts is None:
            bad_time += 1
            continue
        events[cid].append((ts, act))
    if bad_time:
        warn.append(['时间戳', '有 %d 行时间戳无法解析（已剔除）。'
                     '请确认导出格式，否则「停留时长」会系统性偏大或偏小' % bad_time])
    if bad_id:
        warn.append(['字段缺失', '有 %d 行案例号或活动名为空（已剔除）' % bad_id])
    if not events:
        print('没有可用事件（检查列名与时间格式）', file=sys.stderr)
        return 2

    for cid in events:
        events[cid].sort(key=lambda z: z[0])

    n_cases = len(events)
    n_events = sum(len(v) for v in events.values())
    acts = Counter(a for v in events.values() for _, a in v)

    durations = []
    for cid, ev in events.items():
        if len(ev) >= 2:
            durations.append((ev[-1][0] - ev[0][0]).total_seconds())

    # 变体
    variants = Counter()
    variant_dur = defaultdict(list)
    for cid, ev in events.items():
        seq = tuple(a for _, a in ev)
        variants[seq] += 1
        if len(ev) >= 2:
            variant_dur[seq].append((ev[-1][0] - ev[0][0]).total_seconds())

    # DFG + 活动停留 / 等待
    dfg = Counter()
    dwell = defaultdict(list)   # 活动停留时长（本活动到下一事件）
    wait = defaultdict(list)    # 活动等待时长（上一事件到本活动）
    repeats = Counter()
    for cid, ev in events.items():
        seq = [a for _, a in ev]
        for i in range(len(seq) - 1):
            dfg[(seq[i], seq[i + 1])] += 1
            dwell[seq[i]].append((ev[i + 1][0] - ev[i][0]).total_seconds())
            wait[seq[i + 1]].append((ev[i + 1][0] - ev[i][0]).total_seconds())
        c = Counter(seq)
        for a, k in c.items():
            if k > 1:
                repeats[a] += k

    if n_cases < 30:
        warn.append(['案例数', '案例数 %d < 30，变体分布在统计上不稳定；'
                     '结论请写成「初步观察」而非「流程规律」' % n_cases])
    top1 = variants.most_common(1)[0]
    share1 = top1[1] / n_cases
    if share1 < 0.5:
        warn.append(['流程标准化', '最常见变体仅占 %.1f%%（低于 50%%），'
                     '说明流程走法高度不统一——这本身是可写的发现，'
                     '但不要写成「流程基本统一」' % (share1 * 100)])
    if any(v == 1 for v in variants.values()):
        uniq = sum(1 for v in variants.values() if v == 1)
        warn.append(['长尾变体', '有 %d 种变体只出现 1 次（合计 %.1f%% 的案例）。'
                     '这类「一事一议」路径多，通常对应例外审批或人工干预，值得单独讨论'
                     % (uniq, uniq / n_cases * 100)])

    L = []
    L.append('# 过程挖掘报告（事件日志还原真实流程）')
    L.append('')
    L.append('- 数据文件：`%s`' % os.path.basename(args.input))
    L.append('- 案例标识：%s；活动：%s；时间戳：%s' % (args.case, args.activity, args.time))
    L.append('- 案例数 %d；事件数 %d；活动种类 %d；变体数 %d'
             % (n_cases, n_events, len(acts), len(variants)))
    L.append('- 案例时长：中位数 %s；均值 %s；P90 %s'
             % (hdur(q(durations, 0.5)), hdur(sum(durations) / len(durations) if durations else float('nan')),
                hdur(q(durations, 0.9))))
    L.append('')

    L.append('## 一、活动频次与占比')
    L.append('')
    L.append('| 活动 | 事件数 | 占全部事件的比 | 出现在多少案例中 | 案例覆盖率 |')
    L.append('|:--|--:|--:|--:|--:|')
    act_case = Counter()
    for cid, ev in events.items():
        for a in set(a for _, a in ev):
            act_case[a] += 1
    for a, c in acts.most_common():
        L.append('| %s | %d | %.1f%% | %d | %.1f%% |'
                 % (a, c, c / n_events * 100, act_case[a], act_case[a] / n_cases * 100))
    L.append('')

    L.append('## 二、流程变体（真实走法）')
    L.append('')
    L.append('| # | 变体路径 | 案例数 | 占比 | 中位时长 |')
    L.append('|--:|:--|--:|--:|--:|')
    for i, (seq, c) in enumerate(variants.most_common(args.top_variants), 1):
        path = ' → '.join(seq[:12]) + (' → …' if len(seq) > 12 else '')
        L.append('| %d | %s | %d | %.1f%% | %s |'
                 % (i, path, c, c / n_cases * 100, hdur(q(variant_dur.get(seq, []), 0.5))))
    L.append('')
    L.append('> 「制度上的流程」是访谈得到的那条；上表是「实际走出来的路径」。'
             '两者的差距（额外回退、跳过评审、一事一议）就是诊断章节最有价值的材料。')
    L.append('')

    L.append('## 三、直接跟随关系（DFG，主干路径 vs 非标分支）')
    L.append('')
    L.append('| 源活动 | 目标活动 | 频次 | 占源活动流出比 |')
    L.append('|:--|:--|--:|--:|')
    out_tot = Counter()
    for (a, b), c in dfg.items():
        out_tot[a] += c
    for (a, b), c in dfg.most_common(args.top_edges):
        L.append('| %s | %s | %d | %.1f%% |' % (a, b, c, c / out_tot[a] * 100))
    L.append('')
    L.append('> 占比低的箭头＝非标分支。若「回退类」箭头的占比不低，'
             '说明存在系统性返工，而不是偶发失误。')
    L.append('')

    L.append('## 四、瓶颈与重工')
    L.append('')
    L.append('| 活动 | 停留中位数 | 停留 P90 | 平均等待 | 重工次数 | 重工率 |')
    L.append('|:--|--:|--:|--:|--:|--:|')
    for a in [x for x, _ in acts.most_common()]:
        dw = dwell.get(a, [])
        wt = wait.get(a, [])
        L.append('| %s | %s | %s | %s | %d | %.1f%% |'
                 % (a, hdur(q(dw, 0.5)), hdur(q(dw, 0.9)),
                    hdur(sum(wt) / len(wt) if wt else float('nan')),
                    repeats.get(a, 0), repeats.get(a, 0) / acts[a] * 100))
    L.append('')
    L.append('> 「停留」＝该活动发生后到下一个活动发生之间的时间（含人工等待）；'
             '「等待」＝上一个活动到本活动之间的时间。'
             '含有人工审批环节的流程，停留中位数大的活动通常就是排队点。')
    L.append('')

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
    L.append('- [ ] 日志是否完整：有没有线下动作根本没进系统（日志缺失会伪装成「流程跳过」）')
    L.append('- [ ] 时间戳口径：是「操作时间」还是「提交时间」？口径不一致会让停留时长失真')
    L.append('- [ ] 状态回退是「真实返工」还是「系统状态被人工回改」')
    L.append('- [ ] 异常变体的业务原因（例外审批？紧急放行？）需访谈确认')
    L.append('- [ ] 日志含客户/员工信息时，已按卡11 脱敏后再分析')
    L.append('')
    L.append('> 报告由 `process_mining_template.py` 生成（纯标准库）。'
             '需要更完整的过程发现（Petri 网、一致性检查 conforming checking）'
             '请用 `pm4py` 复核。规则对应 `stages/05-数据计算.md`。')
    L.append('')

    out = args.output or (os.path.splitext(args.input)[0] + '_流程分析.md')
    with io.open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L))
    print('过程挖掘报告已生成：%s' % out)
    print('案例 %d 个 / 事件 %d 条 / 变体 %d 种' % (n_cases, n_events, len(variants)))
    for item, msg in warn:
        print('  · [%s] %s' % (item, msg))
    return 1 if warn else 0


if __name__ == '__main__':
    sys.exit(main())
