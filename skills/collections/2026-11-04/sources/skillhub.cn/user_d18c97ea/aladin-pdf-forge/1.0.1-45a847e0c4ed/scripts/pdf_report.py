#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阿拉丁·智能 PDF 文档工坊 —— 多格式导出器 (pdf_report.py)

读取 pdf_ingest.py 的 <stem>_ir.json 与 pdf_extract.py 的 structure.json，
产出：
  - pdf_preview.html   可视化看板（可折叠章节 + 表格 + 图片画廊，纯离线）
  - summary.md         大纲 + 章节速览 + 【由 Hy3 生成智能摘要】占位（模型调用时填充）
  - knowledge.json     结构化知识包（title/sections/tables/images），便于喂给 aladin-doc-forge / 知识库

纯标准库，离线可跑。
"""
import sys
import os
import json
import html
import argparse


def esc(s):
    return html.escape(str(s))


def build_html(ir, structure, asset_rel="."):
    meta = structure.get("meta", {})
    title = esc(meta.get("source", "PDF 文档"))
    sections = structure.get("sections", [])
    images = ir.get("images", [])
    outlines = ir.get("outlines", [])

    toc = ""
    body = ""
    sec_id = 0
    for s in sections:
        sec_id += 1
        lvl = s.get("level", 0)
        h = esc(s.get("heading", ""))
        text = s.get("text", "")
        if lvl in (1, 2, 3):
            toc += '<li class="lvl%d"><a href="#s%d">%s</a></li>\n' % (lvl, sec_id, h)
            body += '<section id="s%d" class="sec">\n<h%d>%s</h%d>\n' % (sec_id, lvl, h, lvl)
            if text:
                body += '<div class="para">%s</div>\n' % esc(text).replace("\n", "<br>\n")
            body += "</section>\n"
        elif lvl == 4:
            # 表格
            body += '<section id="s%d" class="sec table-sec">\n<h4>%s</h4>\n' % (sec_id, h)
            body += '<div class="mdblock">%s</div>\n</section>\n' % esc(text).replace("\n", "\n")
        else:
            if text:
                body += '<section id="s%d" class="sec">\n<div class="para">%s</div>\n</section>\n' % (
                    sec_id, esc(text).replace("\n", "<br>\n"))

    toc_html = "<ul>%s</ul>" % toc if toc else '<p class="muted">（未检测到标题层级）</p>'

    gallery = ""
    if images:
        for im in images:
            rel = "%s/%s" % (asset_rel, esc(im.get("file", "")))
            gallery += ('<figure><img src="%s" alt="%s"><figcaption>%s · %dx%d</figcaption></figure>'
                        % (rel, esc(im.get("name", "")), esc(im.get("name", "")),
                           im.get("width", 0), im.get("height", 0)))
    else:
        gallery = '<p class="muted">（未检测到内嵌图片）</p>'

    out_html = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s · 阿拉丁 PDF 文档工坊</title>
<style>
:root{--bg:#fff;--fg:#1f2933;--mut:#7b8794;--accent:#b8860b;--line:#e4e7eb;--code:#f5f7fa;}
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;color:var(--fg);background:var(--bg);line-height:1.7}
header{background:linear-gradient(135deg,#2b2118,#4a371f);color:#fff;padding:28px 32px}
header h1{margin:0 0 6px;font-size:22px}header .sub{color:#e8d9b8;font-size:13px}
.layout{display:flex;gap:0;align-items:flex-start}
nav{position:sticky;top:0;width:280px;flex:0 0 280px;height:100vh;overflow:auto;padding:18px;border-right:1px solid var(--line);background:#fafbfc}
nav h3{font-size:12px;color:var(--mut);text-transform:uppercase;letter-spacing:.05em;margin:0 0 8px}
nav ul{list-style:none;margin:0;padding:0;font-size:13px}
nav .lvl1{padding-left:0;font-weight:600}
nav .lvl2{padding-left:14px}
nav .lvl3{padding-left:28px;color:var(--mut)}
nav a{color:var(--fg);text-decoration:none;display:block;padding:3px 0}
nav a:hover{color:var(--accent)}
main{flex:1;padding:24px 36px;max-width:900px}
.sec{border-bottom:1px solid var(--line);padding:18px 0}
.sec h1,.sec h2,.sec h3,.sec h4{color:#3a2c12;scroll-margin-top:12px}
.sec h1{font-size:20px;border-left:4px solid var(--accent);padding-left:10px}
.sec h2{font-size:17px}.sec h3{font-size:15px}
.para{white-space:pre-wrap;margin:8px 0}
.mdblock{white-space:pre-wrap;background:var(--code);border:1px solid var(--line);border-radius:6px;padding:12px;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12.5px;overflow:auto}
.muted{color:var(--mut);font-size:13px}
.gallery{display:flex;flex-wrap:wrap;gap:12px}
figure{margin:0;border:1px solid var(--line);border-radius:6px;padding:8px;width:220px}
figure img{max-width:100%%;height:auto;border-radius:4px;background:#000}
figcaption{font-size:11px;color:var(--mut);margin-top:4px}
.tag{display:inline-block;background:#f0e6cf;color:#7a5c12;border-radius:10px;padding:1px 9px;font-size:11px;margin-right:6px}
.meta{margin-top:8px}.meta .tag{margin-bottom:4px}
</style></head>
<body>
<header><h1>%s</h1><div class="sub">阿拉丁·智能 PDF 文档工坊 · 离线解析报告</div>
<div class="meta">
<span class="tag">页数 %d</span><span class="tag">图片 %d</span><span class="tag">书签 %d</span><span class="tag">解析告警 %d</span>
</div></header>
<div class="layout"><nav><h3>目录</h3>%s
<h3 style="margin-top:18px">内嵌图片</h3>%s</nav>
<main>
<div class="sec"><div class="para"><b>【由 Hy3 生成智能摘要】</b><br><span class="muted">（模型调用本技能时，读取 document.md / structure.json 后在此填入结构化摘要、关键结论与可执行的问答）</span></div></div>
%s</main></div>
</body></html>
""" % (title, title, meta.get("pages", 0), meta.get("images", 0),
       meta.get("outlines", 0), len(ir.get("errors", [])), toc_html, gallery, body)
    return out_html


