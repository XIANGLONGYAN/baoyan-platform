#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
inject_edit_ids.py — 生成期注入器（paper-deck-reveal 的批注工具配套）

WHAT  : 给 reveal.js deck 的 index.html 里「可批注块」打上稳定的 data-edit-id，并给 deck 根
        (.reveal) 打 data-deck-id。这是 deck_edit_overlay.js 三层定位的第 1 层（稳定主键），
        也是 pin 跨刷新复原、Agent 秒级定位的命门。
WHY   : data-edit-id 是生成期就能埋的「我们独有优势」——比运行时选择器更稳。打在装配期，
        每篇 deck 自带，换肤 / 重排不影响（id 锚的是语义块，不是坐标）。
HOW   : 无损改写——只把 ` data-edit-id="..."` 插进已存在的开始标签里，其余字节（文本 / 注释 /
        空白 / SVG / 演讲者备注）一律不动。幂等：已带 id 的元素跳过；干净重跑 0 改动。
ID    : e-s{NN}-{label}-{seq}
        NN  = 幻灯 1-based DOM 序（.slides > section 的位置，与 reveal slideNumber 对齐）
        label = h1..h4 用标签；有 class 用首个非状态 class（去非字母数字）；td/th 无 class 用 cell；否则标签
        seq = 同一页同一 label 的出现序（1-based），并避开既有 id 冲突

可批注块的判定（任一成立即打 id，且必须在某张幻灯 section 内、不在 svg/演讲者备注/脚本内）：
  1) 标签 ∈ {h1,h2,h3,h4,p,li,td,th,table,blockquote,dt,dd,figcaption,img}
  2) 或 class 含 "card"（卡片组件，跨 deck 通用命名）
  3) 或 <div> 有 class 且不含块级子元素（叶子文本块，如 callout / phenom-name）
另：每张幻灯 section 自身也打 e-s{NN}-slide-1，作为元素态选择的兜底落点。

用法：
  python3 inject_edit_ids.py <index.html 或 deck 目录> [--deck-id ID] [--dry-run]
