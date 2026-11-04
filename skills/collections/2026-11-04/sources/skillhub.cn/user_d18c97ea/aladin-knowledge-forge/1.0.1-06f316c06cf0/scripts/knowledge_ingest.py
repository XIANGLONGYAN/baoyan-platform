#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
knowledge_ingest.py —— 阿拉丁·个人知识库工作台 · 输入归一层
把多种来源（Markdown / 纯文本 / Word docx / CSV 批量 / JSON / 整个笔记目录）
统一归一为标准输入记录（IR: aladin.kb-ir/v1），自适应 GB18030/UTF-8/UTF-16
编码，按 (标题 + 正文指纹) 去重。纯标准库、零 API、零密钥、离线可跑。

支持：
- 单文件：.md / .txt / .docx
- 批量 CSV：表头支持中英别名（标题/正文，或 title/body/note/content）
- 批量 JSON：[{"title","body"}] 或 {"notes":[...]} 或 {"records":[...]}
- 目录：传入一个目录，递归收集其中所有 .md / .txt 笔记
- 内联：`标题|正文` 行格式（不含正文的脏数据会被跳过）
"""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import datetime
import glob

IR_VERSION = "aladin.kb-ir/v1"

TITLE_ALIASES = ("title", "标题", "题目", "name", "笔记标题", "主题", "doc_title", "note_title")
BODY_ALIASES = ("body", "text", "content", "正文", "内容", "笔记", "笔记正文", "全文",
                "doc_text", "abstract", "note", "note_body", "markdown")


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def decode_text(raw):
    """自适应编码：utf-8-sig -> utf-8 -> gb18030 -> utf-16 -> 容错。"""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def extract_docx(path):
    """用标准库 zipfile 轻量抽取 docx 纯文本（best-effort）。"""
    try:
        import zipfile
        z = zipfile.ZipFile(path)
        xml = z.read("word/document.xml").decode("utf-8", "replace")
        paras = re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)
        out = []
        for p in paras:
            texts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", p, re.S)
            line = "".join(texts)
            line = re.sub(r"<[^>]+>", "", line)
            out.append(line)
        return "\n".join(out)
    except Exception:
        return ""


def split_records(text, sep="|"):
    """支持 `标题|正文` 的行格式。"""
    recs = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if sep in line and not line.startswith(("#", ">", "【")):
            a, _, b = line.partition(sep)
            recs.append((a.strip(), b.strip()))
    return recs


def norm_alias(headers):
    low = {str(h).strip().lower(): h for h in headers}
    zh = {str(h).strip(): h for h in headers}

    def find(aliases):
        for a in aliases:
            if a.lower() in low:
                return low[a.lower()]
            if a in zh:
                return zh[a]
        return None

    return find


def parse_csv(path):
    raw = read_bytes(path)
    text = decode_text(raw)
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return []
    get_col = norm_alias(reader.fieldnames)
    tcol = get_col(TITLE_ALIASES)
    bcol = get_col(BODY_ALIASES)
    recs = []
    for row in reader:
        title = (row.get(tcol) or "").strip() if tcol else ""
        body = (row.get(bcol) or "").strip() if bcol else ""
        if not body and not title:
            continue
        recs.append((title, body))
    return recs


def parse_json(path):
    raw = read_bytes(path)
    data = json.loads(decode_text(raw))
    items = []
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        for k in ("notes", "records", "articles", "items", "data", "list", "docs"):
            if isinstance(data.get(k), list):
                items = data[k]
                break
        else:
            if any(k in data for k in ("title", "body", "text", "正文", "内容", "note")):
                items = [data]
    recs = []
    for it in items:
        if not isinstance(it, dict):
            continue
        low = {str(k).strip().lower(): v for k, v in it.items()}
        zh = {str(k).strip(): v for k, v in it.items()}

        def g(aliases):
            for a in aliases:
                if a.lower() in low:
                    return low[a.lower()]
                if a in zh:
                    return zh[a]
            return None

        title = str(g(TITLE_ALIASES) or "").strip()
        body = str(g(BODY_ALIASES) or "").strip()
        if not title and not body:
            continue
        recs.append((title, body))
    return recs


def parse_single(path):
    """Markdown / 纯文本 / docx：整体作为一篇笔记；首行像标题则抽出。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        body = extract_docx(path)
    else:
        body = decode_text(read_bytes(path))
    title = os.path.splitext(os.path.basename(path))[0]
    title = re.sub(r"^\d+[\-_]\s*", "", title)  # 去掉 01- 前缀
    lines = body.strip().splitlines()
    first = (lines or [""])[0].strip()
    if first.startswith("#"):
        title = first.lstrip("# ").strip() or title
        body = "\n".join(lines[1:]).strip()
    else:
        mb = re.match(r"^【([^】]+)】\s*(.+?)\s*$", first)
        if mb:
            title = mb.group(2).strip() or mb.group(1).strip()
            body = "\n".join(lines[1:]).strip()
        elif re.match(r"^【[^】]{1,40}】$", first):
            title = first.strip("【】").strip() or title
            body = "\n".join(lines[1:]).strip()
    return [(title, body)]