def build_summary_md(structure, source):
    meta = structure.get("meta", {})
    out = ["# %s · 速览\n" % (source or "PDF 文档")]
    out.append("> 由「阿拉丁·智能 PDF 文档工坊」离线解析生成。\n")
    out.append("**统计**：页数 %d ｜ 图片 %d ｜ 书签 %d\n" % (
        meta.get("pages", 0), meta.get("images", 0), meta.get("outlines", 0)))
    out.append("\n## 大纲\n")
    for s in structure.get("sections", []):
        lvl = s.get("level", 0)
        h = s.get("heading", "")
        if lvl in (1, 2, 3) and h:
            out.append("%s %s" % ("#" * lvl, h))
    out.append("\n## 章节速览\n")
    for s in structure.get("sections", []):
        lvl = s.get("level", 0)
        if lvl in (1, 2, 3):
            out.append("\n### %s\n" % s.get("heading", ""))
            if s.get("text"):
                out.append(s["text"][:600] + ("…" if len(s["text"]) > 600 else ""))
        elif lvl == 4:
            out.append("\n**%s**\n\n%s\n" % (s.get("heading", ""), s.get("text", "")))
    out.append("\n---\n\n## 智能摘要（待 Hy3 填充）\n\n")
    out.append("_调用本技能时，模型基于下方章节内容生成：一句话结论 + 3 个关键要点 + 可执行的后续问题。_\n")
    return "\n".join(out) + "\n"


def build_knowledge(ir, structure, source):
    sections = []
    for s in structure.get("sections", []):
        if s.get("level") in (1, 2, 3, 4):
            sections.append({
                "heading": s.get("heading", ""),
                "level": s.get("level"),
                "text": s.get("text", ""),
                "is_table": s.get("level") == 4,
            })
    return {
        "title": source or ir.get("source", ""),
        "meta": structure.get("meta", {}),
        "outlines": ir.get("outlines", []),
        "sections": sections,
        "images": ir.get("images", []),
        "errors": ir.get("errors", []),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ir", required=True, help="pdf_ir.json")
    ap.add_argument("--structure", required=True, help="structure.json")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--source-name", default="", help="原文件名")
    args = ap.parse_args()

    with open(args.ir, encoding="utf-8") as f:
        ir = json.load(f)
    with open(args.structure, encoding="utf-8") as f:
        structure = json.load(f)

    src = args.source_name or ir.get("source", "PDF 文档")
    os.makedirs(args.out, exist_ok=True)

    html_out = build_html(ir, structure, asset_rel=".")
    with open(os.path.join(args.out, "pdf_preview.html"), "w", encoding="utf-8") as f:
        f.write(html_out)
    with open(os.path.join(args.out, "summary.md"), "w", encoding="utf-8") as f:
        f.write(build_summary_md(structure, src))
    know = build_knowledge(ir, structure, src)
    with open(os.path.join(args.out, "knowledge.json"), "w", encoding="utf-8") as f:
        json.dump(know, f, ensure_ascii=False, indent=2)

    print("✅ 导出完成：pdf_preview.html / summary.md / knowledge.json → %s" % args.out)


if __name__ == "__main__":
    main()
