#!/usr/bin/env python3
"""文字模块（.docx / .doc）。

七条机制化命令：

    new        从 Markdown / 纯文本生成 docx
    merge      多份 docx 合成一份
    split      按标题级别拆成多份
    replace    批量查找替换
    info       读结构：字数、大纲、表格、图片
    watermark  加文字水印
    export     导出 md / txt / html / pdf

几条贯穿全模块的设计取舍，先讲清楚：

* **合并与拆分都走 XML 级搬运**，不是「把文字抄一遍」。图片、样式、表格、
  页眉页脚都跟着走。抄文字的做法会在第一张配图上就露馅。
* **拆分的实现是「复制原件再删掉不属于本段的内容」**，所以拆出来的每一份
  都还保留着原件的版式，而不是一堆裸文字。
* **PDF 不自己画**。LibreOffice 在就用它（保真），没有就转 HTML 交无头
  Chrome 打印。python-docx 造不出 PDF，硬造只会得到一堆错位。
"""

from __future__ import annotations

import base64
import copy
import io
import json
import re
import shutil
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Pt, RGBColor, Cm
from docx.table import Table
from docx.text.paragraph import Paragraph

import convert as CV
import mdlite
from common import Log, OfficeError, ensure_dir, out_dir, out_file, safe_name

# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

BODY_FONT = "PingFang SC"       # macOS 自带；Windows 上会回落到下面那个
BODY_FONT_FALLBACK = "微软雅黑"
MONO_FONT = "Consolas"

_HEADING_STYLE = re.compile(r"^Heading\s*(\d)$|^标题\s*(\d)$")
_LIST_STYLE = re.compile(r"^List\s+(Bullet|Number)\s*(\d)?$", re.I)


def _set_font(run, name=None, size=None, *, bold=None, italic=None,
              underline=None, color=None):
    """统一设置 run 的字体，含中文字体（w:eastAsia）。

    只设 run.font.name 是没用的——中文走的是 eastAsia 那一支。
    """
    f = run.font
    if name:
        f.name = name
        rpr = run._element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.insert(0, rf)
        rf.set(qn("w:ascii"), name)
        rf.set(qn("w:hAnsi"), name)
        rf.set(qn("w:eastAsia"), name)
    if size is not None:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if italic is not None:
        f.italic = italic
    if underline is not None:
        f.underline = underline
    if color is not None:
        f.color.rgb = RGBColor.from_string(color)


def _style_or(doc, name: str, fallback: str = "Normal"):
    try:
        return doc.styles[name]
    except KeyError:
        return doc.styles[fallback]


def _add_runs(p, runs, *, size=None, name=None):
    """把 mdlite 的 run 列表写进段落。"""
    for r in runs or [{"text": ""}]:
        run = p.add_run(r.get("text", ""))
        _set_font(
            run,
            name=MONO_FONT if r.get("code") else name,
            size=size,
            bold=True if r.get("bold") else None,
            italic=True if r.get("italic") else None,
        )
    return p


def iter_block_items(parent):
    """按文档顺序同时吐出段落和表格。

    document.paragraphs 会把表格里的内容全部跳过、且打乱顺序，不能用来读结构。
    """
    from docx.document import Document as _Doc

    if isinstance(parent, _Doc):
        parent_elm = parent.element.body
    elif isinstance(parent, Table):
        parent_elm = parent._tbl
    elif hasattr(parent, "_tc"):
        parent_elm = parent._tc
    else:
        raise ValueError(f"不支持的类型：{type(parent)}")

    for child in parent_elm.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)


def _heading_level(p: Paragraph) -> int | None:
    try:
        sid = p.style.style_id or ""
        name = p.style.name or ""
    except Exception:
        return None
    for cand in (sid, name):
        m = _HEADING_STYLE.match(str(cand).strip())
        if m:
            return int(m.group(1) or m.group(2))
    # 大纲级别兜底：有些模板只设了 outlineLvl 没给样式名
    ppr = p._element.find(qn("w:pPr"))
    if ppr is not None:
        ol = ppr.find(qn("w:outlineLvl"))
        if ol is not None:
            try:
                lv = int(ol.get(qn("w:val")))
                if 0 <= lv <= 8:
                    return lv + 1
            except (TypeError, ValueError):
                pass
    return None


def _list_info(p: Paragraph):
    try:
        sid = str(p.style.style_id or "")
        name = str(p.style.name or "")
    except Exception:
        return None
    for cand in (sid, name):
        m = _LIST_STYLE.match(cand.strip())
        if m:
            return {
                "ordered": m.group(1).lower() == "number",
                "level": max(0, int(m.group(2) or 1) - 1),
            }
    return None


def _para_text(p: Paragraph) -> str:
    return "".join(node.text or "" for node in p._element.iter(qn("w:t")))


# ---------------------------------------------------------------------------
# 写：block -> docx
# ---------------------------------------------------------------------------