def collect_dir(path):
    """递归收集目录下所有 .md / .txt 笔记。"""
    recs = []
    for ext in (".md", ".txt"):
        for fp in sorted(glob.glob(os.path.join(path, "**", "*" + ext), recursive=True)):
            if os.path.isfile(fp):
                recs.extend(parse_single(fp))
    return recs


def main():
    ap = argparse.ArgumentParser(description="knowledge base ingest -> IR")
    ap.add_argument("inputs", nargs="+", help="MD/TXT/DOCX 文件、CSV/JSON 批量文件、笔记目录，或 `标题|正文` 文本")
    ap.add_argument("--out", default="ir.json", help="输出 IR 路径")
    args = ap.parse_args()

    recs = []
    stats = {"inputs": 0, "parsed": 0, "dedup": 0, "skipped_empty": 0, "sources": []}
    for inp in args.inputs:
        if os.path.isdir(inp):
            stats["inputs"] += 1
            stats["parsed"] += 1
            stats["sources"].append(os.path.basename(inp) + "/")
            recs.extend(collect_dir(inp))
            continue
        if not os.path.exists(inp):
            if "|" in inp:
                recs.extend(split_records(inp))
                stats["inputs"] += 1
                stats["parsed"] += 1
                stats["sources"].append("<inline>")
            else:
                sys.stderr.write(f"[warn] 文件/目录不存在: {inp}\n")
            continue
        stats["inputs"] += 1
        stats["sources"].append(os.path.basename(inp))
        ext = os.path.splitext(inp)[1].lower()
        try:
            if ext == ".csv":
                got = parse_csv(inp)
            elif ext == ".json":
                got = parse_json(inp)
            else:
                got = parse_single(inp)
            recs.extend(got)
            stats["parsed"] += 1
        except Exception as e:
            sys.stderr.write(f"[warn] 解析失败 {inp}: {e}\n")

    seen = set()
    records = []
    for title, body in recs:
        if not body or not body.strip():
            stats["skipped_empty"] += 1
            continue
        key = (title.strip(), hashlib.md5(body.strip().encode("utf-8")).hexdigest())
        if key in seen:
            stats["dedup"] += 1
            continue
        seen.add(key)
        wc = len(re.findall(r"[\u4e00-\u9fff]", body)) + len(re.findall(r"[A-Za-z0-9]+", body))
        records.append({
            "id": f"N{len(records)+1:03d}",
            "title": title.strip(),
            "raw_text": body.strip(),
            "word_count": wc,
        })

    if not records:
        sys.stderr.write("[error] 未解析到任何有效笔记（正文为空或解析失败）\n")
        sys.exit(2)

    ir = {
        "version": IR_VERSION,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "stats": stats,
        "records": records,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(ir, f, ensure_ascii=False, indent=2)
    sys.stderr.write(f"[ok] IR 写入 {args.out}：{len(records)} 篇，去重 {stats['dedup']}，空跳过 {stats['skipped_empty']}\n")


if __name__ == "__main__":
    main()
