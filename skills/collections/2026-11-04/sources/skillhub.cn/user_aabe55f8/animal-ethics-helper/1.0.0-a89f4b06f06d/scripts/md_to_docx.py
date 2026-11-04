"""把 Markdown 申请表草稿转换为 .docx，并把占位符标红。

特性：
  - 支持 # / ## / ### 标题
  - 支持 Markdown 表格（| a | b |），用 Table Grid 边框
  - 支持 **加粗** 与无序列表（- 或 *）
  - 所有 【待填：...】 与 【待核实：...】 自动标红，一眼看出哪些还没填

用法：
    python md_to_docx.py 输入.md 输出.docx
"""
import re
import sys

from docx import Document
from docx.shared import Pt, RGBColor
from docx.oxml.ns import qn

RED = RGBColor(0xC0, 0x00, 0x00)
EAST_ASIA_FONT = "宋体"  # 中文回退字体


def add_runs(paragraph, text, bold_all=False):
    """把一段文本拆成普通 / 加粗 / 标红 三类 run。"""
    parts = re.split(r'(【[^】]*】)', text)
    for part in parts:
        if not part:
            continue
        if part.startswith("【") and part.endswith("】"):
            run = paragraph.add_run(part)
            run.font.color.rgb = RED
            if bold_all:
                run.bold = True
            continue
        for sub in re.split(r'(\*\*[^*]+\*\*)', part):
            if not sub:
                continue
            if sub.startswith("**") and sub.endswith("**"):
                paragraph.add_run(sub[2:-2]).bold = True
            else:
                run = paragraph.add_run(sub)
                if bold_all:
                    run.bold = True


def is_table_row(line):
    s = line.strip()
    return s.startswith("|") and s.endswith("|")


def is_sep_row(line):
    return bool(re.match(r"^\s*\|?[\s:|-]+\|?\s*$", line)) and "-" in line


def is_hr(line):
    """Markdown 水平线：--- / *** / ___（单独成行）。"""
    s = line.strip()
    return bool(re.fullmatch(r"[-*_]{3,}", s))


def set_east_asia(style, font_name=EAST_ASIA_FONT):
    """为样式设置东亚字体，保证中文不乱码、不落回默认西文字体。"""
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), font_name)


def main():
    if len(sys.argv) != 3:
        sys.stderr.write("用法: python md_to_docx.py 输入.md 输出.docx\n")
        sys.exit(1)

    src, dst = sys.argv[1], sys.argv[2]
    with open(src, encoding="utf-8") as f:
        lines = f.read().splitlines()

    doc = Document()
    # 全局字体（中文友好）
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    set_east_asia(style)

    i, n = 0, len(lines)
    while i < n:
        line = lines[i].rstrip()

        # 空行
        if not line.strip():
            i += 1
            continue

        # 水平线（--- 等）：跳过，不输出字面文本
        if is_hr(line):
            i += 1
            continue

        # 标题
        if line.startswith("### "):
            doc.add_heading(line[4:].strip(), level=3)
            i += 1
            continue
        if line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=2)
            i += 1
            continue
        if line.startswith("# "):
            doc.add_heading(line[2:].strip(), level=1)
            i += 1
            continue

        # 表格块
        if is_table_row(line):
            block = []
            while i < n and is_table_row(lines[i]):
                block.append(lines[i])
                i += 1
            rows = [r.strip().strip("|").split("|") for r in block if not is_sep_row(r)]
            if not rows:
                continue
            ncol = max(len(r) for r in rows)
            table = doc.add_table(rows=0, cols=ncol)
            table.style = "Table Grid"
            for ri, r in enumerate(rows):
                cells = table.add_row().cells
                for ci in range(ncol):
                    val = r[ci].strip() if ci < len(r) else ""
                    para = cells[ci].paragraphs[0]
                    # 首行为表头，加粗
                    add_runs(para, val, bold_all=(ri == 0))
            continue

        # 无序列表
        m = re.match(r"^[-*]\s+(.*)$", line)
        if m:
            p = doc.add_paragraph(style="List Bullet")
            add_runs(p, m.group(1).strip())
            i += 1
            continue

        # 普通段落
        p = doc.add_paragraph()
        add_runs(p, line.strip())
        i += 1

    doc.save(dst)
    print(f"已生成：{dst}")


if __name__ == "__main__":
    main()
