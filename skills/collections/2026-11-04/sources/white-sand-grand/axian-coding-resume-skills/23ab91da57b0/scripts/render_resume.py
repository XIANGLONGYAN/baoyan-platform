#!/usr/bin/env python3
"""简历渲染器 — axian-coding-resume-skills

把 Markdown 简历渲染成自包含的 A4 打印级 HTML；若本机存在可用的 PDF 引擎，
再顺带导出 PDF。只用 Python 标准库。

为什么自己写 Markdown 渲染而不用第三方库：
  简历用到的 Markdown 是很小的子集（标题/列表/粗体/链接/表格/引用），
  自带渲染让这个 skill 真正零依赖，且能对"姓名下方第一段是联系方式"
  这类简历专属语义做特殊处理。

用法：
    python3 render_resume.py output/resume.md
    python3 render_resume.py output/resume.md --pdf
    python3 render_resume.py output/resume.md -o output/resume.html --css my.css
"""

import argparse
import html
import os
import re
import shutil
import subprocess
import sys

DEFAULT_CSS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "resume.css")


# ---------------------------------------------------------------- 行内元素

def render_inline(text):
    """处理行内语法。顺序要紧：先抽出代码，再处理强调，否则代码里的 * 会被吃掉。"""
    text = html.escape(text, quote=False)

    stash = []

    def keep(match):
        stash.append(match.group(1))
        return f"\x00{len(stash) - 1}\x00"

    text = re.sub(r"`([^`]+)`", keep, text)

    # 链接与自动链接
    text = re.sub(r"\[([^\]]*)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"(?<![\"'>=])\b((?:https?://|mailto:)[^\s<)]+)", r'<a href="\1">\1</a>', text)

    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", text)

    text = re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{stash[int(m.group(1))]}</code>", text)
    return text


# ---------------------------------------------------------------- 块级元素

BULLET_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
ORDERED_RE = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
HR_RE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|[\s:|-]*$")


def split_row(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render_markdown(text):
    """把简历 Markdown 转成 HTML 片段。"""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    list_stack = []   # [(标签, 缩进, 是否嵌套在 li 内)]
    para = []
    quote = []
    i = 0

    def close_lists(to_indent=-1):
        while list_stack and list_stack[-1][1] > to_indent:
            tag, _, nested = list_stack.pop()
            out.append(f"</{tag}>")
            if nested:
                out.append("</li>")

    def flush_para():
        if para:
            out.append(f"<p>{render_inline(' '.join(para).strip())}</p>")
            para.clear()

    def flush_quote():
        if quote:
            out.append("<blockquote>")
            out.append(f"<p>{render_inline(' '.join(quote).strip())}</p>")
            out.append("</blockquote>")
            quote.clear()

    def flush_all(to_indent=-1):
        flush_para()
        flush_quote()
        close_lists(to_indent)

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # 空行：段落/引用结束，但列表可以跨空行延续
        if not stripped:
            flush_para()
            flush_quote()
            i += 1
            continue

        # 围栏代码块
        if stripped.startswith("```") or stripped.startswith("~~~"):
            fence = stripped[:3]
            flush_all()
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                body.append(html.escape(lines[i], quote=False))
                i += 1
            i += 1
            out.append("<pre><code>" + "\n".join(body) + "</code></pre>")
            continue

        if HR_RE.match(line):
            flush_all()
            out.append("<hr/>")
            i += 1
            continue

        heading = HEADING_RE.match(line)
        if heading:
            flush_all()
            level = len(heading.group(1))
            out.append(f"<h{level}>{render_inline(heading.group(2).strip())}</h{level}>")
            i += 1
            continue

        # 表格：当前行像表头，且下一行是分隔行
        if "|" in stripped and i + 1 < len(lines) and TABLE_SEP_RE.match(lines[i + 1]):
            flush_all()
            header = split_row(lines[i])
            i += 2
            out.append("<table><thead><tr>")
            out += [f"<th>{render_inline(c)}</th>" for c in header]
            out.append("</tr></thead><tbody>")
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                cells = split_row(lines[i])
                cells += [""] * (len(header) - len(cells))
                out.append("<tr>" + "".join(
                    f"<td>{render_inline(c)}</td>" for c in cells[:len(header)]
                ) + "</tr>")
                i += 1
            out.append("</tbody></table>")
            continue

        if stripped.startswith(">"):
            flush_para()
            close_lists()
            quote.append(stripped.lstrip("> ").strip())
            i += 1
            continue

        bullet = BULLET_RE.match(line)
        ordered = None if bullet else ORDERED_RE.match(line)
        item = bullet or ordered
        if item:
            flush_para()
            flush_quote()
            indent = len(item.group(1).expandtabs(4))
            tag = "ul" if bullet else "ol"

            close_lists(indent)
            if not list_stack or list_stack[-1][1] < indent:
                # 嵌套列表要放进上一个 <li> 内部：<ul> 的直接子元素只能是 <li>
                nested = bool(list_stack) and bool(out) and out[-1].endswith("</li>")
                if nested:
                    out[-1] = out[-1][: -len("</li>")]
                out.append(f"<{tag}>")
                list_stack.append((tag, indent, nested))
            elif list_stack[-1][0] != tag:
                prev_tag, _, prev_nested = list_stack.pop()
                out.append(f"</{prev_tag}>")
                out.append(f"<{tag}>")
                list_stack.append((tag, indent, prev_nested))

            out.append(f"<li>{render_inline(item.group(2).strip())}</li>")
            i += 1
            continue

        # 普通段落：列表项下方的缩进续行归入上一个 li，否则起新段落
        if list_stack and line.startswith(("  ", "\t")):
            if out and out[-1].endswith("</li>"):
                out[-1] = out[-1][:-len("</li>")] + " " + render_inline(stripped) + "</li>"
                i += 1
                continue

        close_lists()
        para.append(stripped)
        i += 1

    flush_all()
    return "\n".join(out)


# ---------------------------------------------------------------- HTML 组装

PAGE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{title}</title>
<style>
{css}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def build_html(md_text, css, title, lang="zh-CN"):
    body = render_markdown(md_text)
    if not title:
        first_h1 = re.search(r"^#\s+(.+)$", md_text, re.M)
        title = first_h1.group(1).strip() if first_h1 else "简历"
    return PAGE.format(lang=lang, title=html.escape(title), css=css, body=body)


# ---------------------------------------------------------------- PDF 导出

CHROME_NAMES = [
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
    "microsoft-edge", "microsoft-edge-stable", "brave-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
]


def export_pdf(html_path, pdf_path):
    """依次尝试可用的 PDF 引擎。返回引擎名，全部不可用返回 None。"""
    # 1. weasyprint：排版最贴近 CSS 规范
    try:
        from weasyprint import HTML  # noqa: PLC0415
        HTML(filename=html_path).write_pdf(pdf_path)
        return "weasyprint"
    except ImportError:
        pass
    except Exception as exc:
        print(f"weasyprint 可用但导出失败：{exc}", file=sys.stderr)

    # 2. Chrome/Edge 无头模式：普及率最高
    for name in CHROME_NAMES:
        exe = shutil.which(name) if not os.path.isabs(name) else (
            name if os.path.exists(name) else None
        )
        if not exe:
            continue
        cmd = [
            exe, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--no-pdf-header-footer",
            f"--print-to-pdf={os.path.abspath(pdf_path)}",
            "file://" + os.path.abspath(html_path),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 0:
            return os.path.basename(exe)
        if proc.returncode != 0 and proc.stderr:
            print(f"{name} 导出失败：{proc.stderr.strip()[:200]}", file=sys.stderr)

    # 3. wkhtmltopdf：老牌但对现代 CSS 支持有限
    if shutil.which("wkhtmltopdf"):
        try:
            subprocess.run(
                ["wkhtmltopdf", "--enable-local-file-access", "--page-size", "A4",
                 html_path, pdf_path],
                capture_output=True, text=True, timeout=120, check=True,
            )
            return "wkhtmltopdf"
        except (OSError, subprocess.SubprocessError):
            pass

    return None


# ---------------------------------------------------------------- 入口

def main():
    ap = argparse.ArgumentParser(description="把 Markdown 简历渲染成 A4 打印级 HTML / PDF")
    ap.add_argument("input", help="Markdown 简历文件")
    ap.add_argument("-o", "--out", help="HTML 输出路径（默认与输入同名换 .html）")
    ap.add_argument("--pdf", action="store_true", help="同时尝试导出 PDF")
    ap.add_argument("--css", default=DEFAULT_CSS, help="自定义样式表路径")
    ap.add_argument("--title", help="HTML 标题（默认取第一个 # 标题）")
    ap.add_argument("--lang", default="zh-CN", help="html lang 属性，英文简历传 en")
    args = ap.parse_args()

    if not os.path.isfile(args.input):
        raise SystemExit(f"找不到输入文件: {args.input}")

    with open(args.input, "r", encoding="utf-8") as fh:
        md_text = fh.read()

    try:
        with open(args.css, "r", encoding="utf-8") as fh:
            css = fh.read()
    except OSError:
        raise SystemExit(f"找不到样式表: {args.css}")

    out_html = args.out or os.path.splitext(args.input)[0] + ".html"
    out_dir = os.path.dirname(os.path.abspath(out_html))
    os.makedirs(out_dir, exist_ok=True)

    with open(out_html, "w", encoding="utf-8") as fh:
        fh.write(build_html(md_text, css, args.title, args.lang))
    print(f"HTML 已生成: {out_html}")

    if args.pdf:
        out_pdf = os.path.splitext(out_html)[0] + ".pdf"
        engine = export_pdf(out_html, out_pdf)
        if engine:
            print(f"PDF 已生成: {out_pdf}（引擎: {engine}）")
        else:
            print(
                "未找到可用的 PDF 引擎，HTML 已生成完毕。\n"
                "  取 PDF 的两种办法：\n"
                f"    1) 浏览器打开 {out_html}，Ctrl+P / Cmd+P → 目标选\"另存为 PDF\"，\n"
                "       页边距选\"默认\"，勾选\"背景图形\"；\n"
                "    2) 装一个引擎：pip install weasyprint（或安装 Chrome）后重跑本命令。",
                file=sys.stderr,
            )


if __name__ == "__main__":
    main()
