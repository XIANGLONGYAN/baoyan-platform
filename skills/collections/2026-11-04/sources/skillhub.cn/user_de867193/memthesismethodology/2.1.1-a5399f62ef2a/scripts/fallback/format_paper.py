#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
format_paper.py — Markdown 转 Word(docx) 精简版（fallback）
用途：当没有 paper-formatting skill 时，用本脚本把 markdown 初稿转成 docx。

用法：
    python scripts/fallback/format_paper.py --input draft.md --output thesis.docx

    # 按你学校的规范指定页面与字体（推荐：数值照抄学校下发文件）
    # ⚠️ 下例数值取自南大《附件4》模板（上下 2.54 / 左右 3.17），别校必须替换成自己学校的值
    python scripts/fallback/format_paper.py --input draft.md --output thesis.docx \\
        --margin-top 2.54 --margin-bottom 2.54 --margin-left 3.17 --margin-right 3.17 \\
        --cn-font 仿宋 --en-font "Times New Roman" --font-size 12

支持：标题(#/##/###)、正文、列表(-)、表格(| |)、粗体(**text**)
限制：不支持复杂公式/图片自动嵌入（图片需后续手动插入或引用路径）

⚠️ 格式以你学校为准（三条提醒，别踩）：
    1. 不传 --margin-* 时**不设置页边距**（保持 Word 默认）。**注意**：南大《附件4》模板的
       页边距恰好就是上下 2.54 / 左右 3.17 —— 与 Word 空白文档的默认值**相同**，所以
       "边距等于默认值"并不等于"没套模板"；其他学校则可能完全不同。
       **判断依据一律是学校下发的模板文件本身，不是"像不像默认值"。**
    2. 不传 --cn-font 时**不设置字体**。各校要求不同（有的宋体、有的仿宋），
       请按学校模板设置，或用参数显式传入。
    3. 表格按全框线（Table Grid）输出，**交稿前须按学校要求改为三线表**。
    学校格式要求填一页即可复用：references/学校格式规范采集单.md

依赖：python-docx（如无：pip install python-docx）
"""
import argparse
import re
import sys

def md_to_docx(md_path, docx_path, margins=None, cn_font=None, en_font=None, font_size=None):
    try:
        from docx import Document
        from docx.shared import Pt, Cm
        from docx.oxml.ns import qn
        from docx.enum.text import WD_ALIGN_PARAGRAPH
    except ImportError:
        print("[缺少依赖] python-docx")
        print("  用途：生成 / 改写 .docx 排版")
        print("  安装：pip install python-docx")
        print("  或  ：python scripts/install_deps.py --install    # 一次把常用依赖装齐")
        sys.exit(2)

    doc = Document()

    # 页边距：只在显式给出时才设置。
    # ⚠️ 故意不给默认值 —— 各校规定不同：南大《附件4》模板恰好是上下 2.54 / 左右 3.17
    #    （与 Word 空白文档默认值相同），别校可能完全不同。写死任一个值都会让学生
    #    误以为"这就是规范"。要判断有没有套模板，只能拿学校下发的模板文件逐项比对。
    if margins and any(v is not None for v in margins):
        for section in doc.sections:
            if margins[0] is not None:
                section.top_margin = Cm(margins[0])
            if margins[1] is not None:
                section.bottom_margin = Cm(margins[1])
            if margins[2] is not None:
                section.left_margin = Cm(margins[2])
            if margins[3] is not None:
                section.right_margin = Cm(margins[3])

    def apply_font(run):
        """套用中西文字体。中文字体必须写 w:eastAsia，否则 Word 不认。"""
        rPr = run._element.get_or_add_rPr()
        rFonts = rPr.get_or_add_rFonts()
        if en_font:
            rFonts.set(qn("w:ascii"), en_font)
            rFonts.set(qn("w:hAnsi"), en_font)
        if cn_font:
            rFonts.set(qn("w:eastAsia"), cn_font)
        if font_size:
            run.font.size = Pt(font_size)

    with open(md_path, encoding="utf-8") as f:
        lines = f.readlines()

    i = 0
    in_table = False
    table_rows = []

    def add_paragraph_with_bold(p, text):
        # 处理 **bold** 标记
        parts = re.split(r"(\*\*.*?\*\*)", text)
        for part in parts:
            if part.startswith("**") and part.endswith("**"):
                run = p.add_run(part[2:-2])
                run.bold = True
            else:
                p.add_run(part)

    while i < len(lines):
        line = lines[i].rstrip("\n")

        # 表格
        if line.startswith("|") and "|" in line[1:]:
            cells = [c.strip() for c in line.strip("|").split("|")]
            table_rows.append(cells)
            i += 1
            # 跳过分隔行 |---|
            if i < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i].strip()):
                i += 1
            in_table = True
            continue
        elif in_table and table_rows:
            # 表格结束，写入
            ncols = max(len(r) for r in table_rows)
            table = doc.add_table(rows=len(table_rows), cols=ncols)
            table.style = "Table Grid"
            for ri, row in enumerate(table_rows):
                for ci in range(ncols):
                    cell_text = row[ci] if ci < len(row) else ""
                    table.cell(ri, ci).text = cell_text
            doc.add_paragraph()
            table_rows = []
            in_table = False

        # 标题
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            level = len(m.group(1))
            text = m.group(2)
            h = doc.add_heading(level=level if level <= 4 else 4)
            add_paragraph_with_bold(h, text)
            i += 1
            continue

        # 列表
        m = re.match(r"^\s*[-*]\s+(.*)$", line)
        if m:
            p = doc.add_paragraph(style="List Bullet")
            add_paragraph_with_bold(p, m.group(1))
            i += 1
            continue

        # 空行
        if not line.strip():
            i += 1
            continue

        # 普通段落
        p = doc.add_paragraph()
        add_paragraph_with_bold(p, line)
        i += 1

    # 处理文件末尾残留表格
    if table_rows:
        ncols = max(len(r) for r in table_rows)
        table = doc.add_table(rows=len(table_rows), cols=ncols)
        table.style = "Table Grid"
        for ri, row in enumerate(table_rows):
            for ci in range(ncols):
                cell_text = row[ci] if ci < len(row) else ""
                table.cell(ri, ci).text = cell_text

    # 字体：只在显式给出时才统一套用（各校要求不同，不做默认）
    if cn_font or en_font or font_size:
        for p in doc.paragraphs:
            for r in p.runs:
                apply_font(r)
        for t in doc.tables:
            for row in t.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        for r in p.runs:
                            apply_font(r)

    doc.save(docx_path)
    print(f"[OK] 已生成: {docx_path}")
    print("     ⚠️ 页面/字体/表格样式请按**你学校**下发的模板核对（本脚本不做学校判断）。")
    print("        学校格式要求填一页即可复用: references/学校格式规范采集单.md")

def main(argv=None):
    parser = argparse.ArgumentParser(description="Markdown 转 docx（fallback）")
    parser.add_argument("--input", required=True, help="输入 markdown 路径")
    parser.add_argument("--output", required=True, help="输出 docx 路径")
    parser.add_argument("--margin-top", type=float, default=None, help="上边距 cm（按你学校规范填；不填=不改页面）")
    parser.add_argument("--margin-bottom", type=float, default=None, help="下边距 cm")
    parser.add_argument("--margin-left", type=float, default=None, help="左边距 cm")
    parser.add_argument("--margin-right", type=float, default=None, help="右边距 cm")
    parser.add_argument("--cn-font", default=None, help="中文字体（如 仿宋 / 宋体；按你学校规范填）")
    parser.add_argument("--en-font", default=None, help="英文与数字字体（通常 Times New Roman）")
    parser.add_argument("--font-size", type=float, default=None, help="正文字号 pt（小四=12）")
    args = parser.parse_args(argv)
    md_to_docx(
        args.input,
        args.output,
        margins=(args.margin_top, args.margin_bottom, args.margin_left, args.margin_right),
        cn_font=args.cn_font,
        en_font=args.en_font,
        font_size=args.font_size,
    )
    return 0

if __name__ == "__main__":
    sys.exit(main())