def _shade(el, fill: str):
    ppr = el.get_or_add_pPr() if hasattr(el, "get_or_add_pPr") else None
    if ppr is None:
        return
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    ppr.append(shd)


def _bottom_border(p: Paragraph, color: str = "D8DCE4"):
    ppr = p._element.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), color)
    bdr.append(bottom)
    ppr.append(bdr)


def write_blocks(doc: Document, blocks: list[dict], log: Log | None = None) -> None:
    """把 mdlite 的 block 列表写进文档。生成的正文骨架就在这里。"""
    for b in blocks:
        t = b["type"]

        if t == "heading":
            lv = max(1, min(6, int(b["level"])))
            p = doc.add_heading("", level=lv)
            _add_runs(p, b.get("runs") or [{"text": b["text"]}])

        elif t == "para":
            p = doc.add_paragraph()
            _add_runs(p, b.get("runs"))

        elif t == "list":
            ordered = bool(b.get("ordered"))
            lv = min(int(b.get("level", 0)), 2)
            base = "List Number" if ordered else "List Bullet"
            sname = base if lv == 0 else f"{base} {lv + 1}"
            st = _style_or(doc, sname, "List Bullet" if not ordered else "Normal")
            p = doc.add_paragraph(style=st)
            _add_runs(p, b.get("runs"))

        elif t == "code":
            for line in (b["text"] or "").split("\n"):
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.05
                run = p.add_run(line if line else " ")
                _set_font(run, name=MONO_FONT, size=9.5)
                _shade(p._element, "F6F7F9")

        elif t == "quote":
            p = doc.add_paragraph(style=_style_or(doc, "Quote", "Normal"))
            p.paragraph_format.left_indent = Cm(0.6)
            run = p.add_run(b["text"])
            _set_font(run, italic=True, color="4A5160")

        elif t == "hr":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(6)
            _bottom_border(p)

        elif t == "table":
            header = b.get("header") or []
            rows = b.get("rows") or []
            tbl = doc.add_table(rows=1, cols=max(1, len(header)))
            try:
                tbl.style = doc.styles["Table Grid"]
            except KeyError:
                pass
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            for i, cell_text in enumerate(header):
                cell = tbl.rows[0].cells[i]
                cell.text = ""
                run = cell.paragraphs[0].add_run(str(cell_text))
                _set_font(run, bold=True, size=10.5)
                _shade(cell._tc.get_or_add_tcPr(), "F2F5FA")
            for row in rows:
                cells = tbl.add_row().cells
                for i, cell_text in enumerate(row[: len(header)]):
                    cells[i].text = ""
                    run = cells[i].paragraphs[0].add_run(str(cell_text))
                    _set_font(run, size=10.5)
            doc.add_paragraph()

        elif t == "pagebreak":
            doc.add_page_break()


def _init_document(title: str | None = None) -> Document:
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(11)
    rpr = normal.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia"):
        rf.set(qn(attr), BODY_FONT)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.4

    for lv, size in ((1, 20), (2, 16), (3, 14), (4, 12.5)):
        try:
            st = doc.styles[f"Heading {lv}"]
            st.font.size = Pt(size)
            st.font.bold = True
            st.font.color.rgb = RGBColor.from_string("1F2430")
            srpr = st.element.get_or_add_rPr()
            srf = srpr.find(qn("w:rFonts"))
            if srf is None:
                srf = OxmlElement("w:rFonts")
                srpr.insert(0, srf)
            for attr in ("w:ascii", "w:hAnsi", "w:eastAsia"):
                srf.set(qn(attr), BODY_FONT)
        except KeyError:
            pass
    return doc


def _add_toc(doc: Document, depth: int = 3) -> None:
    """插入目录域。打开文档后按 F9 / 右键「更新域」才会出条目——这是 Word 的机制。"""
    p = doc.add_paragraph()
    r1 = p.add_run()
    fc = OxmlElement("w:fldChar")
    fc.set(qn("w:fldCharType"), "begin")
    r1._element.append(fc)

    r2 = p.add_run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f' TOC \\o "1-{max(1, min(depth, 6))}" \\h \\z \\u '
    r2._element.append(it)

    r3 = p.add_run()
    fs = OxmlElement("w:fldChar")
    fs.set(qn("w:fldCharType"), "separate")
    r3._element.append(fs)

    guide = p.add_run("【目录】在 Word / WPS 里按 F9 或右键「更新域」即可生成条目")
    _set_font(guide, size=10, color="9AA1AD", italic=True)

    r4 = p.add_run()
    fe = OxmlElement("w:fldChar")
    fe.set(qn("w:fldCharType"), "end")
    r4._element.append(fe)

    doc.add_page_break()


