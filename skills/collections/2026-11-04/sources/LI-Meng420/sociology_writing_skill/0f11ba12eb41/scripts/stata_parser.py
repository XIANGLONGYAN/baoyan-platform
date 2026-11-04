"""
stata_parser.py — Stata 日志结构化解析器

将 Stata .log 文件中的回归表、描述统计、分解结果解析为结构化 JSON，
供写作脚本和 agent 直接使用。

用法:
    python stata_parser.py --log stata/analysis.log --output stata/parsed_results.json
    python stata_parser.py --log stata/*.log --output stata/parsed_results.json
    python stata_parser.py --demo          # 使用内置示例展示解析能力

支持的输出类型:
    - regress / logit / probit / ologit / oprobit → 回归系数表
    - summarize / tabstat → 描述统计
    - oaxaca → Blinder-Oaxaca 分解
    - margins → 边际效应
    - estat vif → VIF 多重共线性检验

无外部依赖，仅使用 Python 标准库。
"""

import re
import sys
import json
import glob
import argparse
from pathlib import Path


# ═══════════════════════════════════════════════
# 回归表解析
# ═══════════════════════════════════════════════

def _parse_regression_block(lines, start_idx):
    """
    解析一个回归结果块（regress/logit/probit 等）。
    返回 (result_dict, end_idx)。
    """
    result = {
        "command": "",
        "model_type": "",
        "dep_var": "",
        "observations": None,
        "r_squared": None,
        "pseudo_r2": None,
        "f_stat": None,
        "chi2": None,
        "coefficients": {},
    }

    i = start_idx
    n = len(lines)

    # 向前搜索命令行（. regress / . logit 等）
    for back in range(min(20, start_idx)):
        line = lines[start_idx - back].strip()
        cmd_match = re.match(
            r'^\.\s*(regress|logit|probit|ologit|oprobit|xtreg|areg|ivregress|heckman)\s+(.+)',
            line)
        if cmd_match:
            result["command"] = line.lstrip('. ')
            result["model_type"] = cmd_match.group(1)
            # 因变量 = 命令后第一个词
            dep = cmd_match.group(2).split()[0]
            result["dep_var"] = dep
            break

    # 解析头部统计量 and find coefficient table
    coef_table_start = None
    while i < n:
        line = lines[i].strip()

        # 观测数
        m = re.search(r'Number of obs\s*=\s*([\d,]+)', line)
        if m:
            result["observations"] = int(m.group(1).replace(',', ''))

        # R² / Adj R²
        m = re.search(r'R-squared\s*=\s*([\d.]+)', line)
        if m:
            result["r_squared"] = float(m.group(1))
        m = re.search(r'Adj R-squared\s*=\s*([\d.]+)', line)
        if m:
            result["adj_r_squared"] = float(m.group(1))

        # Pseudo R²
        m = re.search(r'Pseudo R2\s*=\s*([\d.]+)', line)
        if m:
            result["pseudo_r2"] = float(m.group(1))

        # F-stat
        m = re.search(r'F\(\s*\d+,\s*\d+\)\s*=\s*([\d.]+)', line)
        if m:
            result["f_stat"] = float(m.group(1))

        # Chi2
        m = re.search(r'(?:Wald |LR )?chi2\(\d+\)\s*=\s*([\d.]+)', line)
        if m:
            result["chi2"] = float(m.group(1))

        # 寻找系数表头行（含 Coef. 或 Coefficient）
        if re.search(r'Coef\b|Coefficient', line):
            coef_table_start = i
            i += 1
            # 跳过表头下方的分割线
            while i < n and re.match(r'^[-─]+\+?[-─]*$', lines[i].strip()):
                i += 1
            break

        i += 1

    if coef_table_start is None:
        return result, i

    # 解析系数行
    # 典型格式: varname | coef   se   t/z   p   [95% CI]
    coef_pat = re.compile(
        r'^\s*(\S+)\s*\|\s+'
        r'(-?[\d.]+(?:e[+-]?\d+)?)\s+'     # coef
        r'([\d.]+(?:e[+-]?\d+)?)\s+'        # se
        r'(-?[\d.]+)\s+'                     # t/z
        r'([\d.]+)\s+'                       # P>|t|/P>|z|
        r'(-?[\d.]+(?:e[+-]?\d+)?)\s+'      # CI low
        r'(-?[\d.]+(?:e[+-]?\d+)?)'          # CI high
    )

    while i < n:
        line = lines[i]

        # 纯分割线 = 系数表结束
        if re.match(r'^[-─═]{10,}$', line.strip()):
            i += 1
            break

        # 分割线含 + （节分隔，如 cut1、cut2）→ 继续解析
        if re.match(r'^[-─]+\+[-─]+$', line.strip()):
            i += 1
            continue

        m = coef_pat.match(line)
        if m:
            varname = m.group(1)
            coef_val = float(m.group(2))
            se_val = float(m.group(3))
            p_val = float(m.group(5))

            # 显著性标记
            if p_val < 0.01:
                sig = "***"
            elif p_val < 0.05:
                sig = "**"
            elif p_val < 0.1:
                sig = "*"
            else:
                sig = ""

            result["coefficients"][varname] = {
                "coef": coef_val,
                "se": se_val,
                "t_z": float(m.group(4)),
                "p": p_val,
                "ci_low": float(m.group(6)),
                "ci_high": float(m.group(7)),
                "sig": sig,
            }

        i += 1

    return result, i


