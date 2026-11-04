#!/usr/bin/env python3
"""
CSV 数据脱敏脚本（通用版 / 跨平台）

说明：这是「数据脱敏方法论」的模板实现，而非作者专属脚本。
- 所有具体人名 / 公司名 / 项目名均不内置——由使用者通过 CLI 或配置文件传入自己项目的敏感词表。
- 路径通过命令行参数指定，不硬编码任何 Linux / Windows 绝对路径。
- 省份按"字号脱敏"处理为占位符（如需自定义，通过 --provinces-file 传入）。

用法（Windows / macOS / Linux 通用）：
    python desensitize_template.py \\
        --input  ./raw_data \\
        --output ./desensitized \\
        --names  ./敏感词表_人名.txt \\
        --terms  ./敏感词表_公司产品.txt \\
        [--provinces 省份映射.json]

敏感词文件格式（每行一个词，支持 # 注释）：
    --names：直接列出需要删除的姓名（每行一个）
    --terms：每行格式 「原词=替换词」，例：
            某科技公司=示例公司
            某云平台=某云服务
            某认证中心=某认证机构
    --provinces：JSON，格式 {"黑龙江省": "F省", ...}，缺省时用内置常见省份映射。
"""
import argparse
import csv
import json
import os
import re
import sys

# 仅当未单独传入省份映射时使用（纯通用地名，无具体业务信息）
DEFAULT_PROVINCE_MAP = {
    '北京市': 'B市', '上海市': 'S市', '天津市': 'T市', '重庆市': 'C市',
    '河北省': 'F省', '山西省': 'G省', '辽宁省': 'L省', '吉林省': 'J省',
    '黑龙江省': 'H省', '江苏省': 'J苏省', '浙江省': 'Z省', '安徽省': 'A省',
    '福建省': 'FJ省', '江西省': 'JX省', '山东省': 'S省', '河南省': 'H省',
    '湖北省': 'H北省', '湖南省': 'H南省', '广东省': 'G省', '海南省': 'HN省',
    '四川省': 'SC省', '贵州省': 'GZ省', '云南省': 'YN省', '陕西省': 'SX省',
    '甘肃省': 'GS省', '青海省': 'QH省', '台湾省': 'TW省', '内蒙古自治区': 'NM省',
    '广西壮族自治区': 'GX省', '西藏自治区': 'XZ省', '宁夏回族自治区': 'NX省',
    '新疆维吾尔自治区': 'XJ省',
}


def load_names(path):
    """读取人名文件（每行一个，支持 # 注释）"""
    names = []
    if not path or not os.path.exists(path):
        return names
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                names.append(line)
    return names


def load_terms(path):
    """读取「原词=替换词」映射文件"""
    terms = {}
    if not path or not os.path.exists(path):
        return terms
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' in line:
                key, repl = line.split('=', 1)
                terms[key.strip()] = repl.strip()
    return terms


def load_provinces(path):
    """读取省份映射 JSON；缺省用内置通用映射"""
    if path and os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return DEFAULT_PROVINCE_MAP


def apply_desensitization(text, names, terms, provinces, stats=None):
    """对单段文本做脱敏（统一 re.sub + re.escape，弃用裸 replace）
    stats: 可选 dict {'人名':{前置规则:命中数}, '词表':{...}, '省份':{...}}，用于输出规则匹配统计。
    """
    if not isinstance(text, str):
        return text

    # 0) 清除 HTML 标签、URL、IP
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'https?://[^\s]+', ' ', text)
    text = re.sub(r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}:?\d*', ' ', text)

    def safe_replace(t, key, repl, stats_key=None, stats_dict=None):
        def _rep(m):
            if stats_dict is not None:
                stats_dict[key] = stats_dict.get(key, 0) + 1
            return repl
        return re.sub(re.escape(key), _rep, t)

    # 1) 人名 → 删除（可改为占位符，见 terms 配置）
    name_stats = stats.setdefault('人名', {}) if stats is not None else None
    for name in names:
        text = safe_replace(text, name, '', stats_dict=name_stats)

    # 2) 公司/产品/项目名 —— 长 key 优先，避免短 key 提前吃掉长 key
    term_stats = stats.setdefault('词表', {}) if stats is not None else None
    sorted_terms = sorted(terms.items(), key=lambda x: -len(x[0]))
    for key, repl in sorted_terms:
        text = safe_replace(text, key, repl, stats_dict=term_stats)

    # 3) 省份/城市（可选，避免误伤"省名+机构名"时先替换长组合）
    prov_stats = stats.setdefault('省份', {}) if stats is not None else None
    for key, val in sorted(provinces.items(), key=lambda x: -len(x[0])):
        text = safe_replace(text, key, val, stats_dict=prov_stats)

    return text


