#!/usr/bin/env python3
"""
改进前后对比验证模板（通用版 / 跨平台）

用途：验证"改进措施实施前后"关键指标是否改善（对应论文"改进方案验证闭环"章节）。
本脚本是方法论模板：不做任何业务数据/路径/项目名硬编码，全部由 CLI 指定。

典型场景（软件实施 / 项目管理类 MEM 论文）：
  基线期数据（改进前某区间）vs 改进期数据（改进实施后区间），对比 4 项 KPI：
    指标① 变更率        （越低越好）
    指标② 字段填写率     （越高越好，如"关闭原因/优先级"填写率）
    指标③ 状态活跃占比   （越低越好，可作过程质量代理）
    指标④ 验收及时率     （越高越好，来自跟踪表已完成/总量）

版本：v2.0（通用模板化）| 2026-08-06
"""
import csv
import json
import os
import sys
from collections import Counter
from datetime import datetime
from argparse import ArgumentParser

try:
    import openpyxl
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False


class MissingDependency(Exception):
    """缺少可选依赖。

    抛出后由调用方转成「友好提示 + 跳过该项」，不要让调用栈炸出去——
    缺依赖是环境问题，不是用户数据错，提示要指向 pip 而不是文件路径。
    """


def dep_hint(pkg, purpose, alternative=None):
    """全包统一的「缺少依赖」提示文案（各脚本保持同款格式，便于用户认出）。"""
    lines = [
        '[缺少依赖] %s' % pkg,
        '  用途：%s' % purpose,
        '  安装：pip install %s' % pkg,
        '  或  ：python scripts/install_deps.py --install    # 一次把常用依赖装齐',
    ]
    if alternative:
        lines.append('  替代：%s' % alternative)
    return '\n'.join(lines)


def load_csv_dir(dir_path, prefix=None):
    """读取目录下所有 CSV（可带文件名前缀过滤），返回 [{_project, **row}]"""
    if not os.path.isdir(dir_path):
        raise FileNotFoundError(f'目录不存在: {dir_path}（请检查 --baseline-dir / --after-dir 路径）')
    files = sorted(
        f for f in os.listdir(dir_path)
        if f.lower().endswith('.csv') and (prefix is None or f.startswith(prefix))
    )
    if not files:
        raise FileNotFoundError(f'目录下未找到 CSV 文件: {dir_path}（前缀 {prefix}）')
    records = []
    for f in files:
        proj = f[:-4] if f.lower().endswith('.csv') else f
        if prefix:
            proj = proj[len(prefix):]
        with open(os.path.join(dir_path, f), 'r', encoding='utf-8-sig') as fh:
            for row in csv.DictReader(fh):
                row['_project'] = proj
                records.append(row)
    return records


def compute_csv_metrics(records, status_field, reason_field, priority_field, date_field=None, date_range=None):
    """从 CSV 记录计算 变更率 / 填写率。返回 dict，含 total。"""
    total = 0
    changed = 0
    reason_filled = 0
    prio_filled = 0

    for row in records:
        # 可选日期过滤（如只看 2026-01-01~2026-06-30）
        if date_field and date_range:
            d = row.get(date_field, '')
            if d in ('', '0000-00-00', '\\N', 'null'):
                continue
            if not (date_range[0] <= d[:10] <= date_range[1]):
                continue
        total += 1
        status = str(row.get(status_field, '')).strip()
        if '变更' in status or '已变更' in status:
            changed += 1
        reason = str(row.get(reason_field, '')).strip()
        if reason and reason not in ('\\N', 'null'):
            reason_filled += 1
        prio = str(row.get(priority_field, '')).strip()
        if prio:
            prio_filled += 1

    return {
        'total': total,
        'changed': changed,
        'change_rate': changed / total * 100 if total else 0.0,
        'reason_filled': reason_filled,
        'reason_rate': reason_filled / total * 100 if total else 0.0,
        'prio_filled': prio_filled,
        'prio_rate': prio_filled / total * 100 if total else 0.0,
    }