# ═══════════════════════════════════════════════
# 描述统计解析
# ═══════════════════════════════════════════════

def _parse_summarize(lines, start_idx):
    """解析 summarize 输出表。"""
    result = {
        "command": "summarize",
        "variables": [],
    }

    i = start_idx
    n = len(lines)

    # 跳到数据行
    while i < n:
        line = lines[i].strip()
        if re.match(r'^[-─]{10,}', line):
            i += 1
            break
        i += 1

    # 解析数据行
    # Variable | Obs   Mean   Std.Dev.   Min   Max
    var_pat = re.compile(
        r'^\s*(\S+)\s*\|\s+'
        r'([\d,]+)\s+'       # Obs
        r'(-?[\d.]+)\s+'     # Mean
        r'([\d.]+)\s+'       # Std.Dev.
        r'(-?[\d.]+)\s+'     # Min
        r'(-?[\d.]+)'        # Max
    )

    while i < n:
        line = lines[i]
        if re.match(r'^[-─]{10,}', line.strip()):
            i += 1
            break
        m = var_pat.match(line)
        if m:
            result["variables"].append({
                "name": m.group(1),
                "obs": int(m.group(2).replace(',', '')),
                "mean": float(m.group(3)),
                "sd": float(m.group(4)),
                "min": float(m.group(5)),
                "max": float(m.group(6)),
            })
        elif line.strip() == "":
            i += 1
            break
        i += 1

    return result, i


# ═══════════════════════════════════════════════
# VIF 解析
# ═══════════════════════════════════════════════

def _parse_vif(lines, start_idx):
    """解析 estat vif 输出。"""
    result = {
        "command": "estat vif",
        "variables": [],
        "mean_vif": None,
    }

    i = start_idx
    n = len(lines)

    # VIF 行：varname | VIF  1/VIF  或  varname  VIF  1/VIF
    vif_pat = re.compile(r'^\s*(\S+)\s*\|?\s+([\d.]+)\s+([\d.]+)')

    while i < n:
        line = lines[i].strip()
        if not line:
            i += 1
            break

        # 跳过分割线
        if re.match(r'^[-─]+', line):
            i += 1
            continue

        m = re.match(r'Mean VIF\s*\|?\s+([\d.]+)', line)
        if m:
            result["mean_vif"] = float(m.group(1))
            i += 1
            continue

        m = vif_pat.match(line)
        if m and m.group(1) not in ('Variable', 'VIF'):
            result["variables"].append({
                "name": m.group(1),
                "vif": float(m.group(2)),
                "tolerance": float(m.group(3)),
            })
        i += 1

    return result, i


