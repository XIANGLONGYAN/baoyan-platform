#!/usr/bin/env python3
"""表格模块（.xlsx / .csv / .tsv）。

八条机制化命令：

    convert   csv ↔ xlsx 批量互转
    merge     多份表格纵向堆叠（按表头对齐）
    split     按某列的取值 / 按行数 拆成多份
    query     用 SQL 查表格（内存 sqlite，支持多表 join）
    clean     去空行、去重、去首尾空格、清表头
    stats     每列的类型 / 空值 / 去重数 / 数值汇总
    chart     往工作簿里写柱状 / 折线 / 饼图
    style     套表头样式、自适应列宽、冻结首行、加筛选

一条贯穿原则：**读写分离、原文件不动**。除非显式 --inplace，
所有命令都把结果写到新文件，出错了原文件还在。
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import shutil
import statistics
import tempfile
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table as XlTable
from openpyxl.worksheet.table import TableStyleInfo

import convert as CV
from common import Log, OfficeError, ensure_dir, out_dir, out_file, safe_name, to_number

# ---------------------------------------------------------------------------
# 读
# ---------------------------------------------------------------------------

CSV_EXT = {".csv", ".tsv", ".txt"}
XLSX_EXT = {".xlsx", ".xlsm", ".xltx"}


def _sniff_delim(sample: str, suffix: str) -> str:
    if suffix == ".tsv":
        return "\t"
    try:
        dialect = csv.Sniffer().sniff(sample[:8192], delimiters=",;\t|")
        return dialect.delimiter
    except Exception:
        return ","


def read_csv(p: Path) -> tuple[list[str], list[list]]:
    text = CV.read_text_auto(p)
    delim = _sniff_delim(text, p.suffix.lower())
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if not rows:
        return [], []
    headers = [(c or "").strip() for c in rows[0]]
    body = [list(r) for r in rows[1:] if any((c or "").strip() for c in r)]
    return headers, body


def read_xlsx(p: Path, sheet: str | None = None):
    wb = load_workbook(str(p), data_only=True, read_only=True)
    try:
        if sheet:
            if sheet not in wb.sheetnames:
                raise OfficeError(
                    f"{p.name} 里没有工作表「{sheet}」。"
                    f"现有：{'、'.join(wb.sheetnames)}"
                )
            ws = wb[sheet]
        else:
            ws = wb[wb.sheetnames[0]]
        rows = []
        for row in ws.iter_rows(values_only=True):
            vals = ["" if v is None else v for v in row]
            if any(str(v).strip() for v in vals):
                rows.append(vals)
        if not rows:
            return [], []
        headers = [str(c).strip() for c in rows[0]]
        return headers, rows[1:]
    finally:
        wb.close()


def read_table(p: Path, sheet: str | None = None) -> tuple[list[str], list[list]]:
    p = Path(p)
    sfx = p.suffix.lower()
    if sfx in CSV_EXT:
        return read_csv(p)
    if sfx in XLSX_EXT:
        return read_xlsx(p, sheet)
    if sfx == ".xls":
        raise OfficeError(
            f"{p.name} 是 Excel 97-2003 格式，现代库读不了它。\n"
            "      · 装 LibreOffice 后本工具会自动转档再读\n"
            "      · 或在 WPS / Excel 里另存为 .xlsx"
        )
    raise OfficeError(f"不认识的表格格式：{sfx}。支持 xlsx / xlsm / csv / tsv。")


def _to_xlsx(p: Path) -> Path:
    """老 .xls 转 xlsx（需要 LibreOffice）。"""
    if p.suffix.lower() != ".xls":
        return p
    tmp = ensure_dir(Path(tempfile.mkdtemp(prefix="ofc-xls-")))
    got = CV.soffice_convert(p, "xlsx", tmp)
    if not got:
        raise OfficeError(
            f"{p.name} 是老式 .xls，需要 LibreOffice 转档。装一个即可自动处理，"
            "或先用 WPS 另存为 .xlsx。"
        )
    return got


# ---------------------------------------------------------------------------
# 写
# ---------------------------------------------------------------------------

HEADER_FILL = PatternFill("solid", fgColor="F2F5FA")
HEADER_FONT = Font(bold=True, color="1F2430", size=11)
THIN = Side(style="thin", color="D8DCE4")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _disp_width(v) -> int:
    """中文按两个字符宽算，否则列宽永远不够。"""
    s = "" if v is None else str(v)
    w = 0
    for ch in s:
        w += 2 if ord(ch) > 0x2E80 else 1
    return w


def autofit(ws, headers: list[str], rows: list[list], *, min_w: int = 8, max_w: int = 48):
    for i, h in enumerate(headers, start=1):
        w = _disp_width(h)
        for r in rows[:400]:
            if i - 1 < len(r):
                w = max(w, _disp_width(r[i - 1]))
        ws.column_dimensions[get_column_letter(i)].width = min(
            max(w + 2, min_w), max_w
        )


def write_xlsx(
    dest: Path,
    sheets: list[tuple[str, list[str], list[list]]],
    *,
    style: bool = True,
    freeze: bool = True,
    autofilter: bool = True,
    widths: bool = True,
) -> Path:
    dest = Path(dest)
    ensure_dir(dest.parent)
    wb = Workbook()
    wb.remove(wb.active)

    used: set[str] = set()
    for name, headers, rows in sheets:
        sname = _sheet_name(name, used)
        ws = wb.create_sheet(sname)
        if not headers and not rows:
            continue
        ws.append([str(h) for h in headers])
        for r in rows:
            ws.append([_cellable(v) for v in r])

        if style:
            for c in ws[1]:
                c.fill = HEADER_FILL
                c.font = HEADER_FONT
                c.alignment = Alignment(vertical="center", wrap_text=False)
            ncol = max(len(headers), 1)
            nrow = len(rows) + 1
            for row in ws.iter_rows(min_row=1, max_row=nrow, max_col=ncol):
                for c in row:
                    c.border = BORDER
                    if c.row > 1:
                        c.alignment = Alignment(vertical="center")
        if freeze and headers:
            ws.freeze_panes = "A2"
        if autofilter and headers and len(rows) >= 1:
            try:
                ref = (
                    f"A1:{get_column_letter(max(len(headers), 1))}{len(rows) + 1}"
                )
                ws.auto_filter.ref = ref
            except Exception:
                pass
        if widths:
            autofit(ws, headers, rows)

    if not wb.sheetnames:
        wb.create_sheet("Sheet1")
    wb.save(str(dest))
    return dest


def _cellable(v):
    """openpyxl 只吃基本类型，其余转字符串。"""
    if v is None or isinstance(v, (int, float, str, bool)):
        return v
    if isinstance(v, (list, tuple, dict)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def _sheet_name(name: str, used: set[str]) -> str:
    s = re.sub(r"[\[\]:*?/\\]", "_", str(name))[:31] or "Sheet"
    base, i = s, 2
    while s in used:
        suffix = f"_{i}"
        s = base[: 31 - len(suffix)] + suffix
        i += 1
    used.add(s)
    return s


def write_csv(dest: Path, headers: list[str], rows: list[list], *, bom: bool = True) -> Path:
    dest = Path(dest)
    ensure_dir(dest.parent)
    enc = "utf-8-sig" if bom else "utf-8"
    with dest.open("w", encoding=enc, newline="") as fh:
        w = csv.writer(fh)
        w.writerow(headers)
        for r in rows:
            w.writerow(["" if v is None else v for v in r])
    return dest


def write_rows(dest: Path, headers: list[str], rows: list[list], sheet="Sheet1") -> Path:
    """按扩展名决定落成什么格式。"""
    sfx = Path(dest).suffix.lower()
    if sfx in CSV_EXT:
        return write_csv(dest, headers, rows)
    if sfx == ".json":
        data = [dict(zip(headers, r)) for r in rows]
        Path(dest).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return Path(dest)
    if sfx in XLSX_EXT or not sfx:
        return write_xlsx(Path(dest).with_suffix(".xlsx"), [(sheet, headers, rows)])
    raise OfficeError(f"不支持的输出格式：{sfx}（可用 xlsx / csv / json）")


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------


def _pick_col(headers: list[str], want: str, name: str = "列") -> int:
    if want is None:
        raise OfficeError(f"需要指定{name}（--by / --x / --y 之类）。")
    w = str(want).strip()
    if w in headers:
        return headers.index(w)
    if w.isdigit() and 1 <= int(w) <= len(headers):
        return int(w) - 1
    low = [h.lower() for h in headers]
    if w.lower() in low:
        return low.index(w.lower())
    raise OfficeError(
        f"找不到{name}「{want}」。现有列：" + "、".join(headers[:20])
    )


def _require_same_width(headers, rows, pname):
    n = len(headers)
    fixed = []
    for r in rows:
        r = list(r)
        if len(r) < n:
            r += [""] * (n - len(r))
        fixed.append(r[:n])
    return fixed


# ---------------------------------------------------------------------------
# convert
# ---------------------------------------------------------------------------


def cmd_convert(files: list[Path], args) -> dict:
    log = Log()
    target = (args.to or "").lower().lstrip(".")
    if target not in ("xlsx", "csv", "tsv", "json"):
        raise OfficeError("convert 需要 --to xlsx / csv / tsv / json 指定目标格式。")

    multi = len(files) > 1
    out_arg = str(args.out) if args.out else ""
    # -o 指向具体文件名（带扩展名）且只有一个输入 → 就用它；否则当成输出目录
    single_out = (
        Path(out_arg).expanduser()
        if (not multi and out_arg and Path(out_arg).suffix)
        else None
    )
    dest_dir = out_dir(
        out_arg if (multi or (out_arg and not Path(out_arg).suffix)) else None,
        "转换结果",
        args.outdir,
    )

    outputs = []
    for f in files:
        src = _to_xlsx(f) if f.suffix.lower() == ".xls" else f
        stem = safe_name(src.stem)

        # 一个工作簿可能有多张表；csv 目标时每张各出一个文件
        if src.suffix.lower() in XLSX_EXT:
            wb = load_workbook(str(src), data_only=True, read_only=True)
            sheet_names = list(wb.sheetnames)
            wb.close()
        else:
            sheet_names = [args.sheet] if args.sheet else [None]

        for sname in sheet_names:
            headers, rows = read_table(src, sname)
            if not headers and not rows:
                continue
            label = f"{stem}_{safe_name(sname)}" if len(sheet_names) > 1 else stem

            if single_out and len(sheet_names) == 1:
                out = single_out
            else:
                out = dest_dir / f"{label}.{'xlsx' if target == 'xlsx' else target}"

            if target == "xlsx":
                write_xlsx(out, [(sname or src.stem, headers, rows)])
            elif target == "tsv":
                out = out.with_suffix(".tsv")
                out.write_text(
                    "\n".join(
                        ["\t".join(str(x) for x in headers)]
                        + ["\t".join(str(x) for x in r) for r in rows]
                    ),
                    encoding="utf-8",
                )
            else:
                write_rows(out, headers, rows)

            outputs.append(str(out))
            log.info(
                f"{src.name}"
                + (f"[{sname}]" if sname else "")
                + f" → {out.name}  ({len(rows)} 行 × {len(headers)} 列)"
            )

    if not outputs:
        raise OfficeError("没有产出任何文件，检查一下输入。")
    return {"outputs": outputs, "summary": f"转换 {len(outputs)} 份"}


# ---------------------------------------------------------------------------
# merge
# ---------------------------------------------------------------------------


def cmd_merge(files: list[Path], args) -> dict:
    log = Log()
    if len(files) < 2:
        raise OfficeError("merge 至少要两份表格。")

    parsed = []
    for f in files:
        src = _to_xlsx(f) if f.suffix.lower() == ".xls" else f
        h, r = read_table(src, args.sheet)
        if not h:
            log.warn(f"{f.name} 是空表，跳过")
            continue
        parsed.append((f, h, _require_same_width(h, r, f.name)))

    if not parsed:
        raise OfficeError("没有可合并的内容。")

    mode = args.align or "header"
    if mode == "header":
        # 以第一份的表头为准，其余按列名对齐；缺失补空
        base = parsed[0][1]
        merged: list[list] = []
        for f, h, rows in parsed:
            idx = {name: h.index(name) for name in h}
            missing = [c for c in base if c not in idx]
            if missing:
                log.warn(f"{f.name} 缺列：{'、'.join(missing[:6])}")
            for r in rows:
                line = [
                    (r[idx[c]] if c in idx and idx[c] < len(r) else "") for c in base
                ]
                if args.source_col:
                    line.insert(0, f.stem)
                merged.append(line)
        headers = ([args.source_col] if args.source_col else []) + base
    else:
        headers = parsed[0][1]
        base_n = len(headers)
        merged = []
        for f, h, rows in parsed:
            for r in rows:
                line = _require_same_width(headers, [r], f.name)[0]
                if args.source_col:
                    line.insert(0, f.stem)
                merged.append(line)
        if args.source_col:
            headers = [args.source_col] + headers
        log.info(f"按列序对齐，取第一份的 {base_n} 列")

    name = args.name or "合并结果"
    dest = out_file(args.out, f"{safe_name(name)}.xlsx", args.outdir)
    write_xlsx(dest, [(name, headers, merged)])
    for f, h, r in parsed:
        log.info(f"{f.name}：{len(r)} 行")
    return {
        "outputs": [str(dest)],
        "summary": f"{len(parsed)} 份合并为 {dest.name}（{len(merged)} 行）",
    }


# ---------------------------------------------------------------------------
# split
# ---------------------------------------------------------------------------


def cmd_split(src: Path, args) -> dict:
    log = Log()
    src = _to_xlsx(src) if src.suffix.lower() == ".xls" else src
    headers, rows = read_table(src, args.sheet)
    if not headers:
        raise OfficeError(f"{src.name} 是空表。")
    rows = _require_same_width(headers, rows, src.name)

    dest_dir = out_dir(args.out, safe_name(src.stem), args.outdir)
    ext = ".xlsx" if args.format == "xlsx" else f".{args.format}"
    outputs = []

    if args.by:
        ci = _pick_col(headers, args.by, "--by 列")
        buckets: dict[str, list[list]] = {}
        order: list[str] = []
        for r in rows:
            key = str(r[ci]).strip() or "空值"
            if key not in buckets:
                buckets[key] = []
                order.append(key)
            buckets[key].append(r)
        for key in order:
            out = dest_dir / f"{_ordinal(len(outputs) + 1)}-{safe_name(key)}{ext}"
            write_rows(out, headers, buckets[key])
            outputs.append(str(out))
            log.info(f"{key}：{len(buckets[key])} 行 → {out.name}")
    else:
        size = int(args.max_rows or 1000)
        if size <= 0:
            raise OfficeError("--max-rows 要大于 0。")
        for i in range(0, len(rows), size):
            chunk = rows[i : i + size]
            out = dest_dir / f"{safe_name(src.stem)}-{len(outputs) + 1:03d}{ext}"
            write_rows(out, headers, chunk)
            outputs.append(str(out))
            log.info(f"第 {len(outputs)} 份：{len(chunk)} 行")

    if not outputs:
        raise OfficeError("没有切出任何内容。")
    return {"outputs": outputs, "summary": f"拆成 {len(outputs)} 份"}


def _ordinal(n: int) -> str:
    return f"{n:03d}"


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------


def _sqlite_type(values: list) -> str:
    seen = [v for v in values if v not in (None, "")]
    if not seen:
        return "TEXT"
    nums = 0
    for v in seen[:500]:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            nums += 1
        elif to_number(v) is not None and not isinstance(v, str):
            nums += 1
        elif isinstance(v, str) and to_number(v) is not None and re.match(
            r"^-?[\d,]+(\.\d+)?$", v.strip()
        ):
            nums += 1
    if nums >= max(1, int(len(seen[:500]) * 0.9)):
        if any(isinstance(v, float) or "." in str(v) for v in seen[:500]):
            return "REAL"
        return "INTEGER"
    return "TEXT"


def cmd_query(files: list[Path], args) -> dict:
    import sqlite3

    log = Log()
    sql = args.sql
    if not sql and args.sql_file:
        sql = Path(args.sql_file).read_text(encoding="utf-8")
    if not sql:
        raise OfficeError(
            "缺少查询语句。用 --sql \"SELECT * FROM 表名 WHERE ...\"，"
            "或 --sql-file 查.sql。"
        )

    con = sqlite3.connect(":memory:")
    tables = []
    for f in files:
        src = _to_xlsx(f) if f.suffix.lower() == ".xls" else f
        headers, rows = read_table(src, args.sheet)
        if not headers:
            continue
        tname = _alias(args, f)
        cols = [_col_name(h, i) for i, h in enumerate(headers)]
        types = [
            _sqlite_type([r[i] if i < len(r) else "" for r in rows])
            for i in range(len(headers))
        ]
        ddl = ", ".join(f'"{c}" {t}' for c, t in zip(cols, types))
        con.execute(f'CREATE TABLE "{tname}" ({ddl})')
        fixed = _require_same_width(headers, rows, f.name)
        con.executemany(
            f'INSERT INTO "{tname}" VALUES ({",".join("?" * len(cols))})',
            [[_num(v, t) for v, t in zip(r, types)] for r in fixed],
        )
        tables.append((tname, cols, f))
        log.info(f"{f.name} → 表 {tname}（{len(fixed)} 行 × {len(cols)} 列）")

    if not tables:
        raise OfficeError("没有可查询的表。")

    print("\n可用表：")
    for tname, cols, f in tables:
        print(f"  {tname}  ← {f.name}")
        print(f"    列：{'、'.join(cols)}")

    try:
        cur = con.execute(sql)
        result = cur.fetchall()
        out_headers = (
            [d[0] for d in cur.description] if cur.description else []
        )
    except sqlite3.Error as e:
        raise OfficeError(
            f"SQL 执行失败：{e}\n"
            "      · 表名默认取文件名（去扩展名、非字母数字换成下划线），可用 --as 指定\n"
            "      · 列名默认取表头首行，重名会自动加后缀"
        )

    limit = int(args.limit or 0)
    shown = result[:limit] if limit else result

    if args.out:
        dest = out_file(args.out, "查询结果.xlsx", args.outdir)
        write_rows(
            dest,
            out_headers,
            [list(r) for r in result],
            sheet=safe_name(Path(dest).stem),
        )
        return {
            "outputs": [str(dest)],
            "summary": f"查询返回 {len(result)} 行，已写入 {dest.name}",
        }

    _print_grid(out_headers, shown)
    if limit and len(result) > limit:
        print(f"\n（共 {len(result)} 行，只显示前 {limit} 行；用 --out 导出全部）")
    return {
        "outputs": [],
        "summary": f"查询返回 {len(result)} 行",
        "data": [dict(zip(out_headers, r)) for r in result],
    }


def _alias(args, f: Path) -> str:
    if getattr(args, "as_name", None) and len(getattr(args, "files", []) or []) == 1:
        return re.sub(r"\W+", "_", str(args.as_name))
    return _tname(f.stem)


def _tname(stem: str) -> str:
    s = re.sub(r"\W+", "_", str(stem)).strip("_")
    if not s:
        s = "t"
    if s[0].isdigit():
        s = "t_" + s
    return s


def _col_name(h: str, i: int) -> str:
    s = re.sub(r"\s+", " ", str(h)).strip()
    return s or f"col{i + 1}"


def _num(v, t: str):
    if v is None or v == "":
        return None
    if t in ("INTEGER", "REAL"):
        n = to_number(v)
        if isinstance(n, (int, float)):
            return float(n) if t == "REAL" else int(n)
        return None
    if isinstance(v, (int, float)):
        return str(v)
    return str(v)


def _print_grid(headers: list[str], rows: list[list], max_rows: int = 60) -> None:
    if not headers:
        print("（无结果）")
        return
    cols = [str(h) for h in headers]
    body = [["" if v is None else str(v) for v in r] for r in rows[:max_rows]]
    widths = []
    for i, h in enumerate(cols):
        w = _disp_width(h)
        for r in body:
            if i < len(r):
                w = max(w, _disp_width(r[i]))
        widths.append(min(w, 30))

    def line(vals):
        cells = []
        for i, v in enumerate(vals):
            pad = widths[i] - _disp_width(v)
            cells.append(" " + v + " " * pad + " ")
        return "|" + "|".join(cells) + "|"

    print()
    print(line(cols))
    print("|" + "|".join("-" * (w + 2) for w in widths) + "|")
    for r in body:
        print(line(r + [""] * (len(cols) - len(r))))


# ---------------------------------------------------------------------------
# clean
# ---------------------------------------------------------------------------


def cmd_clean(src: Path, args) -> dict:
    log = Log()
    src = _to_xlsx(src) if src.suffix.lower() == ".xls" else src
    headers, rows = read_table(src, args.sheet)
    if not headers:
        raise OfficeError(f"{src.name} 是空表。")
    before = len(rows)

    headers = [
        re.sub(r"\s+", " ", str(h)).strip() if args.trim else str(h)
        for h in headers
    ]
    rows = _require_same_width(headers, rows, src.name)

    if args.trim:
        rows = [
            [v.strip() if isinstance(v, str) else v for v in r] for r in rows
        ]

    if args.drop_empty_rows:
        rows = [r for r in rows if any(str(v).strip() for v in r)]

    if args.drop_empty_cols:
        keep = [
            i
            for i in range(len(headers))
            if any(str(r[i]).strip() for r in rows)
        ]
        headers = [headers[i] for i in keep]
        rows = [[r[i] for i in keep] for r in rows]
        log.info(f"去掉 {len(keep)} / {len(headers)} 之外的空列")

    if args.dedupe:
        subset = None
        if args.dedupe != "all":
            subset = [_pick_col(headers, c.strip()) for c in args.dedupe.split(",")]
        seen = set()
        kept = []
        for r in rows:
            key = (
                tuple(str(r[i]).strip() for i in subset)
                if subset
                else tuple(str(v).strip() for v in r)
            )
            if key in seen:
                continue
            seen.add(key)
            kept.append(r)
        log.info(f"去重：{before} → {len(kept)} 行")
        rows = kept

    # 纯数字的文本列转成数字，方便后面直接求和
    if args.numeric:
        converted = 0
        for i in range(len(headers)):
            col = [r[i] for r in rows if str(r[i]).strip()]
            if col and all(
                re.match(r"^-?[\d,]+(\.\d+)?$", str(v).strip()) for v in col
            ):
                for r in rows:
                    n = to_number(r[i])
                    if n is not None:
                        r[i] = n
                converted += 1
        log.info(f"{converted} 列识别为数值")

    name = args.name or f"{src.stem}-已清洗"
    dest = out_file(args.out, f"{safe_name(name)}.xlsx", args.outdir)
    write_xlsx(dest, [(src.stem, headers, rows)])
    return {
        "outputs": [str(dest)],
        "summary": f"清洗完成：{before} 行 → {len(rows)} 行，{len(headers)} 列",
    }


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------


def cmd_stats(src: Path, args) -> dict:
    log = Log()
    src = _to_xlsx(src) if src.suffix.lower() == ".xls" else src
    headers, rows = read_table(src, args.sheet)
    if not headers:
        raise OfficeError(f"{src.name} 是空表。")
    rows = _require_same_width(headers, rows, src.name)

    report = []
    for i, h in enumerate(headers):
        col = [r[i] for r in rows]
        texts = [str(v).strip() for v in col]
        nonempty = [v for v in texts if v]
        nums = []
        for v in nonempty:
            n = to_number(v)
            if isinstance(n, (int, float)) and not isinstance(v, str) and re.match(
                r"^-?[\d,]+(\.\d+)?$", str(v)
            ):
                nums.append(float(n))
            elif isinstance(v, (int, float)):
                nums.append(float(v))
        uniq = len(set(nonempty))
        item = {
            "column": h,
            "count": len(col),
            "filled": len(nonempty),
            "blank": len(col) - len(nonempty),
            "unique": uniq,
            "numeric": len(nums) == len(nonempty) and len(nums) > 0,
        }
        if item["numeric"] and nums:
            item.update(
                {
                    "min": min(nums),
                    "max": max(nums),
                    "sum": sum(nums),
                    "mean": statistics.fmean(nums),
                    "median": statistics.median(nums),
                    "stdev": statistics.pstdev(nums) if len(nums) > 1 else 0.0,
                }
            )
        else:
            from collections import Counter

            top = Counter(nonempty).most_common(3)
            item["top"] = [{"value": k, "n": v} for k, v in top]
            item["max_len"] = max((len(s) for s in nonempty), default=0)
        report.append(item)

    if args.out:
        dest = out_file(args.out, f"{safe_name(src.stem)}-统计.xlsx", args.outdir)
        head = [
            "列", "总数", "非空", "空值", "去重数", "类型",
            "最小", "最大", "求和", "平均", "中位数", "标准差", "最高频",
        ]
        body = []
        for it in report:
            top = "、".join(f"{t['value']}({t['n']})" for t in it.get("top", []))
            body.append(
                [
                    it["column"], it["count"], it["filled"], it["blank"], it["unique"],
                    "数值" if it["numeric"] else "文本",
                    it.get("min", ""), it.get("max", ""), it.get("sum", ""),
                    round(it.get("mean", 0), 4), it.get("median", ""),
                    round(it.get("stdev", 0), 4), top,
                ]
            )
        write_xlsx(dest, [("统计", head, body)])
        return {"outputs": [str(dest)], "summary": f"统计报告已写入 {dest.name}"}

    print(f"\n{src.name}   {len(rows)} 行 × {len(headers)} 列\n")
    for it in report:
        tag = "数值" if it["numeric"] else "文本"
        print(f"  {it['column']}  [{tag}]")
        print(
            f"    非空 {it['filled']}/{it['count']}   去重 {it['unique']}"
            f"   空值 {it['blank']}"
        )
        if it["numeric"]:
            print(
                f"    最小 {_fmt(it['min'])}   最大 {_fmt(it['max'])}   "
                f"求和 {_fmt(it['sum'])}"
            )
            print(
                f"    平均 {_fmt(it['mean'])}   中位 {_fmt(it['median'])}   "
                f"标准差 {_fmt(it['stdev'])}"
            )
        elif it.get("top"):
            tops = "、".join(f"{t['value']}×{t['n']}" for t in it["top"])
            print(f"    高频：{tops}")
        print()

    return {"outputs": [], "summary": f"{len(report)} 列的统计完成", "data": report}


def _fmt(v) -> str:
    if v is None or v == "":
        return "-"
    if isinstance(v, float):
        if math.isclose(v, round(v)) and abs(v) < 1e15:
            return f"{int(round(v)):,}"
        return f"{v:,.4f}".rstrip("0").rstrip(".")
    return f"{v:,}" if isinstance(v, int) else str(v)


# ---------------------------------------------------------------------------
# chart
# ---------------------------------------------------------------------------


def cmd_chart(src: Path, args) -> dict:
    log = Log()
    src = _to_xlsx(src) if src.suffix.lower() == ".xls" else src
    headers, rows = read_table(src, args.sheet)
    if not headers:
        raise OfficeError(f"{src.name} 是空表。")
    rows = _require_same_width(headers, rows, src.name)

    kind = (args.type or "bar").lower()
    if kind not in ("bar", "line", "pie"):
        raise OfficeError("--type 只支持 bar / line / pie。")

    xi = _pick_col(headers, args.x, "--x 分类列")
    ycols = [_pick_col(headers, y, "--y 数值列") for y in (args.y or [])]
    if not ycols:
        for i in range(len(headers)):
            if i == xi:
                continue
            vals = [r[i] for r in rows if str(r[i]).strip()]
            if vals and all(
                re.match(r"^-?[\d,]+(\.\d+)?$", str(v).strip()) for v in vals
            ):
                ycols.append(i)
        if not ycols:
            raise OfficeError(
                "没找到数值列，用 --y 明确指定。现有列：" + "、".join(headers[:20])
            )
        log.info(f"自动选中数值列：{'、'.join(headers[i] for i in ycols)}")

    name = args.name or f"{src.stem}-图表"
    dest = out_file(args.out, f"{safe_name(name)}.xlsx", args.outdir)
    data_sheet = safe_name(args.sheet or src.stem)

    if args.into:
        wb = load_workbook(str(args.into))
        if data_sheet in wb.sheetnames:
            ws = wb[data_sheet]
        else:
            ws = wb.create_sheet(data_sheet)
            ws.append([str(h) for h in headers])
            for r in rows:
                ws.append([_cellable(v) for v in r])
        for c in ws[1]:
            c.fill = HEADER_FILL
            c.font = HEADER_FONT
        autofit(ws, headers, rows)
        final = Path(args.into) if args.inplace else dest
        if not args.inplace:
            ensure_dir(dest.parent)
        log.info(f"往 {Path(args.into).name} 的「{data_sheet}」表加图")
    else:
        wb = Workbook()
        wb.remove(wb.active)
        ws = wb.create_sheet(data_sheet)
        ws.append([str(h) for h in headers])
        for r in rows:
            ws.append([_cellable(v) for v in r])
        for c in ws[1]:
            c.fill = HEADER_FILL
            c.font = HEADER_FONT
        ws.freeze_panes = "A2"
        autofit(ws, headers, rows)
        final = dest

    n = len(rows)
    if n == 0:
        raise OfficeError("表里没有数据行，画不出图。")

    if kind == "pie":
        ch = PieChart()
    elif kind == "line":
        ch = LineChart()
    else:
        ch = BarChart()
        ch.type = "col"
    ch.title = args.title or f"{headers[xi]} 对比"
    ch.height = float(args.height or 9)
    ch.width = float(args.width_chart or 17)
    ch.style = 10
    if args.stacked and kind in ("bar", "line"):
        ch.grouping = "stacked"
        ch.overlap = 100

    min_col, max_col = min(ycols) + 1, max(ycols) + 1
    ch.add_data(
        Reference(ws, min_col=min_col, max_col=max_col, min_row=1, max_row=n + 1),
        titles_from_data=True,
    )
    ch.set_categories(Reference(ws, min_col=xi + 1, min_row=2, max_row=n + 1))
    anchor = f"{get_column_letter(max(max_col, xi + 1) + 2)}2"
    ws.add_chart(ch, anchor)

    ensure_dir(final.parent)
    wb.save(str(final))
    return {
        "outputs": [str(final)],
        "summary": f"{kind} 图已写入 {final.name}（{n} 个分类 × {len(ycols)} 个系列）",
    }


# ---------------------------------------------------------------------------
# style
# ---------------------------------------------------------------------------


def cmd_style(src: Path, args) -> dict:
    log = Log()
    src = _to_xlsx(src) if src.suffix.lower() == ".xls" else src
    name = args.name or src.stem
    dest = out_file(args.out, f"{safe_name(name)}-美化.xlsx", args.outdir)
    # 复制原件再原地改，能保住公式、批注、多工作表
    if src.suffix.lower() in XLSX_EXT:
        ensure_dir(Path(dest).parent)
        shutil.copyfile(src, dest)
        wb = load_workbook(str(dest))
    else:
        headers, rows = read_table(src, args.sheet)
        write_xlsx(dest, [(src.stem, headers, rows)])
        wb = load_workbook(str(dest))

    targets = (
        [wb[args.sheet]] if args.sheet and args.sheet in wb.sheetnames else wb.worksheets
    )
    touched = 0
    for ws in targets:
        if ws.max_row < 1:
            continue
        if args.header is not False:
            for c in ws[1]:
                if c.value is None:
                    continue
                c.fill = HEADER_FILL
                c.font = HEADER_FONT
                c.alignment = Alignment(
                    vertical="center", horizontal=args.header_align or "left"
                )
                c.border = BORDER
            ws.row_dimensions[1].height = args.row_height or 22
            if args.freeze:
                ws.freeze_panes = "A2"
            if args.filter and ws.max_row > 1:
                ws.auto_filter.ref = (
                    f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"
                )
        if args.borders:
            for row in ws.iter_rows(
                min_row=1, max_row=ws.max_row, max_col=ws.max_column
            ):
                for c in row:
                    c.border = BORDER
        if args.width:
            _fit_existing(ws)
        if args.zebra:
            fill = PatternFill("solid", fgColor="FAFBFD")
            for i, row in enumerate(
                ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=ws.max_column)
            ):
                if i % 2 == 0:
                    for c in row:
                        if c.fill is None or c.fill.fgColor.rgb in (None, "00000000"):
                            c.fill = fill
        touched += 1

    wb.save(str(dest))
    log.info(f"处理 {touched} 张工作表")
    return {
        "outputs": [str(dest)],
        "summary": f"{touched} 张表已套样式",
    }


def _fit_existing(ws):
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        w = 8
        for c in list(col)[:400]:
            if c.value is None:
                continue
            w = max(w, _disp_width(str(c.value)))
        ws.column_dimensions[letter].width = min(w + 2, 48)
