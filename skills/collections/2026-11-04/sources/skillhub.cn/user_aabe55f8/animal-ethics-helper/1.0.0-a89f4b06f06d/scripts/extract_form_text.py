"""临时工具：提取 docx/docm 全文（段落 + 表格），用于审查已有申请表。
用法: python _extract_docx_text.py <file.docx> [out.txt]
"""
import os
import sys
import tempfile
import zipfile

MACRO_CT = "application/vnd.ms-word.document.macroEnabled.main+xml"
STD_CT = ("application/vnd.openxmlformats-officedocument"
          ".wordprocessingml.document.main+xml")


def normalize_docx(src):
    """把 .docm / 被改名的文档归一化为 python-docx 可识别的 .docx。"""
    with zipfile.ZipFile(src) as z:
        if "[Content_Types].xml" not in z.namelist():
            return src
        ct = z.read("[Content_Types].xml").decode("utf-8")
        if MACRO_CT not in ct:
            return src
        ct = ct.replace(MACRO_CT, STD_CT)
        items = {n: z.read(n) for n in z.namelist()}
    fd, tmp = tempfile.mkstemp(suffix=".docx")
    os.close(fd)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
        for n, data in items.items():
            out.writestr(n, ct.encode("utf-8") if n == "[Content_Types].xml" else data)
    return tmp


from docx import Document  # noqa: E402
from docx.table import Table  # noqa: E402
from docx.text.paragraph import Paragraph  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402


def iter_block_items(parent):
    body = parent.element.body
    for child in body.iterchildren():
        if child.tag == qn('w:p'):
            yield Paragraph(child, parent)
        elif child.tag == qn('w:tbl'):
            yield Table(child, parent)


def extract(src):
    tmp = normalize_docx(src)
    try:
        doc = Document(tmp)
        lines = []
        ti = 0
        for block in iter_block_items(doc):
            if isinstance(block, Paragraph):
                t = block.text.rstrip()
                if t.strip():
                    lines.append(t)
            else:
                ti += 1
                lines.append("\n===== 表格 %d =====" % ti)
                for row in block.rows:
                    cells = []
                    seen = set()
                    for c in row.cells:
                        if c._tc in seen:
                            continue
                        seen.add(c._tc)
                        cells.append(c.text.replace("\n", " / ").strip())
                    lines.append(" | ".join(cells))
                lines.append("===== 表格结束 =====\n")
        return "\n".join(lines)
    finally:
        if tmp != src:
            try:
                os.remove(tmp)
            except OSError:
                pass


def main():
    src = sys.argv[1]
    out = extract(src)
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            f.write(out)
        print("written: %s (%d chars)" % (sys.argv[2], len(out)))
    else:
        print(out)


if __name__ == "__main__":
    main()
