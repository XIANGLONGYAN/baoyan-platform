"""
笔记预处理器 (note_preprocessor.py)
────────────────────────────────────
从 Zotero SQLite (immutable) 提取用户笔记 → 去 HTML → 去元数据模板 →
与摘要融合生成 panoramic_view.json（全景视图）。

用法：
  python note_preprocessor.py --metadata 工作目录/metadata.json --output-dir 工作目录

输入：
  metadata.json  ← 阶段1 zotero_extractor.py 的产出

输出：
  panoramic_view.json  ← 全景视图（每篇文献一条记录，摘要原文或笔记压缩）
"""
import sys
import io
import sqlite3
import os
import re
import json
import argparse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from html.parser import HTMLParser

# ==========================
# Config
# ==========================
DEFAULT_ZOTERO_PATH = os.path.expanduser(r"~\Zotero")

# 笔记中需去除的模板行（正则，逐行匹配）
METADATA_LINE_PATTERNS = [
    r"^\s*作者[:：]",
    r"^\s*期刊[:：]",
    r"^\s*期刊分区[:：]",
    r"^\s*本地链接[:：]",
    r"^\s*URL[:：]",
    r"^\s*DOI[:：]",
    r"^\s*标签[:：]?\s*$",
    r"^\s*笔记日期[:：]",
    r"^\s*📜\s*(研究总结|研究核心)",
    r"^\s*Tips[:：]",
    r"^\s*[⚙️💡🧩🔁💧👩🏻‍💻🔬📜🤔🙋‍♀️📌💭]",
    r"^\s*Comment:",
    r"^\s*identifier:",
    r"^\s*item_number:",
    r"^\s*AI\s*管家",
    r"http[s]?://\S+",
    r"^\(\d{4}\)\s*$",
]
_compiled_patterns = [re.compile(p, re.IGNORECASE) for p in METADATA_LINE_PATTERNS]


class HTMLStripper(HTMLParser):
    def __init__(self):
        super().__init__()
        self.chunks = []

    def handle_data(self, data):
        self.chunks.append(data)

    def get_text(self):
        return "".join(self.chunks)


def strip_html(html_text: str) -> str:
    s = HTMLStripper()
    s.feed(html_text)
    return s.get_text().strip()


def strip_metadata_lines(text: str) -> str:
    """逐行去除 LLM 笔记中的元数据模板。"""
    cleaned = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        if any(pat.search(line) for pat in _compiled_patterns):
            continue
        cleaned.append(line.strip())
    return "\n".join(cleaned)


def smart_extract_abstract(abstract: str, max_chars: int = 250) -> str:
    """首尾保留法：保留首句 + 末句，避免截断丢失结论。"""
    if len(abstract) <= max_chars:
        return abstract
    # 按句号分句
    sentences = re.split(r"(?<=[。.!?！？])", abstract)
    sentences = [s.strip() for s in sentences if s.strip()]
    if len(sentences) <= 2:
        return abstract[:max_chars]
    first = sentences[0]
    last = sentences[-1]
    combined = first + "……" + last
    if len(combined) <= max_chars:
        return combined
    return combined[:max_chars]


def extract_thesis_from_note(note_text: str, max_chars: int = 150) -> str:
    """从 LLM 笔记中提取核心结论句。"""
    sentences = re.split(r"[。.!?！？]", note_text)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 15]
    if not sentences:
        return note_text[:max_chars]
    # 优先取核心关键词句
    for s in sentences:
        if re.search(r"(本文|核心|主要贡献|研究发现|关键结论|总结|揭示|表明|旨在)", s):
            return s[:max_chars]
    for s in sentences:
        if re.search(r"(发现|提出|论证|分析|探讨|考察|检验|验证|指出|认为)", s):
            return s[:max_chars]
    return sentences[0][:max_chars]


def _detect_zotero_db():
    """检测 Zotero 数据库路径。"""
    db = os.path.join(DEFAULT_ZOTERO_PATH, "zotero.sqlite")
    if os.path.exists(db):
        return db
    # 尝试环境变量
    env = os.environ.get("ZOTERO_DATA_DIR", "")
    if env and os.path.exists(os.path.join(env, "zotero.sqlite")):
        return os.path.join(env, "zotero.sqlite")
    return None