def _add_page_number_footer(doc: Document, text: str = "第 ") -> None:
    for section in doc.sections:
        footer = section.footer
        p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if text:
            run = p.add_run(text)
            _set_font(run, size=9, color="7A828F")

        r = p.add_run()
        fc = OxmlElement("w:fldChar")
        fc.set(qn("w:fldCharType"), "begin")
        r._element.append(fc)

        r = p.add_run()
        it = OxmlElement("w:instrText")
        it.set(qn("xml:space"), "preserve")
        it.text = " PAGE "
        r._element.append(it)

        r = p.add_run()
        fs = OxmlElement("w:fldChar")
        fs.set(qn("w:fldCharType"), "separate")
        r._element.append(fs)

        r = p.add_run("1")

        r = p.add_run()
        fe = OxmlElement("w:fldChar")
        fe.set(qn("w:fldCharType"), "end")
        r._element.append(fe)

        r = p.add_run(" 页")
        _set_font(r, size=9, color="7A828F")
        for run in p.runs:
            _set_font(run, size=9, color="7A828F")


# ---------------------------------------------------------------------------
# 读：docx -> html
# ---------------------------------------------------------------------------


def _blip_to_data_uri(rel) -> str | None:
    try:
        part = rel.target_part
        b64 = base64.b64encode(part.blob).decode("ascii")
        return f"data:{part.content_type};base64,{b64}"
    except Exception:
        return None


def _paragraph_images(p: Paragraph, doc: Document) -> list[str]:
    uris = []
    for blip in p._element.iter(qn("a:blip")):
        rid = blip.get(qn("r:embed")) or blip.get(qn("r:link"))
        if not rid:
            continue
        try:
            uri = _blip_to_data_uri(doc.part.rels[rid])
        except Exception:
            uri = None
        if uri:
            uris.append(uri)
    return uris


def docx_to_body_html(doc: Document) -> str:
    """把 docx 摊平成 HTML 片段。图片走 data URI，产物自带图片、可单文件分发。"""
    out: list[str] = []
    for item in iter_block_items(doc):
        if isinstance(item, Table):
            rows = []
            for row in item.rows:
                cells = []
                for c in row.cells:
                    inner = " ".join(
                        _para_text(p).strip() for p in c.paragraphs
                    ).strip()
                    cells.append(f"<td>{CV.esc(inner)}</td>")
                rows.append("<tr>" + "".join(cells) + "</tr>")
            out.append(
                "<table><tbody>" + "".join(rows) + "</tbody></table>"
            )
            continue

        p = item
        text = _para_text(p)
        imgs = _paragraph_images(p, doc)
        imgs_html = "".join(f'<img src="{u}">' for u in imgs)

        if not text.strip() and not imgs:
            continue

        lv = _heading_level(p)
        if lv and text.strip():
            lv = max(1, min(6, lv))
            out.append(f"<h{lv}>{CV.esc(text.strip())}</h{lv}>")
            continue

        li = _list_info(p)
        if li and text.strip():
            tag = "ol" if li["ordered"] else "ul"
            pad = f' style="margin-left:{li["level"] * 22}px"' if li["level"] else ""
            out.append(f"<{tag}{pad}><li>{CV.esc(text.strip())}</li></{tag}>")
            continue

        style = "Quote" in str(getattr(p.style, "name", "")) if p.style else False
        if style and text.strip():
            out.append(f"<blockquote>{CV.esc(text.strip())}</blockquote>")
            continue

        fmt = p.paragraph_format
        align = ""
        try:
            a = p.alignment
            if a == WD_ALIGN_PARAGRAPH.CENTER:
                align = ' style="text-align:center"'
            elif a == WD_ALIGN_PARAGRAPH.RIGHT:
                align = ' style="text-align:right"'
            elif a == WD_ALIGN_PARAGRAPH.JUSTIFY:
                align = ' style="text-align:justify"'
        except Exception:
            pass

        # 段落内混排的粗体/斜体尽量还原
        pieces = []
        for run in p.runs:
            t = run.text
            if not t:
                continue
            e = CV.esc(t)
            if run.font.bold:
                e = f"<strong>{e}</strong>"
            if run.font.italic:
                e = f"<em>{e}</em>"
            if run.font.underline:
                e = f"<u>{e}</u>"
            pieces.append(e)
        if not pieces:
            pieces = [CV.esc(text)]
        out.append(f"<p{align}>{''.join(pieces)}</p>")

        if imgs_html:
            out.append(f"<p>{imgs_html}</p>")

    return "\n".join(out)


def _header_footer_html(doc: Document) -> str:
    chunks = []
    for section in doc.sections:
        for label, part in (("页眉", section.header), ("页脚", section.footer)):
            try:
                texts = [
                    _para_text(p).strip() for p in part.paragraphs
                ]
            except Exception:
                continue
            texts = [t for t in texts if t]
            if texts:
                chunks.append(f"{label}：{' / '.join(texts)}")
    return "；".join(chunks)


def docx_to_full_html(doc: Document, title: str) -> str:
    body = docx_to_body_html(doc)
    hf = _header_footer_html(doc)
    if hf:
        body += f'\n<div class="foot">{CV.esc(hf)}</div>'
    return CV.wrap_html(title, body)


# ---------------------------------------------------------------------------
# 命令：new
# ---------------------------------------------------------------------------