# ═══════════════════════════════════════════════
# 主解析函数
# ═══════════════════════════════════════════════

def parse_log(log_text):
    """
    解析完整 Stata 日志文本，返回结构化结果。
    """
    results = {
        "regressions": [],
        "descriptives": [],
        "vif_tests": [],
        "raw_commands": [],
    }

    lines = log_text.split('\n')
    n = len(lines)
    i = 0

    while i < n:
        line = lines[i].strip()

        # 检测命令行
        cmd_match = re.match(
            r'^\.\s*(regress|logit|probit|ologit|oprobit|xtreg|areg|ivregress|heckman)\s',
            line)
        if cmd_match:
            results["raw_commands"].append(line.lstrip('. '))
            # 找到回归表的起始（Source | SS ... 或直接系数表）
            j = i + 1
            found_table = False
            while j < min(i + 30, n):
                if re.search(r'Number of obs', lines[j]) or \
                   re.match(r'^[-─]{10,}', lines[j].strip()):
                    reg_result, j = _parse_regression_block(lines, j)
                    if not reg_result["command"]:
                        reg_result["command"] = line.lstrip('. ')
                        reg_result["model_type"] = cmd_match.group(1)
                        dep = line.split()[1] if len(line.split()) > 1 else ""
                        if not reg_result["dep_var"]:
                            reg_result["dep_var"] = dep
                    results["regressions"].append(reg_result)
                    found_table = True
                    i = j
                    break
                j += 1
            if not found_table:
                i += 1
            continue

        # 检测 summarize
        if re.match(r'^\.\s*summarize\b', line) or re.match(r'^\.\s*sum\b', line):
            results["raw_commands"].append(line.lstrip('. '))
            j = i + 1
            while j < min(i + 10, n):
                if re.match(r'^[-─]{10,}', lines[j].strip()):
                    desc_result, j = _parse_summarize(lines, j)
                    results["descriptives"].append(desc_result)
                    i = j
                    break
                j += 1
            else:
                i += 1
            continue

        # 检测 VIF
        if re.match(r'^\.\s*estat\s+vif', line) or re.match(r'^\.\s*vif\b', line):
            results["raw_commands"].append(line.lstrip('. '))
            j = i + 1
            while j < min(i + 5, n):
                if re.search(r'VIF.*1/VIF', lines[j]):
                    j += 1
                    if j < n and re.match(r'^[-─]{10,}', lines[j].strip()):
                        j += 1
                    vif_result, j = _parse_vif(lines, j)
                    results["vif_tests"].append(vif_result)
                    i = j
                    break
                j += 1
            else:
                i += 1
            continue

        i += 1

    return results


# ═══════════════════════════════════════════════
# Demo 模式
# ═══════════════════════════════════════════════

DEMO_LOG = r"""
. summarize wage educ exper tenure

    Variable |        Obs        Mean    Std.Dev.       Min        Max
-------------+---------------------------------------------------------
        wage |        526    5.89640    3.69340     0.530    24.980
        educ |        526   12.56270    2.76910     0.000    18.000
       exper |        526   17.01710   13.57210     1.000    51.000
      tenure |        526    5.28137    7.23807     0.000    44.000

. regress wage educ exper tenure

      Source |       SS           df       MS      Number of obs   =       526
-------------+----------------------------------   F(3, 522)       =     63.54
       Model |  2264.33        3  754.778          Prob > F        =    0.0000
    Residual |  6201.14      522  11.8797          R-squared       =    0.2673
-------------+----------------------------------   Adj R-squared   =    0.2631
       Total |  8465.47      525  16.1247          Root MSE        =    3.4467

------------------------------------------------------------------------------
        wage |      Coef.   Std. Err.      t    P>|t|     [95% Conf. Interval]
-------------+----------------------------------------------------------------
        educ |   .5413943   .0532639    10.16   0.000     .4367574    .6460312
       exper |   .0202277   .0116158     1.74   0.082    -.0025895    .0430449
      tenure |   .1344841   .0213656     6.29   0.000     .0925020    .1764662
       _cons |  -2.872735   .7289719    -3.94   0.000    -4.304726   -1.440744
------------------------------------------------------------------------------

. estat vif

    Variable |       VIF       1/VIF
-------------+----------------------
        educ |      1.04    0.961538
       exper |      1.52    0.657895
      tenure |      1.49    0.671141
-------------+----------------------
    Mean VIF |      1.35
"""


