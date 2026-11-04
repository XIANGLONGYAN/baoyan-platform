# -*- coding: utf-8 -*-
"""
build_advisor_ranking.py — 找导师技能建表脚本
从 JSON 数据生成三工作表导师推荐 Excel（商务蓝样式、冻结表头、自动筛选、长文本换行）。

用法:
    python build_advisor_ranking.py <input.json> <output.xlsx>

input.json 格式:
{
  "title": "XX大学XX方向导师 Top10 推荐榜（保研参考）",
  "top": {
    "sheet_name": "Top10推荐榜",
    "headers": ["排名", "姓名", ...],
    "widths":  [6, 10, ...],
    "center_cols": [1, 2, 3],
    "star_col": 3,
    "rows": [[...], ...]
  },
  "alternates": {                      // 可省略
    "sheet_name": "备选池",
    "headers": [...], "widths": [...], "center_cols": [1],
    "title_row": "备选池：同样值得套磁的导师",
    "rows": [[...], ...]
  },
  "notes": ["说明标题", "正文...", ...] // 可省略；每个字符串一行，写入"说明与来源"sheet
}
"""
import json
import sys

try:
    import openpyxl
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "openpyxl>=3.1.0"])
    import openpyxl

from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


def xl_color(css_hex: str) -> str:
    value = css_hex.removeprefix("#").upper()
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB, got: {css_hex}")
    return "FF" + value


XL_HEADER = xl_color("#4472C4")
XL_TITLE = xl_color("#2F5597")
XL_BAND = xl_color("#F2F7FB")
XL_BORDER = xl_color("#BFBFBF")

THIN = Side(style="thin", color=XL_BORDER)
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
F_TITLE = Font(name="微软雅黑", size=14, bold=True, color="FFFFFFFF")
F_HEAD = Font(name="微软雅黑", size=10, bold=True, color="FFFFFFFF")
F_BODY = Font(name="微软雅黑", size=10, color="FF1A1A1A")
F_STAR = Font(name="微软雅黑", size=10, bold=True, color="FFC000")
A_CTR = Alignment(horizontal="center", vertical="center", wrap_text=True)
A_LEFT = Alignment(horizontal="left", vertical="top", wrap_text=True)


def fill(color):
    return PatternFill("solid", fgColor=color)


def build_table_sheet(ws, cfg, main_title=None):
    headers = cfg["headers"]
    widths = cfg["widths"]
    rows = cfg["rows"]
    center_cols = set(cfg.get("center_cols", []))
    star_col = cfg.get("star_col")

    start = 1
    if main_title or cfg.get("title_row"):
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        c = ws.cell(row=1, column=1, value=main_title or cfg["title_row"])
        c.font = F_TITLE
        c.alignment = A_CTR
        for col in range(1, len(headers) + 1):
            ws.cell(row=1, column=col).fill = fill(XL_TITLE)
        ws.row_dimensions[1].height = 30
        start = 2

    for j, h in enumerate(headers, start=1):
        cell = ws.cell(row=start, column=j, value=h)
        cell.font = F_HEAD
        cell.fill = fill(XL_HEADER)
        cell.alignment = A_CTR
        cell.border = BORDER
    ws.row_dimensions[start].height = 24

    for i, row in enumerate(rows):
        r = start + 1 + i
        for j, v in enumerate(row, start=1):
            cell = ws.cell(row=r, column=j, value=v)
            cell.font = F_STAR if (star_col and j == star_col) else F_BODY
            cell.alignment = A_CTR if j in center_cols else A_LEFT
            cell.border = BORDER
            if i % 2 == 1:
                cell.fill = fill(XL_BAND)

    for j, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(j)].width = w

    ws.freeze_panes = ws.cell(row=start + 1, column=2).coordinate
    ws.auto_filter.ref = f"A{start}:{get_column_letter(len(headers))}{start + len(rows)}"


def build_notes_sheet(ws, notes):
    ws.column_dimensions["A"].width = 110
    for r, text in enumerate(notes, start=1):
        cell = ws.cell(row=r, column=1, value=text)
        is_head = text and (r == 1 or text[:2] in ("一、", "二、", "三、", "四、", "五、", "六、"))
        cell.font = Font(name="微软雅黑", size=12 if is_head else 10, bold=is_head, color="FF1A1A1A")
        cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        if text:
            ws.row_dimensions[r].height = max(18, 16 * (1 + (len(text) // 55)))


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        data = json.load(f)

    wb = openpyxl.Workbook()
    wb.properties.title = data["title"]

    ws1 = wb.active
    ws1.title = data["top"].get("sheet_name", "TopN推荐榜")[:31]
    build_table_sheet(ws1, data["top"], main_title=data["title"])

    if data.get("alternates", {}).get("rows"):
        ws2 = wb.create_sheet(data["alternates"].get("sheet_name", "备选池")[:31])
        build_table_sheet(ws2, data["alternates"])

    if data.get("notes"):
        ws3 = wb.create_sheet("说明与来源")
        build_notes_sheet(ws3, data["notes"])

    wb.save(sys.argv[2])
    print("saved:", sys.argv[2])


if __name__ == "__main__":
    main()