def desensitize_file(input_path, output_dir, names, terms, provinces):
    """脱敏单个 CSV，输出到 output_dir 下同名文件
    返回 (out_path, stats)：stats 为该文件规则匹配统计；用于复核哪条规则命中了几处。
    """
    with open(input_path, 'r', encoding='utf-8-sig') as fin:  # 兼容带 BOM 的 Excel 导出
        reader = csv.reader(fin)
        rows = list(reader)

    new_rows = []
    stats = {'人名': {}, '词表': {}, '省份': {}}
    for row in rows:
        new_rows.append([apply_desensitization(cell, names, terms, provinces, stats) for cell in row])

    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, os.path.basename(input_path))
    with open(out_path, 'w', encoding='utf-8', newline='') as fout:
        writer = csv.writer(fout)
        writer.writerows(new_rows)

    print(f"  ✓ {os.path.basename(input_path)} -> {os.path.basename(out_path)}")
    _log_match_stats(os.path.basename(input_path), stats)
    return out_path, stats


def _log_match_stats(filename, stats):
    """按文件输出规则命中统计，便于用户复核哪条规则生效 / 是否与自定义词表冲突。"""
    active = {k: v for k, v in stats.items() if v}
    if not active:
        print(f"      （无命中）")
        return
    total = 0
    for cat in ('人名', '词表', '省份'):
        d = stats.get(cat, {})
        if not d:
            continue
        lines = ", ".join(f"{k}×{n}" for k, n in sorted(d.items(), key=lambda x: -x[1])[:8])
        print(f"      {cat}: {lines}")
        total += sum(d.values())
    print(f"      该文件合计替换 {total} 处")

    # 提示：自定义词表与内置省份可能存在认知混淆（如用户用 M省/S省 单字母占位符，恰与内置省份规则重叠）
    prov_hits = sum(stats.get('省份', {}).values())
    term_keys = list(stats.get('词表', {}).keys())
    if prov_hits and term_keys:
        print(f"      ⚠️ 本文件同时命中省份与自定义词表，建议人工抽查确认无混淆（尤其单字母占位符）")


def main(argv=None):
    parser = argparse.ArgumentParser(description='CSV 数据脱敏（通用版）')
    parser.add_argument('--input', required=True, help='输入 CSV 文件或目录')
    parser.add_argument('--output', required=True, help='输出目录')
    parser.add_argument('--names', default=None, help='人名清单文件（每行一个）')
    parser.add_argument('--terms', default=None, help='词表文件（原词=替换词）')
    parser.add_argument('--provinces', default=None, help='省份映射 JSON（可选）')
    args = parser.parse_args(argv)

    # v2.1.1：参数给了但文件读不到 → 报错退出。此前 load_* 静默返回空、
    # 打印「词表规则 0 条」后照跑，用户误以为已脱敏（实测踩过：Git Bash 进程替换
    # 路径 Windows Python 读不到，输出 0 条规则但退出码 0）。
    for _label, _p in (('人名清单 --names', args.names),
                       ('词表 --terms', args.terms),
                       ('省份映射 --provinces', args.provinces)):
        if _p and not os.path.exists(_p):
            print('❌ %s 指定的文件不存在：%s' % (_label, _p))
            return 1
    names = load_names(args.names)
    terms = load_terms(args.terms)
    provinces = load_provinces(args.provinces)
    if not names and not terms:
        print('❌ 没有任何脱敏规则：--names 与 --terms 至少提供一个且文件非空'
              '（否则输出与输入完全相同，等于没脱敏）')
        return 1

    print('=' * 60)
    print('CSV 数据脱敏（通用版）')
    print(f'  人名规则    : {len(names)} 条')
    print(f'  词表规则    : {len(terms)} 条')
    print(f'  省份规则    : {len(provinces)} 条')
    print('=' * 60)

    if os.path.isdir(args.input):
        csvs = [f for f in os.listdir(args.input) if f.lower().endswith('.csv')]
        if not csvs:
            print('  ⚠️ 输入目录未找到 CSV 文件')
            return 1
        for f in sorted(csvs):
            desensitize_file(os.path.join(args.input, f), args.output, names, terms, provinces)
    elif os.path.isfile(args.input):
        desensitize_file(args.input, args.output, names, terms, provinces)
    else:
        print(f'  ❌ 输入路径不存在: {args.input}')
        return 1

    print('=' * 60)
    print(f'✅ 脱敏完成！输出目录: {args.output}')
    print('=' * 60)


if __name__ == '__main__':
    sys.exit(main())