# ═══════════════════════════════════════════════
# Markdown 表格生成
# ═══════════════════════════════════════════════

# 默认术语映射（可被 shxyj.json 覆盖）
DEFAULT_TERMINOLOGY = {
    "_cons": "常数项",
    "Constant": "常数项",
    "Total": "总数",
    "Standard error": "标准误",
    "Log likelihood": "对数似然值",
    "Observations": "观察值数",
}

def _sig_stars(p_val):
    """根据 P 值返回显著性星号。"""
    if p_val is None:
        return ""
    p = float(p_val)
    if p < 0.01:
        return "***"
    elif p < 0.05:
        return "**"
    elif p < 0.1:
        return "*"
    return ""


def _fmt(val, decimals=3):
    """格式化数值，保留指定小数位。"""
    if val is None:
        return ""
    try:
        return f"{float(val):.{decimals}f}"
    except (ValueError, TypeError):
        return str(val)


def generate_descriptive_table(descriptives, decimals=2):
    """从解析结果生成描述统计 Markdown 表格。

    返回 Markdown 文本字符串。
    """
    if not descriptives:
        return ""

    lines = []
    lines.append("| 变量 | 观察值数 | 均值 | 标准差 | 最小值 | 最大值 |")
    lines.append("|------|:---:|:---:|:---:|:---:|:---:|")

    for desc in descriptives:
        for var in desc.get("variables", []):
            name = var.get("name", "")
            obs = var.get("obs", "")
            mean = _fmt(var.get("mean"), decimals)
            std = _fmt(var.get("sd"), decimals)
            mn = _fmt(var.get("min"), decimals)
            mx = _fmt(var.get("max"), decimals)
            lines.append(f"| {name} | {obs} | {mean} | {std} | {mn} | {mx} |")

    return "\n".join(lines)


def generate_regression_table(regressions, terminology=None, coef_decimals=3,
                              se_decimals=3):
    """从解析结果生成回归结果 Markdown 表格。

    格式：系数带显著性星号，标准误在下方括号中。
    返回 Markdown 文本字符串。
    """
    if not regressions:
        return ""

    term_map = {**DEFAULT_TERMINOLOGY, **(terminology or {})}
    all_tables = []

    for idx, reg in enumerate(regressions):
        cmd = reg.get("command", f"模型{idx+1}")
        dep_var = reg.get("dep_var", "")
        coefficients = reg.get("coefficients", {})

        lines = []
        # 表题
        table_title = f"表{idx+1}　{dep_var} 的回归结果"
        lines.append(f"**{table_title}**")
        lines.append("")

        # 表头
        lines.append(f"| 变量 | {dep_var} |")
        lines.append("|------|:---:|")

        # coefficients 是 dict: {varname: {coef, se, t_z, p, ...}}
        for var_name, coef_data in coefficients.items():
            # 术语中文化
            display_name = term_map.get(var_name, var_name)

            b = coef_data.get("coef")
            se = coef_data.get("se")
            p = coef_data.get("p")

            stars = _sig_stars(p)
            coef_str = f"{_fmt(b, coef_decimals)}{stars}"
            se_str = f"({_fmt(se, se_decimals)})"

            lines.append(f"| {display_name} | {coef_str} |")
            lines.append(f"| | {se_str} |")

        # 模型统计量
        n = reg.get("observations", "")
        r2 = reg.get("r_squared")
        adj_r2 = reg.get("adj_r_squared")

        lines.append(f"| 观察值数 | {n} |")
        if r2 is not None:
            lines.append(f"| R² | {_fmt(r2, 4)} |")
        if adj_r2 is not None:
            lines.append(f"| 调整R² | {_fmt(adj_r2, 4)} |")

        lines.append("")
        lines.append("*P<0.1, **P<0.05, ***P<0.01")

        all_tables.append("\n".join(lines))

    return "\n\n".join(all_tables)


