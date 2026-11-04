#!/usr/bin/env python3
"""一份克制的小 Markdown 解析器。

只认办公文档真正会用到的语法，不追求 CommonMark 全兼容：

    标题      # ~ ######
    段落      空行分隔
    列表      - / * / + ，支持两空格缩进分级
    有序列表  1. 2. 3.
    引用      >
    代码块    ``` 围栏
    表格      | a | b |  + |---|---|
    分隔线    --- / ***
    分页      <!-- pagebreak -->
    行内      **粗** *斜* `代码` [文字](链接)

产出统一的 block 列表，docx 和 pptx 两条生成链都吃它。
"""

from __future__ import annotations

import re

_INLINE = re.compile(
    r"(\*\*.+?\*\*|__.+?__|\*[^*]+?\*|_[^_]+?_|`[^`]+?`|\[[^\]]+?\]\([^)]+?\))"
)
_HEAD = re.compile(r"^(#{1,6})\s+(.*)$")
_ULI = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_OLI = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
_HR = re.compile(r"^\s*([-*_])\s*(\1\s*){2,}$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_PAGEBREAK = re.compile(r"^\s*<!--\s*pagebreak\s*-->\s*$", re.I)

# 单位换算用不到，但缩进分级要有个上限，防止异常输入把层级顶破
MAX_NEST = 4


def parse_inline(text: str) -> list[dict]:
    """把一行文本拆成带样式的 run。"""
    runs: list[dict] = []
    for piece in _INLINE.split(text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            runs.append({"text": piece[2:-2], "bold": True})
        elif piece.startswith("__") and piece.endswith("__") and len(piece) > 4:
            runs.append({"text": piece[2:-2], "bold": True})
        elif piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
            runs.append({"text": piece[1:-1], "code": True})
        elif piece.startswith("[") and "](" in piece:
            label, _, url = piece[1:-1].partition("](")
            runs.append({"text": label, "link": url})
        elif len(piece) > 2 and piece[0] in "*_" and piece[-1] == piece[0]:
            runs.append({"text": piece[1:-1], "italic": True})
        else:
            runs.append({"text": piece})
    return runs or [{"text": ""}]


def plain(text: str) -> str:
    """剥掉行内标记，拿纯文本。"""
    return "".join(r["text"] for r in parse_inline(text))


def _split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def parse(md: str) -> list[dict]:
    """Markdown 文本 -> block 列表。"""
    lines = md.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[dict] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]

        # 空行
        if not line.strip():
            i += 1
            continue

        # 分页
        if _PAGEBREAK.match(line):
            blocks.append({"type": "pagebreak"})
            i += 1
            continue

        # 代码围栏
        fence = re.match(r"^\s*```\s*([\w+-]*)\s*$", line)
        if fence:
            lang = fence.group(1)
            i += 1
            buf: list[str] = []
            while i < n and not re.match(r"^\s*```\s*$", lines[i]):
                buf.append(lines[i])
                i += 1
            i += 1  # 吃掉收尾围栏
            blocks.append({"type": "code", "lang": lang, "text": "\n".join(buf)})
            continue

        # 分隔线（要放在列表判断之前，否则 --- 会被当成空列表项）
        if _HR.match(line):
            blocks.append({"type": "hr"})
            i += 1
            continue

        # 标题
        h = _HEAD.match(line)
        if h:
            blocks.append(
                {
                    "type": "heading",
                    "level": len(h.group(1)),
                    "text": h.group(2).strip(),
                    "runs": parse_inline(h.group(2).strip()),
                }
            )
            i += 1
            continue

        # 表格：首行含 |，次行是分隔行
        if "|" in line and i + 1 < n and _TABLE_SEP.match(lines[i + 1]):
            header = _split_row(line)
            i += 2
            rows: list[list[str]] = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append(_split_row(lines[i]))
                i += 1
            width = len(header)
            rows = [(r + [""] * width)[:width] for r in rows]
            blocks.append({"type": "table", "header": header, "rows": rows})
            continue

        # 引用
        if line.lstrip().startswith(">"):
            buf = []
            while i < n and lines[i].lstrip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            blocks.append({"type": "quote", "text": " ".join(x for x in buf if x)})
            continue

        # 列表
        ol = _OLI.match(line)
        ul = _ULI.match(line)
        if ol or ul:
            ordered = bool(ol)
            buf_items: list[dict] = []
            while i < n:
                cur_ol = _OLI.match(lines[i])
                cur_ul = _ULI.match(lines[i])
                if not (cur_ol or cur_ul):
                    break
                m = cur_ol or cur_ul
                indent = len(m.group(1).replace("\t", "  "))
                txt = m.group(3) if cur_ol else m.group(2)
                buf_items.append(
                    {
                        "type": "list",
                        "ordered": bool(cur_ol),
                        "level": min(indent // 2, MAX_NEST),
                        "text": txt.strip(),
                        "runs": parse_inline(txt.strip()),
                    }
                )
                i += 1
            # 有序/无序混排时以首个为准，保持视觉一致
            for it in buf_items:
                it["ordered"] = ordered
            blocks.extend(buf_items)
            continue

        # 段落：连续非空行合并
        buf = []
        while i < n and lines[i].strip() and not (
            _HEAD.match(lines[i])
            or _ULI.match(lines[i])
            or _OLI.match(lines[i])
            or _HR.match(lines[i])
            or _PAGEBREAK.match(lines[i])
            or lines[i].lstrip().startswith(">")
            or re.match(r"^\s*```", lines[i])
        ):
            buf.append(lines[i].strip())
            i += 1
        text = " ".join(buf)
        blocks.append({"type": "para", "text": text, "runs": parse_inline(text)})

    return blocks


def outline(blocks: list[dict], level: int = 2) -> list[dict]:
    """按指定标题级别切段：每段一组 block，供「一页/一文件一标题」使用。"""
    groups: list[dict] = []
    cur: dict | None = None
    for b in blocks:
        if b["type"] == "heading" and b["level"] == level:
            cur = {"title": b["text"], "blocks": []}
            groups.append(cur)
        elif b["type"] == "heading" and b["level"] < level:
            cur = None
        else:
            if cur is not None:
                cur["blocks"].append(b)
    return groups
