#!/usr/bin/env python3
"""演示模块（.pptx）。

七条机制化命令：

    new       从 Markdown 大纲生成 pptx
    merge     多份 pptx 合成一份
    split     按节 / 按页 拆成多份
    replace   批量替换文字（含文本框、表格、备注）
    notes     导出演讲者备注
    info      页数 / 标题清单 / 尺寸 / 素材统计
    export    导出 md / txt / html / pdf

写 Markdown 大纲的三条约定，记住就能用：

    # 一级标题   → 章节封面页（整页大字）
    ## 二级标题  → 内容页标题
    > 引用       → 本页的演讲者备注
    - 列表       → 页面要点（缩进两级）
    <!-- pagebreak -->  → 强制翻页

拆分的实现是「复制原件再删掉不属于本段的页」，所以拆出来的每一份
都还带着原始的母版、配色和动画，不是一堆裸文本框。
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.util import Emu, Inches, Pt

import convert as CV
import mdlite
from common import Log, OfficeError, ensure_dir, out_dir, out_file, safe_name

SIZE_16_9 = (Emu(12192000), Emu(6858000))
SIZE_4_3 = (Emu(9144000), Emu(6858000))

_HEAD_FONT = "PingFang SC"
_BODY_FONT = "PingFang SC"
_ACCENT = "2F6FD0"
_DARK = "1F2430"
_MUTED = "6B7280"

_RID_ATTRS = ("r:embed", "r:id", "r:link")


def _qn(tag: str) -> str:
    from pptx.oxml.ns import qn

    return qn(tag)


def _drop_rel(part, rid: str) -> None:
    """摘掉一个关系。python-pptx 1.x 没有 drop_rel，只能直接动关系表。"""
    if not rid:
        return
    try:
        part.rels.pop(rid, None)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 版式挑选
# ---------------------------------------------------------------------------

_COVER_HINTS = ("标题幻灯片", "title slide", "标题")
_SECTION_HINTS = ("节标题", "section header", "章节")
_CONTENT_HINTS = ("标题和内容", "title and content", "内容")
_BLANK_HINTS = ("空白", "blank")


def _layout_by_hint(prs: Presentation, hints: tuple, fallback: int):
    for layout in prs.slide_layouts:
        name = (layout.name or "").strip().lower()
        if any(h.lower() in name for h in hints):
            return layout
    try:
        return prs.slide_layouts[fallback]
    except IndexError:
        return prs.slide_layouts[0]


def _blank_layout(prs: Presentation):
    """合并幻灯片时用它：占位符越少，搬过来的形状越不容易打架。"""
    for layout in prs.slide_layouts:
        name = (layout.name or "").strip().lower()
        if any(h in name for h in _BLANK_HINTS):
            return layout
    # 挑占位符最少的那个
    best, best_n = prs.slide_layouts[0], 10**6
    for layout in prs.slide_layouts:
        n = len(layout.placeholders)
        if n < best_n:
            best, best_n = layout, n
    return best


# ---------------------------------------------------------------------------
# 文本与样式
# ---------------------------------------------------------------------------


def _set_text(tf, text: str, *, size=None, bold=None, color=None,
              font=_BODY_FONT, align=None):
    if tf is None:
        return
    tf.text = text
    p = tf.paragraphs[0]
    if align is not None:
        p.alignment = align
    for run in p.runs:
        f = run.font
        f.name = font
        if size is not None:
            f.size = Pt(size)
        if bold is not None:
            f.bold = bold
        if color is not None:
            f.color.rgb = RGBColor.from_string(color)
        # 中文字体要额外设置 ea 分支，否则 PowerPoint 里会掉回默认字体
        rpr = run._r.get_or_add_rPr()
        for tag in ("a:ea", "a:cs"):
            el = rpr.find(_qn(tag))
            if el is None:
                el = rpr.makeelement(_qn(tag), {})
                rpr.append(el)
            el.set("typeface", font)


def _empty_body_textframe(slide):
    """拿到内容页的正文占位符的 text_frame（没有就返回 None）。"""
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == 1 and ph.has_text_frame:
            return ph.text_frame
    for ph in slide.placeholders:
        if ph.has_text_frame and ph.placeholder_format.idx != 0:
            return ph.text_frame
    return None


def _clear_placeholders(slide):
    spTree = slide.shapes._spTree
    for sp in list(spTree.iterchildren()):
        if sp.tag == _qn("p:sp"):
            nv = sp.find(_qn("p:nvSpPr"))
            if nv is not None and nv.find(_qn("p:nvPr")) is not None:
                if nv.find(_qn("p:nvPr")).find(_qn("p:ph")) is not None:
                    spTree.remove(sp)


# ---------------------------------------------------------------------------
# 命令：new
# ---------------------------------------------------------------------------


def cmd_new(src: Path, args) -> dict:
    log = Log()
    md = CV.read_text_auto(Path(src))
    blocks = mdlite.parse(md)
    if not blocks:
        raise OfficeError(f"{src.name} 解析出来是空的。")

    if args.template:
        tpl = Path(args.template).expanduser()
        if not tpl.exists():
            raise OfficeError(f"模板不存在：{tpl}")
        prs = Presentation(str(tpl))
        _delete_all_slides(prs)
        log.info(f"套用模板 {tpl.name} 的母版与配色")
    else:
        prs = Presentation()

    w, h = SIZE_16_9 if (args.size or "16:9") == "16:9" else SIZE_4_3
    prs.slide_width, prs.slide_height = w, h

    cover_l = _layout_by_hint(prs, _COVER_HINTS, 0)
    sect_l = _layout_by_hint(prs, _SECTION_HINTS, 2)
    cont_l = _layout_by_hint(prs, _CONTENT_HINTS, 1)

    pages = 0

    if args.title:
        s = prs.slides.add_slide(cover_l)
        _fill_cover(s, args.title, args.subtitle or "")
        if args.author:
            _add_footer(s, args.author)
        pages += 1
        log.info(f"封面：{args.title}")

    cur_slide = None
    cur_notes: list[str] = []

    for b in blocks:
        t = b["type"]

        if t == "heading" and b["level"] == 1:
            _flush_notes(cur_slide, cur_notes, log)
            cur_notes = []
            s = prs.slides.add_slide(sect_l)
            _fill_section(s, b["text"])
            cur_slide = s
            pages += 1
            log.info(f"章节页：{b['text']}")

        elif t == "heading" and b["level"] == 2:
            _flush_notes(cur_slide, cur_notes, log)
            cur_notes = []
            s = prs.slides.add_slide(cont_l)
            _fill_title(s, b["text"])
            cur_slide = s
            pages += 1

        elif t == "heading" and b["level"] >= 3:
            if cur_slide is None:
                continue
            tf = _empty_body_textframe(cur_slide)
            if tf is None:
                continue
            p = tf.add_paragraph() if tf.text.strip() else tf.paragraphs[0]
            p.text = b["text"]
            p.level = 0
            for r in p.runs:
                r.font.bold = True
                r.font.size = Pt(18)
                r.font.color.rgb = RGBColor.from_string(_ACCENT)
            _apply_ea(p, _BODY_FONT)

        elif t == "quote":
            cur_notes.append(b["text"])

        elif t == "list":
            if cur_slide is None:
                # 大纲没写标题就先有要点，补一张内容页兜住
                s = prs.slides.add_slide(cont_l)
                _fill_title(s, args.title or "内容")
                cur_slide = s
                pages += 1
            tf = _empty_body_textframe(cur_slide)
            if tf is None:
                continue
            _add_bullet(tf, b["text"], b.get("level", 0), b.get("ordered", False))

        elif t == "para":
            if cur_slide is None:
                continue
            tf = _empty_body_textframe(cur_slide)
            if tf is None:
                continue
            _add_bullet(tf, b["text"], 0, False)

        elif t == "table":
            if cur_slide is None:
                continue
            _add_table(cur_slide, b, log)

        elif t == "code":
            if cur_slide is None:
                continue
            _add_code(cur_slide, b["text"])

    _flush_notes(cur_slide, cur_notes, log)

    if pages == 0:
        raise OfficeError(
            "没生成任何一页。检查 Markdown 是否用了 # / ## 标题——"
            "本工具按二级标题分页。"
        )

    name = args.name or (args.title or Path(src).stem)
    dest = out_file(args.out, f"{safe_name(name)}.pptx", args.outdir)
    prs.save(str(dest))
    return {"outputs": [str(dest)], "summary": f"生成 {pages} 页：{dest.name}"}


def _apply_ea(p, font: str):
    for run in p.runs:
        rpr = run._r.get_or_add_rPr()
        for tag in ("a:ea", "a:cs"):
            el = rpr.find(_qn(tag))
            if el is None:
                el = rpr.makeelement(_qn(tag), {})
                rpr.append(el)
            el.set("typeface", font)


def _fill_cover(slide, title: str, subtitle: str):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == 0:
            _set_text(ph.text_frame, title, size=40, bold=True,
                      color=_DARK, font=_HEAD_FONT, align=PP_ALIGN.CENTER)
        elif ph.placeholder_format.idx == 1:
            if subtitle:
                _set_text(ph.text_frame, subtitle, size=18, color=_MUTED,
                          font=_BODY_FONT, align=PP_ALIGN.CENTER)
            else:
                ph.text_frame.text = ""


def _fill_section(slide, title: str):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == 0:
            _set_text(ph.text_frame, title, size=34, bold=True,
                      color=_DARK, font=_HEAD_FONT)
        elif ph.has_text_frame and ph.placeholder_format.idx != 0:
            ph.text_frame.text = ""


def _fill_title(slide, title: str):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == 0:
            _set_text(ph.text_frame, title, size=28, bold=True,
                      color=_DARK, font=_HEAD_FONT)
        elif ph.has_text_frame and ph.placeholder_format.idx != 0:
            ph.text_frame.text = ""


def _add_footer(slide, text: str):
    box = slide.shapes.add_textbox(Inches(0.5), Inches(6.85), Inches(6.0), Inches(0.35))
    _set_text(box.text_frame, text, size=11, color=_MUTED)


def _add_bullet(tf, text: str, level: int, ordered: bool):
    first_empty = not tf.text.strip() and len(tf.paragraphs) == 1
    p = tf.paragraphs[0] if first_empty else tf.add_paragraph()
    p.text = ("· " if not ordered else "") + text
    p.level = min(max(int(level), 0), 4)
    base = 20 - p.level * 2
    for r in p.runs:
        r.font.size = Pt(base)
        r.font.color.rgb = RGBColor.from_string(_DARK if p.level == 0 else "374151")
        r.font.name = _BODY_FONT
    _apply_ea(p, _BODY_FONT)


def _add_code(slide, text: str):
    lines = text.split("\n")
    h = Inches(0.32 + 0.24 * len(lines))
    box = slide.shapes.add_textbox(Inches(0.7), Inches(1.7), Inches(8.6), h)
    tf = box.text_frame
    tf.word_wrap = True
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = line or " "
        for r in p.runs:
            r.font.size = Pt(11)
            r.font.name = "Consolas"
            r.font.color.rgb = RGBColor.from_string("374151")


def _add_table(slide, block: dict, log: Log):
    header = block.get("header") or []
    rows = block.get("rows") or []
    if not header:
        return
    nrow, ncol = len(rows) + 1, len(header)
    left, top = Inches(0.7), Inches(1.7)
    width = min(Inches(8.6), Inches(1.0) * ncol)
    height = Inches(0.32) * nrow
    shape = slide.shapes.add_table(nrow, ncol, left, top, width, height)
    table = shape.table
    for j, htext in enumerate(header):
        cell = table.cell(0, j)
        cell.text = str(htext)
        for p in cell.text_frame.paragraphs:
            for r in p.runs:
                r.font.bold = True
                r.font.size = Pt(12)
                r.font.color.rgb = RGBColor.from_string(_DARK)
    for i, row in enumerate(rows, start=1):
        for j in range(ncol):
            cell = table.cell(i, j)
            cell.text = str(row[j]) if j < len(row) else ""
            for p in cell.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(11)


def _flush_notes(slide, notes: list[str], log: Log):
    if slide is None or not notes:
        return
    try:
        tf = slide.notes_slide.notes_text_frame
        tf.text = "\n".join(notes)
        for p in tf.paragraphs:
            for r in p.runs:
                r.font.size = Pt(12)
    except Exception as e:
        log.warn(f"备注写入失败：{e}")


def _delete_all_slides(prs: Presentation):
    """清空幻灯片，但保留母版 / 版式 / 主题。

    只是把页从 sldIdLst 里摘掉——未被引用的 part 在保存时不会被序列化，
    所以文件不会虚胖。
    """
    xml_slides = prs.slides._sldIdLst
    for sld in list(xml_slides):
        _drop_rel(prs.part, sld.get(_qn("r:id")))
        xml_slides.remove(sld)


# ---------------------------------------------------------------------------
# 资源搬运（merge 用）
# ---------------------------------------------------------------------------


def _free_partname(pkg, src_partname: str, used: set) -> PackURI:
    p = Path(str(src_partname))
    folder = str(p.parent).replace("\\", "/").lstrip("/")
    stem, ext = p.stem, p.suffix
    i = 1
    while True:
        cand = f"/{folder}/{stem}-ofc{i}{ext}"
        if cand not in used:
            used.add(cand)
            return PackURI(cand)
        i += 1


def _rewrite_rids_in_blob(blob: bytes, rmap: dict) -> bytes:
    """把 XML part 内部对 rId 的引用改写成新的 rId。

    图表、SmartArt 这类 part 的 blob 里会写死 rId（比如指向内嵌工作簿），
    克隆之后这些引用的编号会变，必须跟着改。非 XML 的 blob 原样返回。
    """
    try:
        text = blob.decode("utf-8")
    except UnicodeDecodeError:
        return blob
    if "rId" not in text:
        return blob
    for old, new in rmap.items():
        if old == new:
            continue
        text = re.sub(rf'(?<=")({re.escape(old)})(?=")', new, text)
    return text.encode("utf-8")


def _clone_part_tree(src_part, pkg, used: set, cache: dict, log: Log) -> Part:
    key = str(src_part.partname)
    if key in cache:
        return cache[key]
    new_name = _free_partname(pkg, src_part.partname, used)
    clone = Part.load(new_name, src_part.content_type, pkg, src_part.blob)
    cache[key] = clone

    rmap: dict[str, str] = {}
    for rid, rel in list(src_part.rels.items()):
        try:
            if rel.is_external:
                rmap[rid] = clone.relate_to(
                    rel.target_ref, rel.reltype, is_external=True
                )
            else:
                sub = _clone_part_tree(rel.target_part, pkg, used, cache, log)
                rmap[rid] = clone.relate_to(sub, rel.reltype)
        except Exception as e:
            log.warn(f"{src_part.partname} 的关系 {rid} 搬运失败：{e}")

    if rmap:
        new_blob = _rewrite_rids_in_blob(clone.blob, rmap)
        if new_blob != clone.blob:
            try:
                clone._blob = new_blob
            except Exception:
                pass
    return clone


def _remap_rids(el, rmap: dict) -> None:
    for node in el.iter():
        for attr in _RID_ATTRS:
            try:
                v = node.get(_qn(attr))
            except Exception:
                continue
            if v and v in rmap:
                node.set(_qn(attr), rmap[v])


def _append_slide(dest_prs: Presentation, src_slide, src_prs, log: Log,
                  cache: dict, used: set):
    new_slide = dest_prs.slides.add_slide(_blank_layout(dest_prs))
    dest_part = new_slide.part
    pkg = dest_part.package

    rmap: dict[str, str] = {}
    for rid, rel in list(src_slide.part.rels.items()):
        try:
            if rel.is_external:
                rmap[rid] = dest_part.relate_to(
                    rel.target_ref, rel.reltype, is_external=True
                )
            else:
                sub = _clone_part_tree(rel.target_part, pkg, used, cache, log)
                rmap[rid] = dest_part.relate_to(sub, rel.reltype)
        except Exception as e:
            log.warn(f"幻灯片资源 {rid} 搬运失败：{e}")

    spTree = new_slide.shapes._spTree
    for el in src_slide.shapes._spTree.iterchildren():
        if el.tag in (_qn("p:nvGrpSpPr"), _qn("p:grpSpPr")):
            continue
        clone = copy.deepcopy(el)
        _remap_rids(clone, rmap)
        spTree.append(clone)

    # 演讲者备注
    try:
        notes = src_slide.notes_slide.notes_text_frame.text
        if notes.strip():
            new_slide.notes_slide.notes_text_frame.text = notes
    except Exception:
        pass
    return new_slide


# ---------------------------------------------------------------------------
# 命令：merge
# ---------------------------------------------------------------------------


def cmd_merge(files: list[Path], args) -> dict:
    log = Log()
    files = [f for f in files if f.suffix.lower() == ".pptx"]
    if len(files) < 2:
        raise OfficeError("merge 至少要两份 .pptx。")

    if args.template:
        prs = Presentation(str(Path(args.template).expanduser()))
        _delete_all_slides(prs)
        log.info(f"以 {Path(args.template).name} 为母版")
    else:
        prs = Presentation(str(files[0]))
        log.step(f"以 {files[0].name} 为基准（母版、配色、尺寸照它）")

    pkg = prs.part.package
    used = {str(p.partname) for p in pkg.iter_parts()}
    cache: dict = {}

    # 没给模板时，第一份文件本身当基准（它的母版和配色已经在 prs 里了），
    # 所以从第二份开始并入；给了模板则所有文件都要并入。
    start = 0 if args.template else 1

    for f in files[start:]:
        src_prs = Presentation(str(f))
        n = 0
        for slide in src_prs.slides:
            _append_slide(prs, slide, src_prs, log, cache, used)
            n += 1
        log.info(f"{f.name}：并入 {n} 页")

    name = args.name or "合并结果"
    dest = out_file(args.out, f"{safe_name(name)}.pptx", args.outdir)
    prs.save(str(dest))
    total = len(prs.slides._sldIdLst)
    return {"outputs": [str(dest)], "summary": f"合并为 {total} 页：{dest.name}"}


# ---------------------------------------------------------------------------
# 命令：split
# ---------------------------------------------------------------------------


def cmd_split(src: Path, args) -> dict:
    log = Log()
    src = Path(src)
    if src.suffix.lower() != ".pptx":
        raise OfficeError("split 只处理 .pptx。老 .ppt 请先另存为 .pptx。")

    prs = Presentation(str(src))
    total = len(prs.slides._sldIdLst)
    if total == 0:
        raise OfficeError(f"{src.name} 里没有幻灯片。")

    dest_dir = out_dir(args.out, safe_name(src.stem), args.outdir)

    if args.every:
        size = max(1, int(args.every))
        groups = [
            (f"{src.stem}-{i // size + 1:03d}", list(range(i, min(i + size, total))))
            for i in range(0, total, size)
        ]
    else:
        groups = [(f"{src.stem}-{i + 1:03d}", [i]) for i in range(total)]

    outputs = []
    for name, keep_idx in groups:
        dest = dest_dir / f"{safe_name(name)}.pptx"
        shutil.copyfile(src, dest)
        d = Presentation(str(dest))
        xml_slides = d.slides._sldIdLst
        items = list(xml_slides)
        keep = set(keep_idx)
        for i in sorted(
            (i for i in range(len(items)) if i not in keep), reverse=True
        ):
            _drop_rel(d.part, items[i].get(_qn("r:id")))
            xml_slides.remove(items[i])
        d.save(str(dest))
        outputs.append(str(dest))
        log.info(f"{dest.name}  ← 第 {'、'.join(str(i + 1) for i in keep_idx)} 页")

    return {"outputs": outputs, "summary": f"{total} 页拆成 {len(outputs)} 份"}


# ---------------------------------------------------------------------------
# 命令：replace
# ---------------------------------------------------------------------------


def _iter_text_frames(shapes):
    """递归掏出所有可替换的文本容器：文本框、表格单元格、组合形状内部。"""
    for sh in shapes:
        try:
            if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from _iter_text_frames(sh.shapes)
                continue
        except Exception:
            pass
        try:
            if sh.has_text_frame:
                yield sh.text_frame
        except Exception:
            pass
        try:
            if sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        yield cell.text_frame
        except Exception:
            pass


def _replace_tf(tf, pattern: re.Pattern, repl: str) -> int:
    n = 0
    for p in tf.paragraphs:
        full = "".join(r.text for r in p.runs)
        if not full or not pattern.search(full):
            continue
        new_full, cnt = pattern.subn(repl, full)
        if not cnt:
            continue
        if p.runs:
            p.runs[0].text = new_full
            for r in p.runs[1:]:
                r.text = ""
        n += cnt
    return n


def cmd_replace(files: list[Path], args) -> dict:
    log = Log()
    if not args.find:
        raise OfficeError("缺少 --find 要查找的内容。")
    flags = 0 if args.case_sensitive else re.IGNORECASE
    try:
        pattern = re.compile(
            args.find if args.regex else re.escape(args.find), flags
        )
    except re.error as e:
        raise OfficeError(f"正则写错了：{e}")
    repl = args.repl or ""

    files = [f for f in files if f.suffix.lower() == ".pptx"]
    if not files:
        raise OfficeError("replace 只处理 .pptx。")

    dest_dir = None if args.inplace else out_dir(args.out, "替换结果", args.outdir)
    outputs, total, touched = [], 0, 0

    for f in files:
        prs = Presentation(str(f))
        cnt = 0
        for slide in prs.slides:
            for tf in _iter_text_frames(slide.shapes):
                cnt += _replace_tf(tf, pattern, repl)
            if args.notes:
                try:
                    cnt += _replace_tf(
                        slide.notes_slide.notes_text_frame, pattern, repl
                    )
                except Exception:
                    pass
        if cnt:
            touched += 1
        target = f if args.inplace else (dest_dir / f.name)
        if cnt or args.keep_all:
            prs.save(str(target))
            outputs.append(str(target))
        total += cnt
        log.info(f"{f.name}：{cnt} 处")

    if not outputs:
        return {"outputs": [], "summary": f"没有命中「{args.find}」，未产出文件"}
    return {"outputs": outputs, "summary": f"{touched} 份共替换 {total} 处"}


# ---------------------------------------------------------------------------
# 命令：notes
# ---------------------------------------------------------------------------


def cmd_notes(src: Path, args) -> dict:
    log = Log()
    src = Path(src)
    prs = Presentation(str(src))
    lines = [f"# {src.stem} · 演讲者备注", ""]
    count = 0
    for i, slide in enumerate(prs.slides, start=1):
        title = _slide_title(slide) or f"第 {i} 页"
        try:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes = ""
        if not notes and not args.all:
            continue
        lines.append(f"## {i}. {title}")
        lines.append("")
        lines.append(notes if notes else "（本页无备注）")
        lines.append("")
        if notes:
            count += 1

    if args.out and str(args.out).endswith(".json"):
        data = []
        for i, slide in enumerate(prs.slides, start=1):
            try:
                n = slide.notes_slide.notes_text_frame.text.strip()
            except Exception:
                n = ""
            data.append({"page": i, "title": _slide_title(slide), "notes": n})
        dest = out_file(args.out, f"{src.stem}-备注.json", args.outdir)
        dest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"outputs": [str(dest)], "summary": f"导出 {len(data)} 页备注"}

    dest = out_file(args.out, f"{src.stem}-备注.md", args.outdir)
    dest.write_text("\n".join(lines), encoding="utf-8")
    log.info(f"{count} 页有备注")
    return {"outputs": [str(dest)], "summary": f"备注已导出到 {dest.name}"}


def _slide_title(slide) -> str:
    for ph in slide.shapes:
        if not ph.has_text_frame:
            continue
        try:
            if ph.is_placeholder and ph.placeholder_format.idx == 0:
                t = ph.text_frame.text.strip()
                if t:
                    return t
        except Exception:
            continue
    for sh in slide.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip():
            return sh.text_frame.text.strip().split("\n")[0][:40]
    return ""


# ---------------------------------------------------------------------------
# 命令：info
# ---------------------------------------------------------------------------


def cmd_info(files: list[Path], args) -> dict:
    log = Log()
    reports = []
    for f in files:
        if f.suffix.lower() != ".pptx":
            reports.append({"file": f.name, "error": "只支持 .pptx"})
            continue
        prs = Presentation(str(f))
        w, h = prs.slide_width, prs.slide_height
        ratio = "16:9" if abs(w / h - 16 / 9) < 0.05 else (
            "4:3" if abs(w / h - 4 / 3) < 0.05 else f"{w / h:.2f}:1"
        )
        pages = []
        images = tables = charts = with_notes = 0
        for i, slide in enumerate(prs.slides, start=1):
            t = _slide_title(slide)
            pics = sum(1 for sh in slide.shapes if sh.shape_type == 13)
            tbls = sum(1 for sh in slide.shapes if getattr(sh, "has_table", False) and sh.has_table)
            chts = sum(1 for sh in slide.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
            images += pics
            tables += tbls
            charts += chts
            try:
                has_notes = bool(slide.notes_slide.notes_text_frame.text.strip())
            except Exception:
                has_notes = False
            with_notes += 1 if has_notes else 0
            pages.append(
                {
                    "page": i,
                    "title": t,
                    "shapes": len(slide.shapes),
                    "images": pics,
                    "tables": tbls,
                    "charts": chts,
                    "notes": has_notes,
                }
            )
        reports.append(
            {
                "file": f.name,
                "path": str(f),
                "size": f.stat().st_size,
                "slides": len(pages),
                "size_ratio": ratio,
                "width_in": round(w / 914400, 2),
                "height_in": round(h / 914400, 2),
                "images": images,
                "tables": tables,
                "charts": charts,
                "notes_pages": with_notes,
                "pages": pages,
            }
        )
        log.info(
            f"{f.name}：{len(pages)} 页 / {ratio} / 图 {images} / 表 {tables} / "
            f"备注 {with_notes} 页"
        )

    if args.out and str(args.out).endswith(".json"):
        dest = out_file(args.out, "slide-info.json", args.outdir)
        dest.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"outputs": [str(dest)], "summary": f"{len(reports)} 份演示的结构报告"}

    for r in reports:
        if "pages" not in r:
            continue
        print(f"\n--- {r['file']}（{r['slides']} 页，{r['size_ratio']}）---")
        for p in r["pages"]:
            tag = " [有备注]" if p["notes"] else ""
            print(f"  {p['page']:>3}. {p['title']}{tag}")

    return {"outputs": [], "summary": f"读取 {len(reports)} 份演示", "data": reports}


# ---------------------------------------------------------------------------
# 命令：export
# ---------------------------------------------------------------------------


def cmd_export(src: Path, args) -> dict:
    log = Log()
    src = Path(src)
    fmt = (args.format or "md").lower().lstrip(".")
    if src.suffix.lower() in (".ppt",):
        raise OfficeError(".ppt 是老格式，先用 WPS / PowerPoint 另存为 .pptx。")

    prs = Presentation(str(src))
    stem = safe_name(args.name or src.stem)

    if fmt in ("md", "markdown", "txt"):
        md = _slides_to_markdown(prs, src.stem)
        ext = "md" if fmt.startswith("m") else "txt"
        if ext == "txt":
            md = re.sub(r"^#{1,6}\s*", "", md, flags=re.M)
        dest = out_file(args.out, f"{stem}.{ext}", args.outdir)
        dest.write_text(md, encoding="utf-8")
        return {"outputs": [str(dest)], "summary": f"导出 {dest.name}"}

    if fmt in ("html", "htm"):
        html = _slides_to_html(prs, src.stem, handout=args.handout)
        dest = out_file(args.out, f"{stem}.html", args.outdir)
        dest.write_text(html, encoding="utf-8")
        return {"outputs": [str(dest)], "summary": f"导出 {dest.name}"}

    if fmt == "pdf":
        dest = out_file(args.out, f"{stem}.pdf", args.outdir)
        if CV.soffice():
            tmp = ensure_dir(Path(tempfile.mkdtemp(prefix="ofc-ppt-")))
            got = CV.soffice_convert(src, "pdf", tmp)
            if got:
                shutil.move(str(got), str(dest))
                log.info("走 LibreOffice 直转（保留版式）")
                return {"outputs": [str(dest)], "summary": f"导出 {dest.name}"}
            log.warn("LibreOffice 转换失败，降级为大纲打印")
        else:
            log.info("本机没有 LibreOffice，降级为大纲打印（版式不保留）")
        html = _slides_to_html(prs, src.stem, handout=True)
        CV.html_to_pdf(html, dest, landscape=True)
        return {
            "outputs": [str(dest)],
            "summary": f"导出 {dest.name}（大纲版，非原版式）",
        }

    raise OfficeError(f"不认识的格式：{fmt}。可选 md / txt / html / pdf。")


def _slides_to_markdown(prs: Presentation, title: str) -> str:
    lines = [f"# {title}", ""]
    for i, slide in enumerate(prs.slides, start=1):
        t = _slide_title(slide) or f"第 {i} 页"
        lines.append(f"## {t}")
        lines.append("")
        for sh in slide.shapes:
            if not sh.has_text_frame:
                continue
            try:
                if sh.is_placeholder and sh.placeholder_format.idx == 0:
                    continue
            except Exception:
                pass
            for p in sh.text_frame.paragraphs:
                txt = "".join(r.text for r in p.runs).strip()
                if txt:
                    lines.append("  " * p.level + f"- {txt}")
        for sh in slide.shapes:
            if not getattr(sh, "has_table", False) or not sh.has_table:
                continue
            rows = [
                [c.text.strip().replace("\n", " ") for c in r.cells]
                for r in sh.table.rows
            ]
            if rows:
                width = max(len(r) for r in rows)
                lines.append("")
                lines.append("| " + " | ".join(rows[0]) + " |")
                lines.append("|" + "---|" * width)
                for r in rows[1:]:
                    lines.append("| " + " | ".join(r) + " |")
        try:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes = ""
        if notes:
            lines.append("")
            for nl in notes.split("\n"):
                lines.append(f"> {nl}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _slides_to_html(prs: Presentation, title: str, handout: bool = False) -> str:
    cards = []
    for i, slide in enumerate(prs.slides, start=1):
        t = _slide_title(slide) or f"第 {i} 页"
        body = []
        for sh in slide.shapes:
            if not sh.has_text_frame:
                continue
            try:
                is_title = sh.is_placeholder and sh.placeholder_format.idx == 0
            except Exception:
                is_title = False
            if is_title:
                continue
            for p in sh.text_frame.paragraphs:
                txt = "".join(r.text for r in p.runs).strip()
                if not txt:
                    continue
                indent = 14 * p.level
                body.append(
                    f'<li style="margin-left:{indent}px">{CV.esc(txt)}</li>'
                )
        for sh in slide.shapes:
            if getattr(sh, "has_table", False) and sh.has_table:
                rows = [
                    [c.text.strip().replace("\n", " ") for c in r.cells]
                    for r in sh.table.rows
                ]
                if rows:
                    th = "".join(f"<th>{CV.esc(c)}</th>" for c in rows[0])
                    tr = "".join(
                        "<tr>" + "".join(f"<td>{CV.esc(c)}</td>" for c in r) + "</tr>"
                        for r in rows[1:]
                    )
                    body.append(
                        f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"
                    )
        try:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes = ""
        notes_html = (
            f'<div class="notes"><b>备注</b><br>{CV.esc(notes).replace(chr(10), "<br>")}</div>'
            if notes
            else ""
        )
        cards.append(
            f'<section class="slide">'
            f'<div class="num">{i}</div>'
            f"<h2>{CV.esc(t)}</h2>"
            f'<ul>{"".join(body)}</ul>'
            f"{notes_html}</section>"
        )

    css = CV.DOC_CSS + """
.slide { border:1px solid #E3E6EC; border-radius:8px; padding:18px 22px;
         margin:0 0 18px; position:relative; page-break-inside:avoid; }
.slide h2 { margin:.1em 0 .6em; border:none; font-size:19px; }
.slide .num { position:absolute; right:14px; top:10px; color:#B9BFC9;
              font-size:12px; font-weight:600; }
.notes { margin-top:12px; padding:10px 12px; background:#F7F9FC;
         border-left:3px solid #2F6FD0; border-radius:0 4px 4px 0;
         color:#4A5160; font-size:12.5px; }
"""
    head = f"<h1>{CV.esc(title)}</h1>"
    if handout:
        head += (
            '<p style="color:#8A919E;font-size:12px">'
            "本机没有 LibreOffice，以下是按大纲重排的讲义版，不代表原始版面。"
            "装了 LibreOffice 后导出 PDF 即可保留原版式。</p>"
        )
    return CV.wrap_html(title, head + "\n".join(cards), css)