def cmd_new(src: Path, args) -> dict:
    log = Log()
    src = Path(src)
    if src.suffix.lower() in (".md", ".markdown", ".txt"):
        md = CV.read_text_auto(src)
    elif src.suffix.lower() == ".html":
        md = _html_to_md(src)
    else:
        raise OfficeError(
            f"new 只吃 Markdown / 纯文本 / HTML，收到的是 {src.suffix}。"
            "要转 docx↔其它格式用 export。"
        )

    blocks = mdlite.parse(md)
    if not blocks:
        raise OfficeError(f"{src.name} 解析出来是空的，检查一下文件内容。")

    title = args.title or _first_heading(blocks) or src.stem
    doc = _init_document(title)

    if args.title:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_font(p.add_run(args.title), size=22, bold=True, color="1F2430")

    if args.toc:
        _add_toc(doc, args.toc_depth)

    log.step(f"解析 {src.name}：{len(blocks)} 个块")
    write_blocks(doc, blocks, log)

    if args.page_numbers:
        _add_page_number_footer(doc)

    dest = out_file(args.out, f"{safe_name(title)}.docx", args.outdir)
    doc.save(str(dest))
    return {
        "outputs": [str(dest)],
        "summary": f"生成 {dest.name}（{len(blocks)} 块）",
    }


def _first_heading(blocks) -> str | None:
    for b in blocks:
        if b["type"] == "heading" and b["level"] == 1:
            return b["text"]
    return None


