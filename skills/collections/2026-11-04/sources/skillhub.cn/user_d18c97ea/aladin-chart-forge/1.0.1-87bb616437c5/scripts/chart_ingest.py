#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
aladin-chart-forge :: chart_ingest.py
第 1 步 · 数据接入：把 CSV / TSV / JSON / XLSX 多源数据归一为标准化中间层 IR (aladin.chart/v1)。

设计原则（与阿拉丁家族一致）：
- 纯 Python 标准库，零第三方依赖，离线可跑；
- 编码自适应 UTF-8 / GBK / GB18030，中文表头/数字千分位/百分号容错；
- 确定性：同输入同输出（列顺序、行顺序稳定，不含时间戳）；
- 只读解析，不修改原始数据。

退出码：
  0 = 成功
  2 = 缺输入 / 文件不存在 / 解析失败 / 空数据
"""
import argparse
import csv
import io
import json
import os
import re
import sys
import zipfile

SCHEMA = "aladin.chart/v1"


# ----------------------------------------------------------------------------
# 编码自适应读取
# ----------------------------------------------------------------------------
def read_text(path):
    """按 UTF-8 -> GB18030 顺序探测解码，返回 (text, encoding)。"""
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    # 最后兜底：GB18030 容忍错误
    return raw.decode("gb18030", errors="replace"), "gb18030(replace)"


def _clean_number(token):
    """把含 千分位/百分号/人民币符号/空格 的数字字符串转 float；失败返回 None。"""
    if token is None:
        return None
    s = str(token).strip()
    if s == "":
        return None
    s = s.replace(",", "").replace("，", "").replace("¥", "").replace(
        "￥", "").replace("$", "").replace(" ", "").replace("\u00a0", "")
    pct = False
    if s.endswith("%"):
        pct = True
        s = s[:-1]
    s = s.replace("万", "e4").replace("亿", "e8")  # 1.2万 -> 1.2e4
    try:
        v = float(s)
    except ValueError:
        return None
    if pct:
        v = v / 100.0
    return v


def is_numberish(values):
    """给定一列原始字符串，判断是否为数值列（≥80% 可解析为数字）。"""
    if not values:
        return False
    hits = 0
    for v in values:
        if v is None or str(v).strip() == "":
            continue
        if _clean_number(v) is not None:
            hits += 1
    non_empty = sum(1 for v in values if v is not None and str(v).strip() != "")
    if non_empty == 0:
        return False
    return hits / non_empty >= 0.8


# ----------------------------------------------------------------------------
# CSV / TSV
# ----------------------------------------------------------------------------
def parse_delimited(text, delim):
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = [r for r in reader]
    if not rows:
        return [], []
    header = rows[0]
    # 若首行能解析为纯数值而第二行也是 -> 视为无表头
    if len(rows) > 1 and all(is_numberish([c]) for c in header) and \
       all(is_numberish([c]) for c in rows[1][:len(header)]):
        data_rows = rows
        header = ["col%d" % (i + 1) for i in range(len(header))]
    else:
        data_rows = rows[1:]
    records = []
    for r in data_rows:
        if not any(str(c).strip() for c in r):
            continue
        rec = {}
        for i, h in enumerate(header):
            rec[h] = r[i] if i < len(r) else ""
        records.append(rec)
    return header, records


# ----------------------------------------------------------------------------
# JSON
# ----------------------------------------------------------------------------
def parse_json(text):
    obj = json.loads(text)
    header = None
    records = []
    if isinstance(obj, list):
        if obj and isinstance(obj[0], dict):
            header = []
            for d in obj:
                for k in d.keys():
                    if k not in header:
                        header.append(k)
            records = [dict(d) for d in obj]
        elif obj and isinstance(obj[0], list):
            header = ["col%d" % (i + 1) for i in range(len(obj[0]))]
            records = [dict(zip(header, row)) for row in obj]
    elif isinstance(obj, dict):
        if "rows" in obj and isinstance(obj["rows"], list):
            header = obj.get("columns") or []
            if not header and obj["rows"] and isinstance(obj["rows"][0], dict):
                for d in obj["rows"]:
                    for k in d.keys():
                        if k not in header:
                            header.append(k)
            records = [dict(d) for d in obj["rows"]]
        elif "data" in obj and isinstance(obj["data"], list):
            return parse_json(json.dumps(obj["data"]))
    if header is None:
        header = []
    # 统一把 None 变 ""
    for rec in records:
        for k in list(rec.keys()):
            if rec[k] is None:
                rec[k] = ""
    return header, records


# ----------------------------------------------------------------------------
# XLSX (最小标准库读取：sharedStrings + sheet1)
# ----------------------------------------------------------------------------
def parse_xlsx(path):
    with zipfile.ZipFile(path, "r") as z:
        names = z.namelist()
        # shared strings
        shared = []
        if "xl/sharedStrings.xml" in names:
            sx = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
            # 每个 <si> 可能含多个 <t>
            for si in re.findall(r"<si>(.*?)</si>", sx, re.S):
                texts = re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)
                shared.append("".join(texts))
        # sheet1
        sheet_xml = None
        for n in names:
            if re.match(r"xl/worksheets/sheet\d+\.xml$", n):
                sheet_xml = z.read(n).decode("utf-8", "replace")
                break
        if sheet_xml is None:
            raise ValueError("XLSX 中未找到 worksheet")
        # 行
        rows = []
        for row_xml in re.findall(r"<row[^>]*>(.*?)</row>", sheet_xml, re.S):
            cells = {}
            for c in re.findall(r"<c\b([^>]*)>(.*?)</c>", row_xml, re.S):
                attrs, body = c
                ref = re.search(r'r="([A-Z]+\d+)"', attrs)
                if not ref:
                    continue
                col_letters = re.match(r"([A-Z]+)", ref.group(1)).group(1)
                col_idx = 0
                for ch in col_letters:
                    col_idx = col_idx * 26 + (ord(ch) - ord("A") + 1)
                ctype = re.search(r't="([^"]+)"', attrs)
                ctype = ctype.group(1) if ctype else None
                val = ""
                if ctype == "s":
                    m = re.search(r"<v>(.*?)</v>", body, re.S)
                    if m:
                        try:
                            val = shared[int(m.group(1))]
                        except (ValueError, IndexError):
                            val = ""
                elif ctype == "inlineStr":
                    m = re.search(r"<t[^>]*>(.*?)</t>", body, re.S)
                    val = m.group(1) if m else ""
                else:
                    m = re.search(r"<v>(.*?)</v>", body, re.S)
                    val = m.group(1) if m else ""
                cells[col_idx] = val
            if cells:
                maxc = max(cells.keys())
                rows.append([cells.get(i, "") for i in range(1, maxc + 1)])
    if not rows:
        return [], []
    header = rows[0]
    # 无表头判定
    if len(rows) > 1 and all(is_numberish([c]) for c in header):
        data_rows = rows
        header = ["col%d" % (i + 1) for i in range(len(header))]
    else:
        data_rows = rows[1:]
    records = []
    for r in data_rows:
        if not any(str(c).strip() for c in r):
            continue
        rec = {}
        for i, h in enumerate(header):
            rec[h] = r[i] if i < len(r) else ""
        records.append(rec)
    return header, records


# ----------------------------------------------------------------------------
# IR 构建
# ----------------------------------------------------------------------------
def build_ir(source_type, source_path, encoding, header, records):
    col_meta = []
    for h in header:
        colvals = [r.get(h, "") for r in records]
        numeric = is_numberish(colvals)
        missing = sum(1 for v in colvals if v is None or str(v).strip() == "")
        col_meta.append({
            "name": h,
            "dtype": "num" if numeric else "str",
            "role": "measure" if numeric else "category",
            "missing": missing,
        })
    ir = {
        "schema": SCHEMA,
        "source": {
            "type": source_type,
            "path": source_path,
            "encoding": encoding,
            "row_count": len(records),
            "col_count": len(header),
        },
        "columns": col_meta,
        "rows": records,
        "meta": {"deterministic": True},
    }
    return ir


def run_demo(outdir):
    os.makedirs(outdir, exist_ok=True)
    # 演示数据：2026 上半年各销售渠道 × 三个月销售额（含一处缺失、一处异常值）
    header = ["渠道", "1月", "2月", "3月"]
    rows = [
        ["线上商城", 120, 135, 150],
        ["线下门店", 98, 102, 110],
        ["分销代理", 60, "", 72],          # 缺失
        ["直播带货", 45, 88, 210],         # 异常飙升
        ["社区团购", 33, 40, 52],
        ["海外站点", 20, 25, 31],
    ]
    # 写成 CSV（GBK 验证编码自适应）
    csv_path = os.path.join(outdir, "demo_sales.csv")
    with open(csv_path, "w", encoding="gbk", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)
    # 写成 JSON（宽表）
    json_path = os.path.join(outdir, "demo_sales.json")
    recs = [dict(zip(header, r)) for r in rows]
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(recs, f, ensure_ascii=False, indent=2)
    # 散点演示：身高-体重
    sc_header = ["姓名", "身高cm", "体重kg"]
    sc_rows = [["A", 170, 65], ["B", 175, 72], ["C", 168, 60], ["D", 180, 80],
               ["E", 160, 55], ["F", 185, 88], ["G", 172, 70]]
    sc_path = os.path.join(outdir, "demo_scatter.csv")
    with open(sc_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(sc_header)
        for r in sc_rows:
            w.writerow(r)
    # 异常值演示：月度 KPI，6 月明显飙升（IQR 应判为异常）
    kpi_header = ["月份", "活跃用户万"]
    kpi_rows = [["1月", 10], ["2月", 12], ["3月", 11], ["4月", 9],
                ["5月", 13], ["6月", 200]]
    kpi_path = os.path.join(outdir, "demo_kpi.csv")
    with open(kpi_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(kpi_header)
        for r in kpi_rows:
            w.writerow(r)
    print("演示数据已生成：")
    print("  " + csv_path)
    print("  " + json_path)
    print("  " + sc_path)
    print("  " + kpi_path)
    return 0


def main():
    ap = argparse.ArgumentParser(description="aladin-chart-forge 数据接入")
    ap.add_argument("--csv", help="CSV 文件路径")
    ap.add_argument("--tsv", help="TSV 文件路径")
    ap.add_argument("--json", dest="json_path", help="JSON 文件路径")
    ap.add_argument("--xlsx", help="XLSX 文件路径")
    ap.add_argument("--out", required=True, help="输出 IR JSON 路径")
    ap.add_argument("--demo", help="生成演示数据到指定目录（不读入文件）")
    args = ap.parse_args()

    if args.demo:
        return run_demo(args.demo)

    if not (args.csv or args.tsv or args.json_path or args.xlsx):
        sys.stderr.write("错误：必须指定 --csv/--tsv/--json/--xlsx 之一，或 --demo\n")
        return 2

    try:
        if args.csv:
            text, enc = read_text(args.csv)
            header, records = parse_delimited(text, ",")
            stype, spath = "csv", args.csv
        elif args.tsv:
            text, enc = read_text(args.tsv)
            header, records = parse_delimited(text, "\t")
            stype, spath = "tsv", args.tsv
        elif args.json_path:
            text, enc = read_text(args.json_path)
            header, records = parse_json(text)
            stype, spath = "json", args.json_path
        else:
            header, records = parse_xlsx(args.xlsx)
            stype, spath = "xlsx", args.xlsx
            enc = "xlsx"
    except FileNotFoundError:
        sys.stderr.write("错误：文件不存在\n")
        return 2
    except Exception as e:
        sys.stderr.write("错误：解析失败 - %s\n" % e)
        return 2

    if not header or not records:
        sys.stderr.write("错误：未解析到有效数据（空表或无表头）\n")
        return 2

    ir = build_ir(stype, spath, enc, header, records)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(ir, f, ensure_ascii=False, sort_keys=True, indent=2)
    print("IR 已生成：%s （%d 行 × %d 列，编码=%s）" %
          (args.out, ir["source"]["row_count"], ir["source"]["col_count"], enc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
