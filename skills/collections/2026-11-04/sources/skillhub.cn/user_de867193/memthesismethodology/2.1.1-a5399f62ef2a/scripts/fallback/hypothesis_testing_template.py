#!/usr/bin/env python3
"""
数据预处理与描述性统计模板（通用版 / 跨平台）

用途：为"案例研究"正文的现状描述提供量化数据支撑（如 C3 症状表现章节）。
本脚本是方法论模板：不做任何具体业务数据/路径硬编码，由使用者通过 CLI 指定。

典型场景（软件实施 / 项目管理类 MEM 论文）：
  1. 需求/工单跟踪表（xlsx）→ 状态分布、类型分布、优先级分布、来源分布
  2. 项目台账/禅道导出 CSV → 按项目/状态统计

版本：v2.0（通用模板化）| 2026-08-06
"""
import csv
import json
import os
import sys
from collections import Counter, defaultdict
from argparse import ArgumentParser

# ---- 可选：openpyxl 用于读 xlsx（未装则提示，不阻断）----
try:
    import openpyxl
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False


# ============================================================
# 默认配置（均可在 CLI 覆盖；这里只放"方法论默认"，无具体业务数据）
# ============================================================
DEFAULT_OUTPUT_DIR = 'outputs/analysis'

# 需求跟踪表：按"需求类型"排除（默认排除内部技术/运维类，可按己调整）
EXCLUDE_REQ_TYPES = {'bug', '问题排查', '数据处理', '运维', '内部'}

# 标题/名称关键词排除（售前/内部/维保等，可按己调整）
EXCLUDE_KEYWORDS_IN_NAME = ['售前', '维保', '内部优化', '重构', '平台升级', '测试']

# 视为"内部产品项目"的关键词（默认空，由使用者通过 --exclude-projects 传入）
DEFAULT_EXCLUDE_PROJECTS = []


def load_excel_table(path):
    """读取需求/工单跟踪表 xlsx，返回 [{列:值}]"""
    if not HAS_OPENPYXL:
        print('  ⚠️ 读取 .xlsx 这一步【跳过】——需要 openpyxl')
        print('[缺少依赖] openpyxl')
        print('  用途：读取 .xlsx 需求 / 工单跟踪表')
        print('  安装：pip install openpyxl')
        print('  或  ：python scripts/install_deps.py --install    # 一次把常用依赖装齐')
        return []
    wb = openpyxl.load_workbook(path, read_only=True)
    records = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        it = ws.iter_rows(min_row=1, max_row=1)
        headers = [cell.value for cell in next(it, [])]
        headers = [str(h).strip() if h else f'col_{i}' for i, h in enumerate(headers)]
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not any(v is not None for v in row):
                continue
            rec = dict(zip(headers[:len(row)], row))
            rec['_sheet'] = sheet_name
            records.append(rec)
    wb.close()
    return records


def load_csvs(dir_path, prefix=None, suffix='.csv'):
    """读取目录下所有 CSV（可带文件名前缀过滤），返回 [{列:值, _project:文件名}]"""
    if not os.path.isdir(dir_path):
        print(f'  ⚠️ 目录不存在: {dir_path}')
        return []
    files = sorted(
        f for f in os.listdir(dir_path)
        if f.lower().endswith(suffix) and (prefix is None or f.startswith(prefix))
    )
    records = []
    for f in files:
        proj = f[:-len(suffix)] if suffix else f
        if prefix:
            proj = proj[len(prefix):]
        with open(os.path.join(dir_path, f), 'r', encoding='utf-8-sig') as fh:
            for row in csv.DictReader(fh):
                row['_project'] = proj
                records.append(row)
    return records


def filter_records(records, exclude_types, exclude_keywords, exclude_projects):
    """按 0.3 式筛选规则过滤记录"""
    filtered = []
    excluded = defaultdict(list)

    for r in records:
        req_type = str(r.get('需求类型', r.get('类型', ''))).strip()
        title = str(r.get('需求标题', r.get('标题', r.get('名称', '')))).strip()
        project = str(r.get('项目名称', r.get('项目', r.get('_project', '')))).strip()

        if req_type in exclude_types:
            excluded['类型排除'].append(r)
            continue
        if any(kw in title for kw in exclude_keywords):
            excluded['关键词排除'].append(r)
            continue
        if any(ip in project for ip in exclude_projects):
            excluded['项目排除'].append(r)
            continue
        filtered.append(r)

    return filtered, excluded