def _html_to_md(p: Path) -> str:
    """极简 HTML -> Markdown。够用于把网页正文喂进来。"""
    raw = CV.read_text_auto(p)
    raw = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", "", raw)
    raw = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    raw = re.sub(r"(?i)</p>", "\n\n", raw)
    for lv in range(1, 7):
        raw = re.sub(rf"(?i)<h{lv}[^>]*>(.*?)</h{lv}>", r"\n" + "#" * lv + r" \1\n", raw)
    raw = re.sub(r"(?i)<li[^>]*>(.*?)</li>", r"\n- \1", raw)
    raw = re.sub(r"(?i)<(strong|b)>(.*?)</\1>", r"**\2**", raw)
    raw = re.sub(r"(?i)<(em|i)>(.*?)</\1>", r"*\2*", raw)
    raw = re.sub(r"(?s)<[^>]+>", "", raw)
    import html as _h

    raw = _h.unescape(raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    return raw.strip()


# ---------------------------------------------------------------------------
# 命令：merge
# ---------------------------------------------------------------------------


def _free_partname(package, ext: str) -> str:
    used = {str(p.partname) for p in package.iter_parts()}
    i = 1
    while True:
        cand = f"/word/media/image-ofc{i}{ext}"
        if cand not in used:
            return cand
        i += 1


def _copy_rels(src_part, dest_part) -> dict:
    """把源文档的关系（图片、超链接等）搬进目标文档，返回 旧rId -> 新rId。"""
    rmap: dict[str, str] = {}
    pkg = dest_part.package
    for rid, rel in list(src_part.rels.items()):
        try:
            if rel.is_external:
                new = dest_part.relate_to(rel.target_ref, rel.reltype, is_external=True)
            else:
                tp = rel.target_part
                ext = Path(str(tp.partname)).suffix or ".bin"
                # partname 必须是 PackURI，传 str 会在 relate_to 里炸
                new_name = PackURI(_free_partname(pkg, ext))
                clone = Part(new_name, tp.content_type, tp.blob, pkg)
                new = dest_part.relate_to(clone, rel.reltype)
            rmap[rid] = new
        except Exception:
            continue
    return rmap


def _copy_styles(src_doc: Document, dest_doc: Document) -> int:
    """把源文档独有的样式定义补进目标文档。已存在的同名样式不覆盖。"""
    try:
        src_styles = src_doc.styles.element
        dest_styles = dest_doc.styles.element
    except Exception:
        return 0
    have = set()
    for st in dest_styles.findall(qn("w:style")):
        sid = st.get(qn("w:styleId"))
        if sid:
            have.add(sid)
    added = 0
    for st in src_styles.findall(qn("w:style")):
        sid = st.get(qn("w:styleId"))
        if not sid or sid in have:
            continue
        dest_styles.append(copy.deepcopy(st))
        have.add(sid)
        added += 1
    return added


_RID_ATTRS = ("r:embed", "r:id", "r:link")


def _remap_rids(el, rmap: dict) -> None:
    for node in el.iter():
        for attr in _RID_ATTRS:
            try:
                v = node.get(qn(attr))
            except Exception:
                continue
            if v and v in rmap:
                node.set(qn(attr), rmap[v])


def cmd_merge(files: list[Path], args) -> dict:
    log = Log()
    if len(files) < 2:
        raise OfficeError("merge 至少要两个文件。")
    files = [f for f in files if f.suffix.lower() in (".docx", ".doc")]
    if not files:
        raise OfficeError("merge 只处理 .docx / .doc。")
    if any(f.suffix.lower() == ".doc" for f in files):
        files = _upgrade_doc(files, log, args)

    base = files[0]
    dest_doc = Document(str(base))
    log.step(f"基准样式取自 {base.name}")

    for f in files[1:]:
        src_doc = Document(str(f))
        if args.page_break:
            p = dest_doc.add_paragraph()
            p.add_run().add_break(WD_BREAK.PAGE)
        _copy_styles(src_doc, dest_doc)
        rmap = _copy_rels(src_doc.part, dest_doc.part)
        moved = 0
        for child in src_doc.element.body.iterchildren():
            if child.tag == qn("w:sectPr"):
                continue  # 分节属性不搬，否则会多出一节
            clone = copy.deepcopy(child)
            _remap_rids(clone, rmap)
            dest_doc.element.body.append(clone)
            moved += 1
        log.info(f"{f.name}：搬入 {moved} 个块，重映射 {len(rmap)} 个引用")

    if args.title:
        p = dest_doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_font(p.add_run(args.title), size=20, bold=True)
        dest_doc.element.body.remove(p._element)
        dest_doc.element.body.insert(0, p._element)

    dest = out_file(
        args.out, f"{safe_name(args.title or '合并结果')}.docx", args.outdir
    )
    dest_doc.save(str(dest))
    return {
        "outputs": [str(dest)],
        "summary": f"{len(files)} 份合并为 {dest.name}",
    }


def _upgrade_doc(files: list[Path], log: Log, args) -> list[Path]:
    """老 .doc 先转成 .docx。python-docx 只认 OOXML，读不了 .doc。"""
    if not CV.soffice():
        raise OfficeError(
            "这批文件里有老式 .doc，python 库读不了它，需要 LibreOffice 转一道。\n"
            "      · 装 LibreOffice 后本工具会自动处理\n"
            "      · 或在 WPS / Word 里另存为 .docx 再来"
        )
    tmp = ensure_dir(Path(getattr(args, "workdir", None) or _tmp_workdir()) / "upgraded")
    out = []
    for f in files:
        if f.suffix.lower() == ".doc":
            conv = CV.soffice_convert(f, "docx", tmp)
            if not conv:
                raise OfficeError(f"{f.name} 转 docx 失败。")
            log.info(f"{f.name} → {conv.name}")
            out.append(conv)
        else:
            out.append(f)
    return out


def _tmp_workdir() -> Path:
    import tempfile

    return Path(tempfile.mkdtemp(prefix="ofc-"))


# ---------------------------------------------------------------------------
# 命令：split
# ---------------------------------------------------------------------------


def cmd_split(src: Path, args) -> dict:
    log = Log()
    src = Path(src)
    if src.suffix.lower() != ".docx":
        raise OfficeError("split 目前只处理 .docx（.doc 请先用 export 转一次）。")

    level = max(1, min(6, int(args.level)))
    doc = Document(str(src))
    body = doc.element.body
    children = [c for c in body.iterchildren()]
    sect = [c for c in children if c.tag == qn("w:sectPr")]
    blocks = [c for c in children if c.tag != qn("w:sectPr")]

    # 找切点：标题级别 <= level 的段落
    cuts: list[tuple[int, str]] = []
    for i, el in enumerate(blocks):
        if el.tag != qn("w:p"):
            continue
        p = Paragraph(el, doc)
        lv = _heading_level(p)
        if lv is not None and lv <= level:
            txt = _para_text(p).strip()
            cuts.append((i, txt or f"第{len(cuts) + 1}节"))

    if not cuts:
        raise OfficeError(
            f"{src.name} 里没找到 {level} 级标题。\n"
            f"      · 确认一下标题用的是「标题 {level}」样式（不是手改的大字）\n"
            "      · 或者把 --level 调大，按更细的层级切"
        )

    # 第一段内容若在首个切点之前，单独成一份
    groups: list[tuple[str, int, int]] = []
    if cuts[0][0] > 0:
        groups.append(("00-前言", 0, cuts[0][0]))
    for idx, (start, name) in enumerate(cuts):
        end = cuts[idx + 1][0] if idx + 1 < len(cuts) else len(blocks)
        groups.append((f"{idx + 1:02d}-{name}", start, end))

    dest_dir = out_dir(args.out, safe_name(src.stem), args.outdir)
    outputs = []
    for name, start, end in groups:
        dst = dest_dir / f"{safe_name(name)}.docx"
        shutil.copyfile(src, dst)
        d = Document(str(dst))
        dbody = d.element.body
        # 必须按「下标」比对，不能按 id()——d 是新载入的对象，
        # 元素实例与源文档的完全不同，用 id 会比出「一个都留不下」。
        idx = 0
        for child in list(dbody.iterchildren()):
            if child.tag == qn("w:sectPr"):
                continue
            if not (start <= idx < end):
                dbody.remove(child)
            idx += 1
        d.save(str(dst))
        outputs.append(str(dst))
        log.info(f"{dst.name}  ← 第 {start + 1}~{end} 块")

    if not outputs:
        raise OfficeError("没有切出任何内容。")
    return {
        "outputs": outputs,
        "summary": f"按 {level} 级标题切成 {len(outputs)} 份",
    }


# ---------------------------------------------------------------------------
# 命令：replace
# ---------------------------------------------------------------------------


def _run_texts(p_el) -> list:
    """段落里本层级的 w:t 节点。

    刻意不用 findall("./w:r/w:t")——ElementPath 里的前缀要求 lxml 的
    nsmap 认得 'w'，在 python-docx 的元素上会炸「prefix 'w' not found」。
    直接用 Clark 记法的 tag 比 tag 更稳，而且能顺手排除嵌套文本框里的
    段落（那些会被外层的 iter 单独遍历到）。
    """
    out = []
    for child in p_el:
        if child.tag == qn("w:r"):
            for node in child:
                if node.tag == qn("w:t"):
                    out.append(node)
        elif child.tag == qn("w:hyperlink"):
            for r in child:
                if r.tag != qn("w:r"):
                    continue
                for node in r:
                    if node.tag == qn("w:t"):
                        out.append(node)
    return out


def _replace_in_part(root, pattern: re.Pattern, repl: str) -> int:
    """在 XML 树里做跨 run 的替换。

    Word 会把一句话拆成好几个 run（改个错字就重新切一次），所以
    「在单个 run 里找」经常找不到。这里按段落把 run 文本拼起来再替换。

    root.iter 会同时走到嵌套在文本框里的段落，所以文本框内容也被覆盖到。
    """
    n = 0
    for p in root.iter(qn("w:p")):
        ts = _run_texts(p)
        if not ts:
            continue
        full = "".join(t.text or "" for t in ts)
        if not full or not pattern.search(full):
            continue
        new_full, cnt = pattern.subn(repl, full)
        if not cnt:
            continue
        ts[0].text = new_full
        ts[0].set(qn("xml:space"), "preserve")
        for t in ts[1:]:
            t.text = ""
        n += cnt
    return n


def cmd_replace(files: list[Path], args) -> dict:
    log = Log()
    if not args.find:
        raise OfficeError("缺少 --find 要查找的内容。")
    flags = 0 if args.case_sensitive else re.IGNORECASE
    if args.regex:
        try:
            pattern = re.compile(args.find, flags)
        except re.error as e:
            raise OfficeError(f"正则写错了：{e}")
    else:
        pattern = re.compile(re.escape(args.find), flags)
    repl = args.repl or ""

    files = [f for f in files if f.suffix.lower() == ".docx"]
    if not files:
        raise OfficeError("replace 只处理 .docx。老 .doc 请先转档。")

    dest_dir = None
    if not args.inplace:
        dest_dir = out_dir(args.out, "替换结果", args.outdir)

    outputs, total, touched = [], 0, 0
    for f in files:
        doc = Document(str(f))
        # body 一棵树里已经包含文本框内的段落，不用再单独扫
        cnt = _replace_in_part(doc.element.body, pattern, repl)
        for section in doc.sections:
            for part in (section.header, section.footer):
                try:
                    cnt += _replace_in_part(part._element, pattern, repl)
                except Exception:
                    pass

        if cnt:
            touched += 1
        target = f if args.inplace else (dest_dir / f.name)
        if cnt or args.keep_all:
            doc.save(str(target))
            outputs.append(str(target))
        total += cnt
        log.info(f"{f.name}：{cnt} 处")

    if not outputs:
        return {"outputs": [], "summary": f"没有命中「{args.find}」，未产出文件"}
    return {
        "outputs": outputs,
        "summary": f"{touched} 份文件共替换 {total} 处",
    }


# ---------------------------------------------------------------------------
# 命令：info
# ---------------------------------------------------------------------------


def cmd_info(files: list[Path], args) -> dict:
    log = Log()
    reports = []
    for f in files:
        if f.suffix.lower() != ".docx":
            reports.append({"file": f.name, "error": "只支持 .docx"})
            continue
        doc = Document(str(f))
        paras = tables = images = 0
        chars = 0
        outline = []
        for item in iter_block_items(doc):
            if isinstance(item, Table):
                tables += 1
                for row in item.rows:
                    for c in row.cells:
                        chars += len(c.text.strip())
                continue
            paras += 1
            txt = _para_text(item)
            chars += len(re.sub(r"\s", "", txt))
            images += len(list(item._element.iter(qn("a:blip"))))
            lv = _heading_level(item)
            if lv is not None and txt.strip():
                outline.append({"level": lv, "text": txt.strip()})

        words = sum(len(re.findall(r"[A-Za-z0-9_]+", p.text)) for p in doc.paragraphs)
        reports.append(
            {
                "file": f.name,
                "path": str(f),
                "size": f.stat().st_size,
                "paragraphs": paras,
                "tables": tables,
                "images": images,
                "chars": chars,
                "words": words,
                "outline": outline,
                "header_footer": _header_footer_html(doc),
            }
        )
        log.info(
            f"{f.name}：{paras} 段 / {tables} 表 / {images} 图 / "
            f"{chars} 字 / {len(outline)} 个标题"
        )

    if args.out and str(args.out).endswith(".json"):
        p = out_file(args.out, "doc-info.json", args.outdir)
        p.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"outputs": [str(p)], "summary": f"{len(reports)} 份文档的结构报告"}

    if args.print_outline:
        for r in reports:
            if not r.get("outline"):
                continue
            print(f"\n--- {r['file']} 大纲 ---")
            for o in r["outline"]:
                print("  " * (o["level"] - 1) + f"{'#' * o['level']} {o['text']}")

    return {"outputs": [], "summary": f"读取 {len(reports)} 份文档结构", "data": reports}