def load_track_table(xlsx_path, status_field='需求状态'):
    """读取需求跟踪表，返回 (total, completed)。"""
    if not HAS_OPENPYXL:
        raise MissingDependency('openpyxl')
    wb = openpyxl.load_workbook(xlsx_path, read_only=True)
    total, completed = 0, 0
    for ws in wb.worksheets:
        it = ws.iter_rows(values_only=True)
        try:
            header = list(next(it))
        except StopIteration:
            continue
        if status_field not in (str(h) if h else '' for h in header):
            continue
        idx = next(i for i, h in enumerate(header) if h == status_field)
        for row in it:
            if not any(v is not None for v in row):
                continue
            total += 1
            if row[idx] and '已完成' in str(row[idx]):
                completed += 1
    wb.close()
    return total, completed


def main(argv=None):
    parser = ArgumentParser(description='改进前后对比验证模板（通用版）')
    parser.add_argument('--baseline-dir', required=True, help='基线期 CSV 目录')
    parser.add_argument('--after-dir', default=None, help='改进期 CSV 目录（若为空则只用基线）')
    parser.add_argument('--csv-prefix', default=None, help='CSV 文件名前缀过滤')
    parser.add_argument('--track-baseline', default=None, help='基线期需求跟踪表 xlsx（可选）')
    parser.add_argument('--track-after', default=None, help='改进期需求跟踪表 xlsx（可选）')
    parser.add_argument('--status-field', default='当前状态', help='状态字段名')
    parser.add_argument('--reason-field', default='关闭原因', help='填写率字段名（如关闭原因）')
    parser.add_argument('--priority-field', default='优先级', help='优先级字段名')
    parser.add_argument('--date-field', default=None, help='日期字段名（如创建日期），配合 --date-range 过滤')
    parser.add_argument('--date-range', default=None, help='日期范围，如 2026-01-01,2026-06-30')
    parser.add_argument('--output', default='outputs/analysis', help='输出目录')
    parser.add_argument('--targets', default=None, help='指标目标（JSON），如 {"change_rate":15,"reason_rate":80}')
    args = parser.parse_args(argv)

    # 目标（默认方法论参考值，非硬性）
    targets = {'change_rate': 15, 'reason_rate': 80, 'prio_rate': 80, 'verify_rate': 85}
    if args.targets and os.path.exists(args.targets):
        with open(args.targets, 'r', encoding='utf-8') as f:
            targets.update(json.load(f))

    date_range = None
    if args.date_range:
        a, b = args.date_range.split(',')
        date_range = (a.strip(), b.strip())

    print('=' * 60)
    print('改进前后对比验证分析')
    print('=' * 60)

    # 基线期
    print(f'\n[1] 加载基线期数据: {args.baseline_dir}')
    baseline = load_csv_dir(args.baseline_dir, args.csv_prefix)
    b = compute_csv_metrics(baseline, args.status_field, args.reason_field,
                            args.priority_field, args.date_field, date_range)
    print(f'  基线期需求总数: {b["total"]}')
    if b['total'] == 0:
        print('  ❌ 基线期 0 条记录——请检查路径/前缀/日期过滤，防止"静默算出 0%"')
        return 1
    print(f'  变更率: {b["change_rate"]:.2f}%  |  理由填写率: {b["reason_rate"]:.2f}%  |  优先级填写率: {b["prio_rate"]:.2f}%')

    # 改进期
    if args.after_dir:
        print(f'\n[2] 加载改进期数据: {args.after_dir}')
        after = load_csv_dir(args.after_dir, args.csv_prefix)
        a = compute_csv_metrics(after, args.status_field, args.reason_field,
                                args.priority_field, args.date_field, date_range)
        print(f'  改进期需求总数: {a["total"]}')
        if a['total'] == 0:
            print('  ❌ 改进期 0 条记录——请检查路径/前缀/日期过滤')
            return 1
        print(f'  变更率: {a["change_rate"]:.2f}%  |  理由填写率: {a["reason_rate"]:.2f}%  |  优先级填写率: {a["prio_rate"]:.2f}%')
    else:
        a = None

    # 验收及时率（跟踪表）
    track = {}
    if args.track_baseline:
        try:
            t, c = load_track_table(args.track_baseline)
            track['baseline'] = {'total': t, 'completed': c, 'rate': c / t * 100 if t else 0.0}
        except MissingDependency:
            print('  ⚠️ 基线期验收及时率【跳过】——读取 xlsx 需要 openpyxl')
            print(dep_hint('openpyxl', '读取 .xlsx 需求跟踪表，计算验收及时率'))
            track['baseline'] = {'total': 0, 'completed': 0, 'rate': 0.0}
        except Exception as e:
            print(f'  ⚠️ 基线期跟踪表读取失败: {e}')
            track['baseline'] = {'total': 0, 'completed': 0, 'rate': 0.0}
    if args.track_after:
        try:
            t, c = load_track_table(args.track_after)
            track['after'] = {'total': t, 'completed': c, 'rate': c / t * 100 if t else 0.0}
        except MissingDependency:
            print('  ⚠️ 改进期验收及时率【跳过】——读取 xlsx 需要 openpyxl')
            print(dep_hint('openpyxl', '读取 .xlsx 需求跟踪表，计算验收及时率'))
            track['after'] = {'total': 0, 'completed': 0, 'rate': 0.0}
        except Exception as e:
            print(f'  ⚠️ 改进期跟踪表读取失败: {e}')
            track['after'] = {'total': 0, 'completed': 0, 'rate': 0.0}

    # ===== 汇总结果 =====
    def row(name, bl, al, target, lower_better):
        if bl is None:
            return None
        change = (al - bl) if al is not None else None
        direction = ('下降' if change < 0 else '上升') if change is not None else '未知'
        ok = None
        if al is not None and target is not None:
            ok = (al <= target) if lower_better else (al >= target)
        return {'指标': name, '基线': bl, '改进': al, '变化': change, '方向': direction,
                '目标': target, '达标': ok, '越低越好': lower_better}

    results = [
        row('需求变更率', b['change_rate'], a['change_rate'] if a else None, targets['change_rate'], True),
        row('字段填写率（理由）', b['reason_rate'], a['reason_rate'] if a else None, targets['reason_rate'], False),
        row('优先级填写率', b['prio_rate'], a['prio_rate'] if a else None, targets['prio_rate'], False),
    ]
    if track.get('baseline') and track.get('after'):
        results.append(row('验收及时率', track['baseline']['rate'], track['after']['rate'], targets['verify_rate'], False))

    print('\n' + '=' * 60)
    print('改进前后对比结果')
    print('=' * 60)
    for r in results:
        if not r:
            continue
        alc, blc = r['改进'], r['基线']
        mark = '✅ 达标' if r['达标'] is True else ('❌ 未达标' if r['达标'] is False else '—')
        change_txt = f"{r['变化']:+.2f}pp({r['方向']})" if r['变化'] is not None else '—'
        # 只提供基线期（未给 --after-dir）时改进列全为 None —— 不能直接格式化，否则 TypeError 崩栈
        alc_txt = f"{alc:.2f}%" if alc is not None else '未提供'
        # 目标方向必须跟着指标走：越低越好的写「≤」，越高越好的写「≥」。
        # 原先一律打印「≤」，会出现「目标≤80%、实测 75.24%、却判 ❌」这种自相矛盾的行。
        tgt_sym = '≤' if r.get('越低越好') else '≥'
        print(f"  {r['指标']}: 基线 {r['基线']:.2f}% → 改进 {alc_txt}  {change_txt}  目标{tgt_sym}{r['目标']}% {mark}")

    # 输出
    os.makedirs(args.output, exist_ok=True)
    ts = datetime.now().strftime('%Y%m%d_%H%M')
    out_json = os.path.join(args.output, f'before_after_{ts}.json')
    out_md = os.path.join(args.output, f'before_after_{ts}.md')
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    with open(out_md, 'w', encoding='utf-8') as f:
        f.write('# 改进前后对比验证结果\n\n')
        f.write(f'> 生成时间：{ts}  |  基线：{args.baseline_dir}  |  改进：{args.after_dir or "未提供"}\n\n')
        f.write('| 指标 | 基线 | 改进 | 变化 | 目标 | 达标 |\n')
        f.write('|:----|-----:|-----:|-----:|:----:|:----:|\n')
        for r in results:
            if not r:
                continue
            mark = '✅' if r['达标'] is True else ('❌' if r['达标'] is False else '—')
            alc_md = f"{r['改进']:.2f}%" if r['改进'] is not None else '未提供'
            chg_md = f"{r['变化']:+.2f}pp" if r['变化'] is not None else '—'
            tgt_sym = '≤' if r.get('越低越好') else '≥'
            f.write(f"| {r['指标']} | {r['基线']:.2f}% | {alc_md} | {chg_md} | {tgt_sym}{r['目标']}% | {mark} |\n")
    print(f'\n✅ 输出: {out_json}')
    print(f'✅ 输出: {out_md}')
    return 0


if __name__ == '__main__':
    sys.exit(main())