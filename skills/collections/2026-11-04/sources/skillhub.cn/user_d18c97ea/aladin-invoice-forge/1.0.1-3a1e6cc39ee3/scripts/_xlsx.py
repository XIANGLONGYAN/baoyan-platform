#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阿拉丁·Excel 数据工坊 —— 零依赖 xlsx/csv/tsv 读写共享库。

仅用 Python 标准库（zipfile / xml.etree / csv / re），不依赖 openpyxl/pandas，
可离线运行。支持：
  - read_xlsx(path)  : 读取 .xlsx 全部工作表 -> [{"name", "rows"[[cell,...]]}]
  - read_table(path) : 按扩展名自动读取 xlsx/csv/tsv
  - write_xlsx(path, sheets) : 写出最小合法 .xlsx（可被本库与 Excel/WPS 打开）
  - col_letter(i) / col_index(letter) : 列号与字母互转
"""
import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

# ---- 列号 <-> 字母 -----------------------------------------------------------

def col_letter(idx):
    """0-based 列号 -> Excel 列字母（0->A, 25->Z, 26->AA）。"""
    s = ""
    idx += 1
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        s = chr(65 + rem) + s
    return s


def col_index(letter):
    """Excel 列字母 -> 0-based 列号（A->0）。"""
    n = 0
    for ch in letter:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
    return n - 1


def _strip_ns(tag):
    return tag.split("}", 1)[-1] if "}" in tag else tag


# Excel 日期序列号 -> 文本（1900 日期系统，含著名的 1900 闰年 bug 兼容）
_EXCEL_EPOCH = datetime(1899, 12, 30)


def _serial_to_date(val):
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if f <= 0:
        return None
    try:
        dt = _EXCEL_EPOCH + timedelta(days=f)
    except OverflowError:
        return None
    if f == int(f):
        return dt.strftime("%Y-%m-%d")
    return dt.strftime("%Y-%m-%d %H:%M:%S")


# ---- 读取 xlsx --------------------------------------------------------------

def read_xlsx(path):
    """读取 .xlsx，返回 [{"name": 工作表名, "rows": [[单元格文本,...], ...]}]。"""
    sheets = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())

        # 1) 共享字符串
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root:
                if _strip_ns(si.tag) != "si":
                    continue
                shared.append(_read_si_text(si))

        # 2) 样式：识别哪些 numFmt 是日期，用于把序列号还原成日期
        date_style_ids = _read_date_styles(z, names)

        # 3) 工作簿 -> 表名与 r:id
        wb_sheets = []  # [(name, rid)]
        if "xl/workbook.xml" in names:
            root = ET.fromstring(z.read("xl/workbook.xml"))
            for el in root.iter():
                if _strip_ns(el.tag) == "sheet":
                    nm = el.attrib.get("name", "Sheet")
                    rid = None
                    for k, v in el.attrib.items():
                        if _strip_ns(k) == "id" or k.endswith("}id"):
                            rid = v
                    wb_sheets.append((nm, rid))

        # 4) rels: r:id -> target 文件
        rid_target = {}
        if "xl/_rels/workbook.xml.rels" in names:
            root = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for rel in root:
                rid_target[rel.attrib.get("Id")] = rel.attrib.get("Target", "")

        # 5) 逐表读取
        def _resolve(target):
            t = target.lstrip("/")
            if t.startswith("xl/"):
                return t
            return "xl/" + t

        ordered = []
        for nm, rid in wb_sheets:
            tgt = rid_target.get(rid)
            if tgt:
                ordered.append((nm, _resolve(tgt)))
        if not ordered:  # 兜底：直接找 worksheets 目录
            for fn in sorted(names):
                if fn.startswith("xl/worksheets/") and fn.endswith(".xml"):
                    ordered.append((fn.rsplit("/", 1)[-1][:-4], fn))

        for nm, fn in ordered:
            if fn not in names:
                continue
            rows = _read_worksheet(z.read(fn), shared, date_style_ids)
            sheets.append({"name": nm, "rows": rows})
    return sheets


def _read_si_text(si):
    """读取 sharedStrings 的一个 <si>，拼接所有 <t>（含富文本 run）。"""
    parts = []
    for t in si.iter():
        if _strip_ns(t.tag) == "t" and t.text:
            parts.append(t.text)
    return "".join(parts)


def _read_date_styles(z, names):
    """返回被判定为日期格式的 cellXfs 索引集合。"""
    date_ids = set()
    if "xl/styles.xml" not in names:
        return date_ids
    try:
        root = ET.fromstring(z.read("xl/styles.xml"))
    except ET.ParseError:
        return date_ids
    # 内置日期 numFmtId：14-22, 45-47 等
    builtin_date = set(range(14, 23)) | {27, 28, 29, 30, 31, 36, 45, 46, 47, 50, 57, 58}
    custom_date = set()
    for el in root.iter():
        if _strip_ns(el.tag) == "numFmt":
            code = el.attrib.get("formatCode", "").lower()
            fid = el.attrib.get("numFmtId")
            if fid and any(tok in code for tok in ("yy", "mm", "dd", "y-m", "m/d", "h:m")):
                try:
                    custom_date.add(int(fid))
                except ValueError:
                    pass
    idx = 0
    for el in root.iter():
        if _strip_ns(el.tag) == "cellXfs":
            for xf in el:
                if _strip_ns(xf.tag) != "xf":
                    continue
                try:
                    nf = int(xf.attrib.get("numFmtId", "0"))
                except ValueError:
                    nf = 0
                if nf in builtin_date or nf in custom_date:
                    date_ids.add(idx)
                idx += 1
            break
    return date_ids


def _read_worksheet(data, shared, date_style_ids):
    root = ET.fromstring(data)
    rows_by_index = {}
    max_col = 0
    for row_el in root.iter():
        if _strip_ns(row_el.tag) != "row":
            continue
        try:
            r_idx = int(row_el.attrib.get("r", "0")) - 1
        except ValueError:
            r_idx = len(rows_by_index)
        cells = {}
        for c in row_el:
            if _strip_ns(c.tag) != "c":
                continue
            ref = c.attrib.get("r", "")
            m = re.match(r"([A-Z]+)(\d+)", ref)
            c_idx = col_index(m.group(1)) if m else len(cells)
            t = c.attrib.get("t", "")
            s = c.attrib.get("s")
            val = ""
            v_el = None
            is_el = None
            for child in c:
                tag = _strip_ns(child.tag)
                if tag == "v":
                    v_el = child
                elif tag == "is":
                    is_el = child
            if t == "s" and v_el is not None and v_el.text is not None:
                try:
                    val = shared[int(v_el.text)]
                except (ValueError, IndexError):
                    val = ""
            elif t == "inlineStr" and is_el is not None:
                val = _read_si_text(is_el)
            elif t in ("str",) and v_el is not None:
                val = v_el.text or ""
            elif t == "b" and v_el is not None:
                val = "TRUE" if (v_el.text or "0") == "1" else "FALSE"
            elif v_el is not None and v_el.text is not None:
                raw = v_el.text
                # 日期样式还原
                if s is not None:
                    try:
                        if int(s) in date_style_ids:
                            d = _serial_to_date(raw)
                            if d:
                                val = d
                                cells[c_idx] = val
                                max_col = max(max_col, c_idx)
                                continue
                    except ValueError:
                        pass
                val = raw
            cells[c_idx] = val
            max_col = max(max_col, c_idx)
        rows_by_index[r_idx] = cells

    if not rows_by_index:
        return []
    n_rows = max(rows_by_index) + 1
    n_cols = max_col + 1
    out = []
    for i in range(n_rows):
        cells = rows_by_index.get(i, {})
        out.append([cells.get(j, "") for j in range(n_cols)])
    # 去除尾部全空行
    while out and all((x == "" or x is None) for x in out[-1]):
        out.pop()
    return out


# ---- 读取 csv / tsv ---------------------------------------------------------

def read_table(path):
    """按扩展名读取 xlsx/csv/tsv，统一返回 sheets 结构。"""
    low = path.lower()
    if low.endswith(".xlsx"):
        return read_xlsx(path)
    delim = "\t" if low.endswith((".tsv", ".tab")) else ","
    rows = []
    # 尝试 utf-8-sig，失败回退 gbk
    for enc in ("utf-8-sig", "gbk", "latin-1"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                rows = [list(r) for r in csv.reader(f, delimiter=delim)]
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    while rows and all((x == "" or x is None) for x in rows[-1]):
        rows.pop()
    name = path.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return [{"name": name or "Sheet1", "rows": rows}]


# ---- 写出最小 xlsx ----------------------------------------------------------

def _xml_escape(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _is_number(v):
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return True
    if not isinstance(v, str):
        return False
    s = v.strip()
    if s == "":
        return False
    try:
        float(s)
        # 排除前导 0 的编号（如 007）保持文本
        if len(s) > 1 and s[0] == "0" and s[1] not in ".eE":
            return False
        return True
    except ValueError:
        return False


def write_xlsx(path, sheets):
    """写出最小合法 xlsx。sheets=[{"name","rows"[[...]]}]。数字自动按数值写。"""
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    )
    for i in range(len(sheets)):
        content_types += (
            f'<Override PartName="/xl/worksheets/sheet{i+1}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
    content_types += "</Types>"

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )

    wb_sheets_xml = ""
    wb_rels_xml = ""
    for i, sh in enumerate(sheets):
        nm = _xml_escape(sh.get("name", f"Sheet{i+1}"))[:31] or f"Sheet{i+1}"
        wb_sheets_xml += f'<sheet name="{nm}" sheetId="{i+1}" r:id="rId{i+1}"/>'
        wb_rels_xml += (
            f'<Relationship Id="rId{i+1}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{i+1}.xml"/>'
        )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{wb_sheets_xml}</sheets></workbook>'
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{wb_rels_xml}</Relationships>'
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", workbook_xml)
        z.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        for i, sh in enumerate(sheets):
            z.writestr(f"xl/worksheets/sheet{i+1}.xml", _sheet_xml(sh.get("rows", [])))


def _sheet_xml(rows):
    body = []
    for r_i, row in enumerate(rows):
        cells = []
        for c_i, val in enumerate(row):
            ref = f"{col_letter(c_i)}{r_i+1}"
            if val is None or val == "":
                continue
            if _is_number(val):
                cells.append(f'<c r="{ref}"><v>{_xml_escape(val)}</v></c>')
            else:
                cells.append(
                    f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">'
                    f'{_xml_escape(val)}</t></is></c>'
                )
        body.append(f'<row r="{r_i+1}">' + "".join(cells) + "</row>")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData>' + "".join(body) + '</sheetData></worksheet>'
    )