# ---------------------------------------------------------------------------
# 命令：watermark
# ---------------------------------------------------------------------------

_WM_SHAPETYPE = (
    '<v:shapetype id="_x0000_t136" coordsize="21600,21600" o:spt="136" '
    'adj="10800" path="m@7,l@8,m@5,21600l@6,21600e">'
    '<v:formulas><v:f eqn="sum #0 0 10800"/><v:f eqn="prod #0 2 1"/>'
    '<v:f eqn="sum 21600 0 @1"/><v:f eqn="sum 0 0 @2"/>'
    '<v:f eqn="sum 21600 0 @3"/><v:f eqn="if @0 @3 0"/>'
    '<v:f eqn="if @0 21600 @1"/><v:f eqn="if @0 0 @2"/>'
    '<v:f eqn="if @0 @4 21600"/><v:f eqn="mid @5 @6"/>'
    '<v:f eqn="mid @8 @5"/><v:f eqn="mid @7 @8"/>'
    '<v:f eqn="mid @6 @7"/><v:f eqn="sum @6 0 @5"/>'
    '</v:formulas>'
    '<v:path textpathok="t" o:connecttype="custom" '
    'o:connectlocs="@9,0;@10,10800;@11,21600;@12,10800" '
    'o:connectangles="270,180,90,0"/>'
    '<v:textpath on="t" fitshape="t"/>'
    '<v:handles><v:h position="#0,bottomRight" xrange="6629,14971"/></v:handles>'
    '<o:lock v:ext="edit" text="t" shapetype="t"/>'
    "</v:shapetype>"
)