def stat_table(records, label=''):
    """对跟踪表做描述性统计并打印"""
    print('\n' + '=' * 60)
    print(f'{label} 描述性统计')
    print('=' * 60)
    if not records:
        print('  （无记录）')
        return

    total = len(records)

    status_field = next((k for k in ('需求状态', '状态', '当前状态') if any(k in r for r in records)), '需求状态')
    type_field = next((k for k in ('需求类型', '类型') if any(k in r for r in records)), '需求类型')
    product_field = next((k for k in ('产品类型', '性质') if any(k in r for r in records)), '产品类型')
    prio_field = next((k for k in ('优先级', '优先级别') if any(k in r for r in records)), '优先级')
    source_field = next((k for k in ('需求方', '需求来源', '来源') if any(k in r for r in records)), '需求方')

    # 状态分布
    print(f'\n状态分布（共{total}条）：')
    for k, v in Counter(str(r.get(status_field, '未标注')).strip() or '未标注' for r in records).most_common():
        print(f'  {k}: {v} ({v/total*100:.1f}%)')

    # 类型分布
    print(f'\n类型分布：')
    for k, v in Counter(str(r.get(type_field, '未标注')).strip() or '未标注' for r in records).most_common():
        print(f'  {k}: {v} ({v/total*100:.1f}%)')

    # 标准 vs 定制（产品类型）
    print(f'\n产品性质（标准/定制，若存在该列）：')
    for k, v in Counter(str(r.get(product_field, '')).strip() for r in records if str(r.get(product_field, '')).strip()).most_common():
        print(f'  {k}: {v}')

    # 优先级
    print(f'\n优先级分布：')
    for k, v in Counter(str(r.get(prio_field, '未标注')).strip() or '未标注' for r in records).most_common():
        print(f'  {k}: {v}')

    # 来源/需求方分布
    print(f'\n{source_field}分布（Top 15）：')
    for k, v in Counter(str(r.get(source_field, '未标注')).strip() or '未标注' for r in records).most_common(15):
        print(f'  {k}: {v} ({v/total*100:.1f}%)')

    # 项目级 Top
    print(f'\n项目级需求量 Top 20：')
    proj_counter = Counter(str(r.get('项目名称', r.get('项目', r.get('_project', '未知')))).strip()[:20] for r in records)
    for proj, cnt in proj_counter.most_common(20):
        print(f'  {proj}: {cnt}')


def stat_csv(records):
    """对禅道/台账 CSV 做按项目、状态统计"""
    print('\n' + '=' * 60)
    print('按项目 CSV 统计')
    print('=' * 60)
    if not records:
        print('  （无记录）')
        return

    total = len(records)
    status_field = next((k for k in ('当前状态', '状态') if any(k in r for r in records)), '当前状态')

    print(f'\n总记录数：{total}')
    print(f'\n状态分布：')
    for k, v in Counter(str(r.get(status_field, '未知')).strip() or '未知' for r in records).most_common():
        print(f'  {k}: {v}')

    print(f'\n各项目记录数：')
    for k, v in Counter(r['_project'] for r in records).most_common():
        print(f'  {k}: {v}')

    source_field = next((k for k in ('需求来源', '来源') if any(k in r for r in records)), '需求来源')
    if any(r.get(source_field) for r in records):
        print(f'\n{source_field}分布：')
        for k, v in Counter(str(r.get(source_field, '未知')).strip() or '未知' for r in records).most_common():
            print(f'  {k}: {v}')


def main(argv=None):
    parser = ArgumentParser(description='数据预处理与描述性统计模板（通用版）')
    parser.add_argument('--table', default=None, help='需求/工单跟踪表 xlsx 路径（可选）')
    parser.add_argument('--csv-dir', default=None, help='禅道/台账 CSV 目录（可选）')
    parser.add_argument('--csv-prefix', default=None, help='CSV 文件名前缀过滤，如"禅道-"')
    parser.add_argument('--output', default=DEFAULT_OUTPUT_DIR, help='输出 JSON 目录')
    parser.add_argument('--exclude-types', default=None, help='逗号分隔的排除类型，如 bug,问题排查')
    parser.add_argument('--exclude-keywords', default=None, help='逗号分隔的排除关键词')
    parser.add_argument('--exclude-projects', default=None, help='逗号分隔的内部项目关键词')
    args = parser.parse_args(argv)

    exclude_types = {x.strip() for x in (args.exclude_types or '').split(',') if x.strip()} or EXCLUDE_REQ_TYPES
    exclude_keywords = [x.strip() for x in (args.exclude_keywords or '').split(',') if x.strip()] or EXCLUDE_KEYWORDS_IN_NAME
    exclude_projects = [x.strip() for x in (args.exclude_projects or '').split(',') if x.strip()] or DEFAULT_EXCLUDE_PROJECTS

    if not args.table and not args.csv_dir:
        print('  ❌ 至少指定 --table 或 --csv-dir 之一')
        parser.print_help()
        return 1

    print('数据预处理与描述性统计')
    print('=' * 60)

    stats = {}
    # 1. 跟踪表
    if args.table:
        if not os.path.exists(args.table):
            print(f'  ❌ 找不到表: {args.table}')
            return 1
        records = load_excel_table(args.table)
        filtered, excluded = filter_records(records, exclude_types, exclude_keywords, exclude_projects)
        print(f'\n跟踪表原始 {len(records)} 条 → 筛选后 {len(filtered)} 条')
        for k, v in excluded.items():
            print(f'  排除[{k}]: {len(v)} 条')
        stat_table(filtered, '需求跟踪表')
        stats['tracking_table'] = {
            'raw': len(records),
            'after_filter': len(filtered),
            'excluded': {k: len(v) for k, v in excluded.items()},
        }

    # 2. 禅道/台账 CSV
    if args.csv_dir:
        csv_records = load_csvs(args.csv_dir, prefix=args.csv_prefix)
        print(f'\nCSV 总记录数：{len(csv_records)}')
        stat_csv(csv_records)
        stats['csv'] = {'total': len(csv_records)}

    # 3. 输出 JSON
    os.makedirs(args.output, exist_ok=True)
    out_path = os.path.join(args.output, 'descriptive_stats.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    print(f'\n统计结果已保存: {out_path}')


if __name__ == '__main__':
    sys.exit(main())