def read_notes_from_sqlite(item_keys: list) -> dict:
    """从 SQLite (immutable) 批量读取笔记，返回 {itemKey: cleaned_text}。"""
    db_path = _detect_zotero_db()
    if not db_path:
        print("  ⚠️ 未找到 Zotero 数据库，跳过笔记提取")
        return {}

    uri = "file:///" + db_path.replace(os.sep, "/") + "?immutable=1"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
    except Exception as e:
        print(f"  ⚠️ SQLite 连接失败: {e}")
        return {}

    # 读取所有笔记
    all_notes = conn.execute("""
        SELECT parent.key AS parentKey, itemNotes.note
        FROM itemNotes
        JOIN items AS noteItem ON itemNotes.itemID = noteItem.itemID
        JOIN items AS parent ON itemNotes.parentItemID = parent.itemID
        WHERE LENGTH(itemNotes.note) > 100
        ORDER BY LENGTH(itemNotes.note) DESC
    """).fetchall()

    conn.close()

    # 按 parentKey 去重，保留最长笔记
    notes = {}
    target_keys = set(item_keys)
    for row in all_notes:
        pk = row["parentKey"]
        if pk not in target_keys:
            continue
        text = strip_html(row["note"])
        cleaned = strip_metadata_lines(text)
        if pk not in notes or len(cleaned) > len(notes[pk]):
            notes[pk] = cleaned

    return {k: v for k, v in notes.items() if len(v) > 30}


def build_panoramic_view(metadata_path: str) -> list:
    """构建全景视图。"""
    with open(metadata_path, "r", encoding="utf-8") as f:
        metadata = json.load(f)

    # 兼容 itemKey / key 两种字段名
    item_keys = [m.get("itemKey") or m.get("key", "") for m in metadata]
    print(f"[panoramic] 文献总数: {len(metadata)}")

    # 读取笔记
    notes = read_notes_from_sqlite(item_keys)
    print(f"[panoramic] 有笔记的文献: {len(notes)}")

    # 构建全景列表
    panoramic = []
    for m in metadata:
        key = m.get("itemKey") or m.get("key", "")
        cite_label = m.get("citeKey", m.get("author_str", key))
        title = m.get("title", "[unknown]")
        abstract = m.get("abstractNote", "")
        has_annot = m.get("has_annotations", False)
        annot_count = m.get("annotation_count", 0)

        note_text = notes.get(key, "")
        has_note = len(note_text) > 100

        if has_note:
            # 有 LLM 笔记 → 压缩到 150 字作为全景视图
            panoramic_text = extract_thesis_from_note(note_text, max_chars=150)
            source = "note"
        elif abstract:
            # 有摘要 → 首尾保留法
            panoramic_text = smart_extract_abstract(abstract, max_chars=250)
            source = "abstract"
        else:
            panoramic_text = title
            source = "title_only"

        panoramic.append({
            "itemKey": key,
            "citeLabel": cite_label,
            "title": title,
            "panoramic_text": panoramic_text,
            "source": source,
            "has_annotations": has_annot,
            "annotation_count": annot_count,
            "has_note": has_note,
            "note_chars": len(note_text) if has_note else 0,
        })

    return panoramic


def main():
    parser = argparse.ArgumentParser(description="笔记预处理 → 全景视图")
    parser.add_argument("--metadata", required=True, help="metadata.json 路径")
    parser.add_argument("--output-dir", required=True, help="输出目录")
    args = parser.parse_args()

    panoramic = build_panoramic_view(args.metadata)

    # 统计
    by_source = {}
    for p in panoramic:
        by_source.setdefault(p["source"], []).append(p)

    total_chars = sum(len(p["panoramic_text"]) for p in panoramic)
    annotated = [p for p in panoramic if p["has_annotations"]]
    noted = [p for p in panoramic if p["has_note"]]

    print(f"\n{'='*60}")
    print(f"  全景视图统计")
    print(f"{'='*60}")
    print(f"  笔记压缩:  {len(by_source.get('note', []))} 篇")
    print(f"  摘要原文:  {len(by_source.get('abstract', []))} 篇")
    print(f"  仅标题:    {len(by_source.get('title_only', []))} 篇")
    print(f"  有 PDF 注释: {len(annotated)} 篇")
    print(f"  总字符数:  {total_chars} (~{int(total_chars/1.5)} tok)")
    print(f"{'='*60}")

    # 输出
    out_path = os.path.join(args.output_dir, "panoramic_view.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(panoramic, f, ensure_ascii=False, indent=2)
    print(f"  输出: {out_path}")


if __name__ == "__main__":
    main()