_WM_NS = (
    # python-docx 的 nsmap 里没有 v / o 两个前缀，只能手写声明
    f'{nsdecls("w")} '
    'xmlns:v="urn:schemas-microsoft-com:vml" '
    'xmlns:o="urn:schemas-microsoft-com:office:office"'
)


def _watermark_xml(text: str, color: str, rotate: int, opacity: float, size_pt: int) -> str:
    """Word 原生水印：页眉里的一枚旋转艺术字，置于文字下方。

    这是 Word 自己生成水印时的 XML 形态，所以 WPS / Word 都能正确识别，
    而不是「看起来像水印的文本框」。
    """
    safe = (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    return (
        f'<w:p {_WM_NS}>'
        "<w:pPr><w:jc w:val=\"center\"/></w:pPr>"
        "<w:r><w:rPr><w:noProof/></w:rPr>"
        "<w:pict>"
        f"{_WM_SHAPETYPE}"
        '<v:shape id="ofc-watermark" o:spid="_x0000_s2049" type="#_x0000_t136" '
        "style=\"position:absolute;margin-left:0;margin-top:0;"
        f"width:{max(200, size_pt * 6)}pt;height:{max(60, size_pt * 2)}pt;"
        f"rotation:{rotate};z-index:-251658752;"
        "mso-position-horizontal:center;mso-position-horizontal-relative:margin;"
        "mso-position-vertical:center;mso-position-vertical-relative:margin\" "
        f'o:allowincell="f" fillcolor="{color}" stroked="f">'
        f'<v:fill opacity="{opacity}"/>'
        f'<v:textpath style="font-family:&quot;宋体&quot;;font-size:{size_pt}pt" '
        f'string="{safe}"/>'
        "</v:shape></w:pict></w:r></w:p>"
    )


def cmd_watermark(files: list[Path], args) -> dict:
    log = Log()
    text = args.text or "内部资料"
    color = args.color if str(args.color).startswith("#") else f"#{args.color}"
    if len(color) == 9:
        alpha = int(color[7:9], 16) / 255
        color = color[:7]
    else:
        alpha = 0.38

    files = [f for f in files if f.suffix.lower() == ".docx"]
    if not files:
        raise OfficeError("watermark 只处理 .docx。")

    xml = _watermark_xml(text, color, int(args.rotate), alpha, int(args.size))
    dest_dir = None if args.inplace else out_dir(args.out, "加水印", args.outdir)

    outputs = []
    for f in files:
        doc = Document(str(f))
        applied = 0
        for section in doc.sections:
            for mode in ("default", "even", "first"):
                try:
                    if mode == "default":
                        hdr = section.header
                    elif mode == "even":
                        hdr = section.even_page_header
                    else:
                        hdr = section.first_page_header
                    hdr.is_linked_to_previous = False
                except Exception:
                    continue
                try:
                    el = parse_xml(xml)
                    hdr._element.append(el)
                    applied += 1
                except Exception as e:
                    log.warn(f"{f.name} 的 {mode} 页眉写入失败：{e}")
        target = f if args.inplace else (dest_dir / f.name)
        doc.save(str(target))
        outputs.append(str(target))
        log.info(f"{f.name}：写入 {applied} 个页眉")

    if not outputs:
        raise OfficeError("没有处理任何文件。")
    return {
        "outputs": outputs,
        "summary": f"{len(outputs)} 份文档已加水印「{text}」",
    }


# ---------------------------------------------------------------------------
# 命令：export
# ---------------------------------------------------------------------------


def cmd_export(src: Path, args) -> dict:
    log = Log()
    src = Path(src)
    fmt = (args.format or "pdf").lower().lstrip(".")

    if src.suffix.lower() != ".docx":
        # 老 .doc 唯一出路就是先让 LibreOffice 转
        conv = None
        if src.suffix.lower() in (".doc", ".rtf", ".odt"):
            tmp = ensure_dir(_tmp_workdir())
            conv = CV.soffice_convert(src, fmt, tmp)
            if conv:
                log.info(f"{src.name} 走 LibreOffice 直转 {fmt}")
                dest = out_file(args.out, f"{src.stem}.{fmt}", args.outdir)
                if Path(conv) != dest:
                    shutil.move(str(conv), str(dest))
                return {"outputs": [str(dest)], "summary": f"导出 {dest.name}"}
        raise OfficeError(
            f"export 只处理 .docx（收到 {src.suffix}）。\n"
            "      老 .doc / .rtf 需要 LibreOffice 才能读，装一个即可自动处理。"
        )

    doc = Document(str(src))
    stem = safe_name(args.name or src.stem)

    if fmt in ("md", "markdown", "txt", "text"):
        md = _docx_to_markdown(doc)
        ext = "md" if fmt.startswith("m") else "txt"
        text = md if ext == "md" else CV.esc(md).replace("&amp;", "&")
        if ext == "txt":
            text = re.sub(r"^\s{0,3}#{1,6}\s*", "", md, flags=re.M)
            text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
            text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", text)
        dest = out_file(args.out, f"{stem}.{ext}", args.outdir)
        dest.write_text(text, encoding="utf-8")
        return {"outputs": [str(dest)], "summary": f"导出 {dest.name}"}

    if fmt in ("html", "htm"):
        html = docx_to_full_html(doc, stem)
        dest = out_file(args.out, f"{stem}.html", args.outdir)
        dest.write_text(html, encoding="utf-8")
        return {"outputs": [str(dest)], "summary": f"导出 {dest.name}"}

    if fmt == "pdf":
        dest = out_file(args.out, f"{stem}.pdf", args.outdir)
        # 一档：LibreOffice，保真最高
        if CV.soffice():
            tmp = ensure_dir(_tmp_workdir())
            got = CV.soffice_convert(src, "pdf", tmp)
            if got:
                shutil.move(str(got), str(dest))
                log.info("走 LibreOffice 直转（保真最高）")
                return {"outputs": [str(dest)], "summary": f"导出 {dest.name}"}
            log.warn("LibreOffice 转换失败，降级走 HTML 打印")
        else:
            log.info("本机没有 LibreOffice，降级走 HTML + Chrome 打印")
        html = docx_to_full_html(doc, stem)
        CV.html_to_pdf(html, dest)
        return {"outputs": [str(dest)], "summary": f"导出 {dest.name}"}

    raise OfficeError(
        f"不认识的格式：{fmt}。可选 pdf / html / md / txt。"
        "要 docx 之间互转请用 merge / split。"
    )


def _docx_to_markdown(doc: Document) -> str:
    lines: list[str] = []
    for item in iter_block_items(doc):
        if isinstance(item, Table):
            rows = [[c.text.strip().replace("\n", " ") for c in r.cells] for r in item.rows]
            if not rows:
                continue
            width = max(len(r) for r in rows)
            rows = [(r + [""] * width)[:width] for r in rows]
            lines.append("")
            lines.append("| " + " | ".join(rows[0]) + " |")
            lines.append("|" + "---|" * width)
            for r in rows[1:]:
                lines.append("| " + " | ".join(r) + " |")
            lines.append("")
            continue

        text = _para_text(item).strip()
        if not text:
            continue
        lv = _heading_level(item)
        if lv:
            lines.append("")
            lines.append("#" * max(1, min(6, lv)) + " " + text)
            continue
        li = _list_info(item)
        if li:
            indent = "  " * li["level"]
            lines.append(f"{indent}- {text}")
            continue
        lines.append("")
        lines.append(text)
    out = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", out).strip() + "\n"