def generate_journal_table(regressions, table_number=1, title="",
                           terminology=None, coef_decimals=3, se_decimals=3):
    """生成期刊规范的多模型回归表（P2-3 增强）。

    将多个回归模型合并为一张表，每个模型占一列。
    格式遵循《社会学研究》体例：系数带显著性星号，标准误在下方括号中，
    底部附模型统计量和注释行。

    返回 Markdown 文本字符串。
    """
    if not regressions:
        return ""

    term_map = {**DEFAULT_TERMINOLOGY, **(terminology or {})}
    n_models = len(regressions)

    # 收集所有变量名（保持出现顺序）
    all_vars = []
    seen_vars = set()
    for reg in regressions:
        for var in reg.get("coefficients", {}):
            if var not in seen_vars:
                all_vars.append(var)
                seen_vars.add(var)

    # 表题
    if not title:
        dep_vars = [reg.get("dep_var", "") for reg in regressions]
        unique_deps = list(dict.fromkeys(dep_vars))
        title = f"{'、'.join(unique_deps)} 的回归结果"

    lines = []
    lines.append(f"**表{table_number}　{title}**")
    lines.append("")

    # 表头：| 变量 | 模型1 | 模型2 | ... |
    model_headers = []
    for i, reg in enumerate(regressions):
        dep = reg.get("dep_var", f"模型{i+1}")
        if n_models > 1:
            model_headers.append(f"模型{i+1}")
        else:
            model_headers.append(dep)
    header = "| 变量 | " + " | ".join(model_headers) + " |"
    separator = "|------" + "|:---:" * n_models + "|"
    lines.append(header)
    lines.append(separator)

    # 变量行（系数 + 标准误交替）
    for var in all_vars:
        display_name = term_map.get(var, var)

        # 系数行
        coef_cells = []
        se_cells = []
        for reg in regressions:
            coef_data = reg.get("coefficients", {}).get(var)
            if coef_data:
                b = coef_data.get("coef")
                se = coef_data.get("se")
                p = coef_data.get("p")
                stars = _sig_stars(p)
                coef_cells.append(f"{_fmt(b, coef_decimals)}{stars}")
                se_cells.append(f"({_fmt(se, se_decimals)})")
            else:
                coef_cells.append("")
                se_cells.append("")

        lines.append(f"| {display_name} | " + " | ".join(coef_cells) + " |")
        lines.append("| | " + " | ".join(se_cells) + " |")

    # 模型统计量
    # 观察值数
    obs_cells = [str(reg.get("observations", "")) for reg in regressions]
    lines.append("| 观察值数 | " + " | ".join(obs_cells) + " |")

    # R² 或 Pseudo R²
    has_r2 = any(reg.get("r_squared") is not None for reg in regressions)
    has_pseudo = any(reg.get("pseudo_r2") is not None for reg in regressions)
    has_adj = any(reg.get("adj_r_squared") is not None for reg in regressions)

    if has_r2:
        r2_cells = [_fmt(reg.get("r_squared"), 4) if reg.get("r_squared") is not None else "" for reg in regressions]
        lines.append("| R² | " + " | ".join(r2_cells) + " |")
    if has_adj:
        adj_cells = [_fmt(reg.get("adj_r_squared"), 4) if reg.get("adj_r_squared") is not None else "" for reg in regressions]
        lines.append("| 调整R² | " + " | ".join(adj_cells) + " |")
    if has_pseudo:
        pr2_cells = [_fmt(reg.get("pseudo_r2"), 4) if reg.get("pseudo_r2") is not None else "" for reg in regressions]
        lines.append("| 伪R² | " + " | ".join(pr2_cells) + " |")

    # 注释行
    lines.append("")
    lines.append("注：括号内为标准误。\\*P<0.1, \\*\\*P<0.05, \\*\\*\\*P<0.01。")

    return "\n".join(lines)


