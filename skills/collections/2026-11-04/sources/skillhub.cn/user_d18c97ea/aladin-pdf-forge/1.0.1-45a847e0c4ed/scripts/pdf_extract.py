#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阿拉丁·智能 PDF 文档工坊 —— 结构化抽取器 (pdf_extract.py)

读取 pdf_ingest.py 产出的 <stem>_ir.json，做阅读顺序重建 + 标题/段落切分 +
表格(坐标法)检测，输出：
  - document.md      重建后的可读文档（标题分级 + 段落 + 表格 Markdown）
  - tables.csv       所有检测到的表格（长表）
  - structure.json   结构化：{meta, sections[], tables[], images[]}

纯标准库，离线可跑。
"""
import sys
import os
import re
import json
import argparse


def build_lines(page):
    """把一页 blocks 按 (y 行 → x 升序) 重排成阅读顺序行。"""
    blocks = page.get("blocks", [])
    if not blocks:
        return []
    # 按 y 聚类成行（容差）
    tol = 3.0
    rows = []
    for b in sorted(blocks, key=lambda x: (-x.get("y", 0), x.get("x", 0))):
        placed = False
        for r in rows:
            if abs(r["y"] - b.get("y", 0)) <= tol:
                r["items"].append(b)
                placed = True
                break
        if not placed:
            rows.append({"y": b.get("y", 0), "items": [b]})
    # 每行按 x 升序，拼成文本
    lines = []
    for r in rows:
        items = sorted(r["items"], key=lambda x: x.get("x", 0))
        text = "".join(it.get("text", "") for it in items)
        # x 序列（用于表格列识别）
        xs = [round(it.get("x", 0)) for it in items]
        sizes = [it.get("size", 0) for it in items if it.get("size")]
        lines.append({
            "y": round(r["y"], 1),
            "text": text.strip(),
            "x": xs,
            "size": max(sizes) if sizes else 0,
            "n": len(items),
        })
    return lines


def detect_tables(lines):
    """坐标法检测表格：连续多行共享相同多列 x 签名。返回 [ {rows:[[cell,...]], y_range} ]。"""
    tables = []
    sig_tol = 8
    i = 0
    n = len(lines)
    used = [False] * n
    while i < n:
        sig = lines[i]["x"]
        if len(sig) < 2 or used[i]:
            i += 1
            continue
        # 找后续共享该签名的连续行
        group = [i]
        j = i + 1
        while j < n and not used[j]:
            if len(lines[j]["x"]) == len(sig):
                ok = all(abs(lines[j]["x"][k] - sig[k]) <= sig_tol for k in range(len(sig)))
                if ok:
                    group.append(j)
                    j += 1
                    continue
            # 允许中间插入单行文本？简化：只连续
            break
        if len(group) >= 2:
            rows = []
            for gi in group:
                used[gi] = True
                items = []
                # 用原始 blocks 按 x 列切分？这里直接用行内 x 段
                rows.append(lines[gi])
            tables.append({"lines": group, "rows": rows, "cols": len(sig)})
            # 不推进 i（已标记 used），继续
        i += 1
    return tables


def line_to_cells(line, ncols):
    """把一行按 x 列数切成 ncols 个 cell。"""
    items = sorted(
        [b for b in line.get("_raw", [])],
        key=lambda x: x.get("x", 0),
    )
    if not items:
        return [line["text"]]
    # 简单：按 x 排序直接取文本
    return [b.get("text", "") for b in items]


def classify_heading(line, median_size):
    """返回 (level[int] or 0, ) —— 0 表示普通段落。"""
    t = line["text"]
    if not t:
        return 0
    size = line["size"] or median_size
    short = len(t) <= 40
    no_tail = not t[-1] in "。，、；：,.;:"
    # 编号模式：1. / 1.1 / 第一章 / 第1节 / 【】 / 大写标题
    pat = re.match(r"^(第[一二三四五六七八九十\d]+[章节篇部条]|[\d]+\.[\d]+\.?|[\d]+\.?\s*|【[^】]+】|\[[^\]]+\])", t)
    if median_size > 0:
        ratio = size / median_size if median_size else 1
        if ratio >= 1.5 and short:
            return 1
        if ratio >= 1.25 and short:
            return 2
    if pat and short:
        return 2 if pat.group(1).startswith("第") or re.match(r"^\d+\.", t) else 3
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ir", required=True, help="pdf_ir.json 路径")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--source-name", default="", help="原文件名(用于 meta)")
    args = ap.parse_args()

    with open(args.ir, encoding="utf-8") as f:
        ir = json.load(f)

    md_parts = []
    sections = []
    all_tables = []
    cur = {"heading": None, "level": 0, "text": []}

    def flush():
        if cur["heading"] or cur["text"]:
            sections.append({
                "heading": cur["heading"] or "",
                "level": cur["level"],
                "text": "\n".join(cur["text"]).strip(),
            })
        cur["heading"] = None
        cur["level"] = 0
        cur["text"] = []

    page_no = 0
    for page in ir.get("page_blocks", []):
        page_no += 1
        lines = build_lines(page)
        # 中位数字号
        sizes = [l["size"] for l in lines if l["size"]]
        median_size = (sorted(sizes)[len(sizes) // 2] if sizes else 0)
        tables = detect_tables(lines)
        table_line_idx = set()
        for tb in tables:
            table_line_idx.update(tb["lines"])

        # 标题分级 + 段落
        for idx, line in enumerate(lines):
            if idx in table_line_idx:
                continue
            lvl = classify_heading(line, median_size)
            if lvl:
                flush()
                cur["heading"] = line["text"]
                cur["level"] = lvl
            else:
                if line["text"]:
                    cur["text"].append(line["text"])
        # 表格
        for ti, tb in enumerate(tables, 1):
            flush()
            rows = []
            for li in tb["lines"]:
                items = sorted(
                    [b for b in page["blocks"] if abs(b.get("y", 0) - lines[li]["y"]) <= 3],
                    key=lambda x: x.get("x", 0),
                )
                cells = [b.get("text", "") for b in items]
                rows.append(cells)
            # 规整列数
            maxc = max((len(r) for r in rows), default=0)
            for r in rows:
                while len(r) < maxc:
                    r.append("")
            table_md = "| " + " | ".join(rows[0]) + " |\n"
            table_md += "| " + " | ".join(["---"] * maxc) + " |\n"
            for r in rows[1:]:
                table_md += "| " + " | ".join(r) + " |\n"
            sections.append({"heading": "表格%d" % ti, "level": 4, "text": table_md.strip()})
            all_tables.append({"page": page_no, "index": ti, "rows": rows})

    flush()

    # 组装 document.md
    md = "# %s\n\n" % (args.source_name or ir.get("source", "文档"))
    if ir.get("outlines"):
        md += "## 目录\n\n"
        for o in ir["outlines"]:
            md += "  " * o.get("depth", 0) + "- " + o["title"] + "\n"
        md += "\n"
    for s in sections:
        if s["level"] in (1, 2, 3):
            md += "\n%s %s\n\n" % ("#" * s["level"], s["heading"])
            if s["text"]:
                md += s["text"] + "\n"
        elif s["level"] == 4:
            md += "\n" + s["text"] + "\n\n"
        else:
            if s["text"]:
                md += s["text"] + "\n\n"

    # tables.csv
    csv_lines = ["page,table_index,row_index,cell_index,content"]
    for tb in all_tables:
        for ri, row in enumerate(tb["rows"]):
            for ci, cell in enumerate(row):
                csv_lines.append("%d,%d,%d,%d,%s" % (
                    tb["page"], tb["index"], ri, ci, cell.replace(",", "，").replace("\n", " ")))
    csv = "\n".join(csv_lines) + "\n"

    structure = {
        "meta": {
            "source": ir.get("source"),
            "pages": ir.get("pages"),
            "images": len(ir.get("images", [])),
            "outlines": len(ir.get("outlines", [])),
        },
        "sections": sections,
        "tables": all_tables,
        "images": ir.get("images", []),
    }

    os.makedirs(args.out, exist_ok=True)
    stem = os.path.splitext(os.path.basename(args.ir))[0].replace("_ir", "")
    with open(os.path.join(args.out, "document.md"), "w", encoding="utf-8") as f:
        f.write(md)
    with open(os.path.join(args.out, "tables.csv"), "w", encoding="utf-8") as f:
        f.write(csv)
    with open(os.path.join(args.out, "structure.json"), "w", encoding="utf-8") as f:
        json.dump(structure, f, ensure_ascii=False, indent=2)

    print("✅ 抽取完成：%d 段落/标题, %d 表格, %d 图片" % (
        len([s for s in sections if s["level"] != 4]),
        len(all_tables), len(ir.get("images", []))))
    print("   document.md / tables.csv / structure.json 已写入 %s" % args.out)


if __name__ == "__main__":
    main()