"""

import argparse
import os
import re
import sys
from html.parser import HTMLParser

EXPLICIT_TAGS = {"h1", "h2", "h3", "h4", "p", "li", "td", "th",
                 "table", "blockquote", "dt", "dd", "figcaption", "img"}
HEADING_TAGS = {"h1", "h2", "h3", "h4"}
VOID_TAGS = {"img", "br", "hr", "input", "meta", "link", "source", "wbr",
             "area", "base", "col", "embed", "param", "track"}
# 行内级标签：用于判定一个 div 是否为「叶子文本块」（不含块级子元素）
INLINE_TAGS = {"span", "b", "strong", "em", "i", "a", "br", "cite", "sup", "sub",
               "small", "code", "mark", "u", "s", "abbr", "time", "img", "q",
               "kbd", "samp", "var", "bdi", "bdo", "wbr", "del", "ins", "ruby"}
SKIP_CONTAINER_TAGS = {"svg", "script", "style"}


class El:
    __slots__ = ("tag", "attrs", "raw", "offset", "slide", "skip",
                 "is_top_section", "has_block_child", "is_void", "_entered_skip")

    def __init__(self, tag, attrs, raw, offset, slide, skip, is_top_section, is_void):
        self.tag = tag
        self.attrs = attrs            # dict name->value (lowercased names)
        self.raw = raw                # exact source of the start tag
        self.offset = offset          # absolute char offset of '<'
        self.slide = slide            # 1-based slide index, or None
        self.skip = skip              # inside svg/notes/script/style → don't tag
        self.is_top_section = is_top_section
        self.has_block_child = False
        self.is_void = is_void


class Collector(HTMLParser):
    def __init__(self, line_starts):
        super().__init__(convert_charrefs=True)
        self.line_starts = line_starts
        self.stack = []          # list[El]
        self.records = []        # all elements in document order
        self.slide_counter = 0
        self.current_slide = None
        self.skip_depth = 0      # >0 → inside svg/script/style/notes subtree
        self.reveal_el = None    # the .reveal deck-root element (first one)

    def _offset(self):
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

    def _classes(self, attrs):
        c = attrs.get("class", "") or ""
        return [t for t in c.split() if t]

    def _enter(self, tag, attrs_list, is_void):
        attrs = {}
        for k, v in attrs_list:
            attrs[k.lower()] = v if v is not None else ""
        off = self._offset()
        raw = self.get_starttag_text() or ""
        classes = self._classes(attrs)

        # parent context
        parent = self.stack[-1] if self.stack else None

        # top-level slide section = <section> whose parent div has class 'slides'
        is_top_section = False
        if tag == "section" and parent and "slides" in self._classes(parent.attrs):
            is_top_section = True

        # record deck root (.reveal)
        if self.reveal_el is None and tag == "div" and "reveal" in classes:
            # will be filled below after El created
            pass

        skip = self.skip_depth > 0
        slide = self.current_slide

        el = El(tag, attrs, raw, off, slide, skip, is_top_section, is_void)

        if self.reveal_el is None and tag == "div" and "reveal" in classes:
            self.reveal_el = el

        if is_top_section:
            self.slide_counter += 1
            self.current_slide = self.slide_counter
            el.slide = self.slide_counter

        self.records.append(el)

        # update skip context for subtree
        entering_skip = (tag in SKIP_CONTAINER_TAGS) or \
                        (tag == "aside" and "notes" in classes)
        if not is_void:
            self.stack.append(el)
            if entering_skip:
                self.skip_depth += 1
                el._entered_skip = True  # type: ignore[attr-defined]
            else:
                el._entered_skip = False  # type: ignore[attr-defined]
        return el

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        is_void = tag in VOID_TAGS
        self._enter(tag, attrs, is_void)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        self._enter(tag, attrs, True)

    def handle_endtag(self, tag):
        tag = tag.lower()
        # pop until matching tag (tolerate minor imbalance)
        idx = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i].tag == tag:
                idx = i
                break
        if idx is None:
            return
        # pop everything from idx upward
        while len(self.stack) - 1 >= idx:
            el = self.stack.pop()
            if getattr(el, "_entered_skip", False):
                self.skip_depth -= 1
            # propagate block-child info to new parent
            parent = self.stack[-1] if self.stack else None
            if parent is not None and el.tag not in INLINE_TAGS:
                parent.has_block_child = True
            if el.is_top_section:
                self.current_slide = None


def sanitize_label(token):
    return re.sub(r"[^a-z0-9]", "", token.lower())


def derive_label(el):
    if el.tag in HEADING_TAGS:
        return el.tag
    classes = [t for t in (el.attrs.get("class", "") or "").split() if t]
    # skip reveal state classes when picking a label class
    classes = [c for c in classes if not re.match(
        r"^(present|past|future|visible|stack|fragment)", c)]
    if classes:
        lab = sanitize_label(classes[0])
        if lab:
            return lab
    if el.tag in ("td", "th"):
        return "cell"
    return el.tag


def should_tag(el):
    if el.slide is None or el.skip:
        return False
    if "data-edit-id" in el.attrs:
        return False
    if el.is_top_section:
        return True
    tag = el.tag
    classes = [t for t in (el.attrs.get("class", "") or "").split() if t]
    if tag in EXPLICIT_TAGS:
        return True
    if any("card" in c.lower() for c in classes):
        return True
    if tag == "div" and classes and not el.has_block_child:
        return True
    return False


def splice_attr(raw, attr_str):
    """Insert attr_str (leading space included) right before the closing > or />."""
    i = raw.rfind(">")
    if i < 0:
        return raw  # malformed; leave as-is
    if i >= 1 and raw[i - 1] == "/":
        ins = i - 1
        # keep a space before /> if needed
        return raw[:ins].rstrip() + attr_str + " " + raw[ins:]
    return raw[:i].rstrip() + attr_str + raw[i:]


def derive_deck_id(index_path, override):
    if override:
        return override
    deck_dir = os.path.basename(os.path.dirname(os.path.abspath(index_path)))
    tokens = re.findall(r"[A-Za-z0-9]+", deck_dir)
    slug = "-".join(t.lower() for t in tokens)
    if not slug:
        slug = "deck-" + format(abs(hash(deck_dir)) % 0xFFFFFF, "x")
    return slug


def process(index_path, deck_id_override=None, dry_run=False):
    with open(index_path, "r", encoding="utf-8") as f:
        src = f.read()

    # precompute line start offsets (1-based lines)
    line_starts = [0]
    for line in src.splitlines(keepends=True):
        line_starts.append(line_starts[-1] + len(line))

    parser = Collector(line_starts)
    parser.feed(src)
    parser.close()

    # pre-scan existing ids (idempotency / collision avoidance)
    existing = set(re.findall(r'data-edit-id="([^"]+)"', src))

    edits = []  # (offset, old_len, new_text)
    counters = {}  # (slide, label) -> seq
    tagged = 0

    for el in parser.records:
        if not should_tag(el):
            continue
        slide = el.slide
        if el.is_top_section:
            label, seq = "slide", 1
            eid = "e-s%02d-%s-%d" % (slide, label, seq)
            while eid in existing:
                seq += 1
                eid = "e-s%02d-%s-%d" % (slide, label, seq)
        else:
            label = derive_label(el)
            key = (slide, label)
            seq = counters.get(key, 0) + 1
            eid = "e-s%02d-%s-%d" % (slide, label, seq)
            while eid in existing:
                seq += 1
                eid = "e-s%02d-%s-%d" % (slide, label, seq)
            counters[key] = seq
        existing.add(eid)

        # verify raw matches at offset (guard against any offset drift)
        if src[el.offset:el.offset + len(el.raw)] != el.raw:
            continue
        new_raw = splice_attr(el.raw, ' data-edit-id="%s"' % eid)
        if new_raw != el.raw:
            edits.append((el.offset, len(el.raw), new_raw))
            tagged += 1

    # deck root data-deck-id
    deck_id = derive_deck_id(index_path, deck_id_override)
    deck_root_added = False
    rv = parser.reveal_el
    if rv is not None:
        if "data-deck-id" not in rv.attrs:
            if src[rv.offset:rv.offset + len(rv.raw)] == rv.raw:
                new_raw = splice_attr(rv.raw, ' data-deck-id="%s"' % deck_id)
                edits.append((rv.offset, len(rv.raw), new_raw))
                deck_root_added = True
        else:
            deck_id = rv.attrs.get("data-deck-id") or deck_id

    # apply edits descending by offset (so earlier offsets stay valid)
    edits.sort(key=lambda e: e[0], reverse=True)
    out = src
    for off, old_len, new_text in edits:
        out = out[:off] + new_text + out[off + old_len:]

    if not dry_run:
        with open(index_path, "w", encoding="utf-8") as f:
            f.write(out)

    return {
        "tagged": tagged,
        "deck_id": deck_id,
        "deck_root_added": deck_root_added,
        "slides": parser.slide_counter,
        "dry_run": dry_run,
    }


def resolve_index(path):
    if os.path.isdir(path):
        cand = os.path.join(path, "index.html")
        if os.path.isfile(cand):
            return cand
        sys.exit("找不到 index.html：%s" % cand)
    if os.path.isfile(path):
        return path
    sys.exit("路径不存在：%s" % path)


def main():
    ap = argparse.ArgumentParser(description="给 reveal deck 注入 data-edit-id / data-deck-id（幂等）")
    ap.add_argument("target", help="index.html 路径或 deck 目录")
    ap.add_argument("--deck-id", default=None, help="覆盖自动推断的 deckId")
    ap.add_argument("--dry-run", action="store_true", help="只统计、不写回")
    args = ap.parse_args()

    index_path = resolve_index(args.target)
    res = process(index_path, args.deck_id, args.dry_run)
    print("[inject_edit_ids] 文件: %s" % index_path)
    print("  幻灯数: %d" % res["slides"])
    print("  打标元素: %d 个%s" % (res["tagged"], "（dry-run，未写回）" if res["dry_run"] else ""))
    print("  deckId: %s%s" % (res["deck_id"], "（新增 data-deck-id 到 .reveal）" if res["deck_root_added"] else "（已存在/未改）"))


if __name__ == "__main__":
    main()