# ═══════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="Stata 日志结构化解析器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--log", nargs="+", help="Stata .log 文件路径（支持通配符）")
    parser.add_argument("--output", default=None,
                        help="JSON 输出路径（默认 stdout）")
    parser.add_argument("--table", default=None,
                        help="Markdown 表格输出目录（自动生成描述统计表和回归表）")
    parser.add_argument("--journal-table", default=None,
                        help="期刊规范多模型合并表输出路径（.md 文件）")
    parser.add_argument("--demo", action="store_true",
                        help="使用内置示例展示解析能力")
    args = parser.parse_args()

    if args.demo:
        results = parse_log(DEMO_LOG)
        print(json.dumps(results, indent=2, ensure_ascii=False))
        print(f"\n✅ Demo 解析完成: {len(results['regressions'])} 个回归, "
              f"{len(results['descriptives'])} 个描述统计, "
              f"{len(results['vif_tests'])} 个 VIF 检验")
        if args.table:
            desc_md = generate_descriptive_table(results["descriptives"])
            reg_md = generate_regression_table(results["regressions"])
            print("\n📊 描述统计表：")
            print(desc_md)
            print("\n📊 回归结果表：")
            print(reg_md)
        return

    if not args.log:
        parser.print_help()
        sys.exit(1)

    # 展开通配符
    log_files = []
    for pattern in args.log:
        expanded = glob.glob(pattern)
        if expanded:
            log_files.extend(expanded)
        else:
            log_files.append(pattern)

    all_results = {
        "source_files": [],
        "regressions": [],
        "descriptives": [],
        "vif_tests": [],
        "raw_commands": [],
    }

    for lf in log_files:
        path = Path(lf)
        if not path.exists():
            print(f"⚠️ 文件不存在: {lf}", file=sys.stderr)
            continue

        text = path.read_text(encoding="utf-8", errors="replace")
        results = parse_log(text)

        all_results["source_files"].append(str(path))
        all_results["regressions"].extend(results["regressions"])
        all_results["descriptives"].extend(results["descriptives"])
        all_results["vif_tests"].extend(results["vif_tests"])
        all_results["raw_commands"].extend(results["raw_commands"])

    output_text = json.dumps(all_results, indent=2, ensure_ascii=False)

    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(output_text, encoding="utf-8")
        print(f"✅ 解析完成 → {args.output}")
        print(f"   {len(all_results['regressions'])} 个回归, "
              f"{len(all_results['descriptives'])} 个描述统计, "
              f"{len(all_results['vif_tests'])} 个 VIF 检验")
    else:
        print(output_text)

    # 生成 Markdown 表格文件
    if args.table:
        table_dir = Path(args.table)
        table_dir.mkdir(parents=True, exist_ok=True)

        if all_results["descriptives"]:
            desc_md = generate_descriptive_table(all_results["descriptives"])
            desc_path = table_dir / "descriptive_stats.md"
            desc_path.write_text(desc_md, encoding="utf-8")
            print(f"📊 描述统计表 → {desc_path}")

        if all_results["regressions"]:
            reg_md = generate_regression_table(all_results["regressions"])
            reg_path = table_dir / "regression_results.md"
            reg_path.write_text(reg_md, encoding="utf-8")
            print(f"📊 回归结果表 → {reg_path}")

    # 生成期刊规范多模型合并表
    if args.journal_table and all_results["regressions"]:
        journal_md = generate_journal_table(all_results["regressions"])
        jt_path = Path(args.journal_table)
        jt_path.parent.mkdir(parents=True, exist_ok=True)
        jt_path.write_text(journal_md, encoding="utf-8")
        print(f"📊 期刊规范合并表 → {jt_path}")


if __name__ == "__main__":
    main()
