import sqlite3
import json
import time
import os
import re
import shutil
import sys
import tempfile
import argparse
from collections import defaultdict


def _detect_zotero_path():
    """自动检测 Zotero 数据目录。优先使用环境变量，否则按平台检测默认位置。"""
    env_path = os.environ.get("ZOTERO_DATA_DIR")
    if env_path and os.path.isdir(env_path):
        return env_path

    if sys.platform == "win32":
        candidates = [
            os.path.expanduser(r"~\Zotero"),
            os.path.join(os.environ.get("APPDATA", ""), "Zotero"),
        ]
    elif sys.platform == "darwin":
        candidates = [
            os.path.expanduser("~/Zotero"),
            os.path.expanduser("~/Library/Application Support/Zotero"),
        ]
    else:  # Linux
        candidates = [
            os.path.expanduser("~/Zotero"),
            os.path.expanduser("~/.zotero"),
        ]

    for path in candidates:
        db = os.path.join(path, "zotero.sqlite")
        if os.path.exists(db):
            return path

    return candidates[0]  # fallback

def connect_readonly(db_path):
    """复制数据库到临时目录后再连接，彻底避免 Zotero 运行时的锁冲突。"""
    tmp_dir = tempfile.mkdtemp(prefix="zotero_snap_")
    tmp_db = os.path.join(tmp_dir, "zotero.sqlite")
    shutil.copy2(db_path, tmp_db)
    
    # 也复制 WAL / SHM（如果存在）以保证数据一致性
    for ext in ["-wal", "-shm"]:
        src = db_path + ext
        if os.path.exists(src):
            shutil.copy2(src, tmp_db + ext)
            
    conn = sqlite3.connect(tmp_db)
    conn.row_factory = sqlite3.Row
    return conn, tmp_dir

def get_collection_item_ids(conn, collection_names):
    """获取指定的多个集合及其所有子集合中的去重 itemID"""
    all_collection_ids = set()
    
    for cname in collection_names:
        cname = cname.strip()
        if not cname:
            continue
            
        cur = conn.execute(
            "SELECT collectionID FROM collections WHERE collectionName = ?",
            (cname,)
        )
        roots = cur.fetchall()
        if not roots:
            print(f"⚠️ 警告: 未找到名为 '{cname}' 的集合")
            continue
            
        for root in roots:
            root_id = root["collectionID"]
            
            queue = [root_id]
            all_collection_ids.add(root_id)
            
            while queue:
                parent_id = queue.pop(0)
                cur = conn.execute(
                    "SELECT collectionID FROM collections WHERE parentCollectionID = ?",
                    (parent_id,)
                )
                for row in cur:
                    cid = row["collectionID"]
                    if cid not in all_collection_ids:
                        all_collection_ids.add(cid)
                        queue.append(cid)
                        
    if not all_collection_ids:
        return []
        
    placeholders = ",".join("?" * len(all_collection_ids))
    cur = conn.execute(
        f"SELECT DISTINCT itemID FROM collectionItems WHERE collectionID IN ({placeholders})",
        list(all_collection_ids)
    )
    
    return [row["itemID"] for row in cur]

def get_item_metadata(conn, item_ids, fulltext_map):
    raw_results = []
    
    for item_id in item_ids:
        cur = conn.execute("SELECT key, itemTypeID FROM items WHERE itemID = ?", (item_id,))
        item_row = cur.fetchone()
        if not item_row:
            continue
            
        item_key = item_row["key"]
        
        cur = conn.execute("""
            SELECT f.fieldName, idv.value
            FROM itemData id
            JOIN fields f ON id.fieldID = f.fieldID
            JOIN itemDataValues idv ON id.valueID = idv.valueID
            WHERE id.itemID = ?
        """, (item_id,))
        
        fields = {row["fieldName"]: row["value"] for row in cur}
        
        # 必须有 title 才是有效文献
        if "title" not in fields:
            continue
            
        cur = conn.execute("""
            SELECT firstName, lastName
            FROM itemCreators ic
            JOIN creators c ON ic.creatorID = c.creatorID
            WHERE ic.itemID = ?
            ORDER BY ic.orderIndex
        """, (item_id,))
        
        creators = []
        for row in cur:
            first = row["firstName"] or ""
            last = row["lastName"] or ""
            creators.append({"firstName": first, "lastName": last})
            
        # 年份提取
        year = "n.d."
        if "date" in fields:
            m = re.search(r"(\d{4})", fields["date"])
            if m:
                year = m.group(1)
                
        # 兜底提取期刊/出版社信息
        pub_title = fields.get("publicationTitle", "")
        if not pub_title:
            pub_title = fields.get("university", "")
        if not pub_title:
            pub_title = fields.get("publisher", "")
        if not pub_title:
            pub_title = fields.get("bookTitle", "")
            
        # 解析作者以便后续生成 citeKey 
        if creators:
            first_author_last = creators[0]["lastName"] or creators[0]["firstName"]
            is_chinese = bool(re.search(r"[\u4e00-\u9fff]", first_author_last))
            
            if len(creators) == 1:
                cite_author = first_author_last
            elif len(creators) == 2:
                second = creators[1]["lastName"] or creators[1]["firstName"]
                if is_chinese:
                    cite_author = f"{first_author_last}、{second}"
                else:
                    cite_author = f"{first_author_last} & {second}"
            else:
                if is_chinese:
                    cite_author = f"{first_author_last}等"
                else:
                    cite_author = f"{first_author_last} et al."
                    
            first_author_base = first_author_last
        else:
            cite_author = "佚名"
            first_author_base = "佚名"
            is_chinese = True
            
        raw_results.append({
            "itemID": item_id,
            "itemKey": item_key,
            "title": fields.get("title", ""),
            "author_str": cite_author,
            "first_author_base": first_author_base,
            "year": year,
            "is_chinese": is_chinese,
            "creators": creators,
            "publicationTitle": pub_title,
            "volume": fields.get("volume", ""),
            "issue": fields.get("issue", ""),
            "pages": fields.get("pages", ""),
            "abstractNote": fields.get("abstractNote", ""),
            "url": fields.get("url", ""),
            "DOI": fields.get("DOI", ""),
            "has_fulltext": False,
            "has_annotations": False,
            "annotation_count": 0,
            "reading_level": "A"
        })

    # 1. 标题去重逻辑：优先保留有全文的
    title_groups = defaultdict(list)
    for m in raw_results:
        # 正则化标题作为去重键（转小写，去空格和标点）
        norm_title = re.sub(r'[^\w\s]', '', m["title"]).lower().replace(" ", "")
        title_groups[norm_title].append(m)

    dedup_results = []
    for norm_title, items in title_groups.items():
        if len(items) == 1:
            dedup_results.append(items[0])
        else:
            # 找到有全文的
            with_ft = [it for it in items if it["itemID"] in fulltext_map]
            if with_ft:
                dedup_results.append(with_ft[-1]) # 取最新的一个
            else:
                dedup_results.append(items[-1])

    # 2. 处理同作者同年的后缀 (2023a, 2023b) 防重复键
    author_year_groups = defaultdict(list)
    for m in dedup_results:
        # 使用完整引文作者+年份作为分组键
        k = f"{m['author_str']}_{m['year']}"
        author_year_groups[k].append(m)
        
    for k, items in author_year_groups.items():
        if len(items) == 1:
            items[0]["citeKey"] = f"({items[0]['author_str']}, {items[0]['year']})"
        else:
            # 按标题排序保证后缀分配的确定性
            items.sort(key=lambda x: x["title"])
            for i, it in enumerate(items):
                suffix = chr(97 + i) # a, b, c...
                it["citeKey"] = f"({it['author_str']}, {it['year']}{suffix})"
                it["year"] = f"{it['year']}{suffix}" # 连同元数据的year也加上，保证后续一致
                
    return dedup_results

def _read_ft_cache(cache_path):
    """尝试读取单个 .zotero-ft-cache 文件，返回内容或 None。"""
    if not os.path.exists(cache_path):
        return None
    for enc in ["utf-8", "gbk"]:
        try:
            with open(cache_path, "r", encoding=enc) as f:
                content = f.read()
            if content.strip():
                return content
        except (UnicodeDecodeError, OSError):
            continue
    return None


def get_fulltext(conn, item_ids, zotero_path):
    """批量获取存储在本地的缓存全文（SQLite 模式）"""
    fulltext_map = {}
    storage_base = os.path.join(zotero_path, "storage")
    
    for item_id in item_ids:
        cur = conn.execute("""
            SELECT i.key
            FROM itemAttachments ia
            JOIN items i ON ia.itemID = i.itemID
            WHERE ia.parentItemID = ?
            AND ia.contentType = 'application/pdf'
        """, (item_id,))
        
        for att_row in cur:
            att_key = att_row["key"]
            cache_path = os.path.join(storage_base, att_key, ".zotero-ft-cache")
            content = _read_ft_cache(cache_path)
            if content:
                fulltext_map[item_id] = content
                break
    return fulltext_map


def get_fulltext_from_attachments(attachments_by_key):
    """从 MCP 返回的附件路径中读取本地 .zotero-ft-cache 全文（零 SQLite 依赖）。
    
    参数:
        attachments_by_key: {itemKey: [{key, path, contentType, ...}, ...]}
    返回:
        {itemKey: fulltext_string}
    """
    fulltext_map = {}
    for item_key, atts in attachments_by_key.items():
        for att in atts:
            ct = att.get("contentType", "")
            if ct != "application/pdf":
                continue
            att_key = att.get("key", "")
            att_path = att.get("path", "")
            if not att_key:
                continue
            # 方案1：从附件路径推导 .zotero-ft-cache 位置
            if att_path:
                storage_dir = os.path.dirname(att_path)
                cache_path = os.path.join(storage_dir, ".zotero-ft-cache")
                content = _read_ft_cache(cache_path)
                if content:
                    fulltext_map[item_key] = content
                    break
            # 方案2：从 Zotero 默认存储路径推导
            zotero_path = _detect_zotero_path()
            cache_path = os.path.join(zotero_path, "storage", att_key, ".zotero-ft-cache")
            content = _read_ft_cache(cache_path)
            if content:
                fulltext_map[item_key] = content
                break
    return fulltext_map

def get_annotations(conn, item_ids):
    """从 Zotero SQLite 读取用户高亮/注释。

    返回 {itemID: [{type, text, comment, color, page}]} 映射。
    """
    annotation_map = {}

    for item_id in item_ids:
        # 先找到附件 itemID
        cur = conn.execute("""
            SELECT ia.itemID AS attID
            FROM itemAttachments ia
            WHERE ia.parentItemID = ?
        """, (item_id,))
        att_ids = [row["attID"] for row in cur]

        if not att_ids:
            continue

        placeholders = ",".join("?" * len(att_ids))
        cur = conn.execute(f"""
            SELECT ia.type, ia.text, ia.comment, ia.color,
                   ia.pageLabel, ia.position
            FROM itemAnnotations ia
            WHERE ia.parentItemID IN ({placeholders})
            ORDER BY ia.sortIndex
        """, att_ids)

        annots = []
        for row in cur:
            annots.append({
                "type": row["type"] or "highlight",
                "text": (row["text"] or "").strip(),
                "comment": (row["comment"] or "").strip(),
                "color": row["color"] or "",
                "page": row["pageLabel"] or "",
            })

        if annots:
            annotation_map[item_id] = annots

    return annotation_map


def print_coverage_report(metadata, fulltext_map, annotation_map):
    """打印覆盖率诊断报告。"""
    total = len(metadata)
    with_ft = sum(1 for m in metadata if m.get("has_fulltext"))
    with_ann = sum(1 for m in metadata if m.get("has_annotations"))
    with_abstract = sum(1 for m in metadata if len(m.get("abstractNote", "")) >= 50)
    
    b_level = sum(1 for m in metadata if m.get("reading_level") == "B")
    c_level = sum(1 for m in metadata if m.get("reading_level") == "C")
    a_level = total - b_level - c_level
    
    print("\n" + "=" * 60)
    print("📊 文献覆盖率诊断报告")
    print("=" * 60)
    print(f"  总文献数:        {total}")
    print(f"  有全文缓存:      {with_ft}/{total} ({with_ft/max(total,1)*100:.0f}%)")
    print(f"  有用户注释:      {with_ann}/{total} ({with_ann/max(total,1)*100:.0f}%)")
    print(f"  摘要完整(≥50字): {with_abstract}/{total} ({with_abstract/max(total,1)*100:.0f}%)")
    print(f"\n  推荐阅读层级分配:")
    print(f"    A 摘要层: {a_level} ({a_level/max(total,1)*100:.0f}%)")
    print(f"    B 片段层: {b_level} ({b_level/max(total,1)*100:.0f}%)")
    if c_level > 0:
        print(f"    C 全文层: {c_level} ({c_level/max(total,1)*100:.0f}%) — 已根据注释密度自动预分配")
    else:
        print(f"    C 全文层: {c_level} — Agent 将在阶段2根据论点相关性选取")
    
    # 列出缺失全文的文献
    missing_ft = [m for m in metadata if not m.get("has_fulltext")]
    if missing_ft:
        print(f"\n  ⚠️ 缺失全文 ({len(missing_ft)} 篇):")
        for m in missing_ft[:20]:
            ann_tag = " 📝" if m.get("has_annotations") else ""
            abs_tag = " 📄" if len(m.get("abstractNote", "")) >= 50 else " ❌无摘要"
            print(f"    - {m['citeKey']}{abs_tag}{ann_tag}")
        if len(missing_ft) > 20:
            print(f"    ... 还有 {len(missing_ft)-20} 篇")
    
    print("=" * 60 + "\n")


def _is_translated_work(m):
    """判断是否为翻译著作（中文条目但有非中文作者）"""
    if not m.get("is_chinese"):
        return False
    creators = m.get("creators", [])
    for c in creators:
        full = c.get("lastName", "") + c.get("firstName", "")
        # 如果作者名中含有·（间隔号）或全为ASCII字母，视为外国作者
        if "·" in full or (full and all(ord(ch) < 0x4e00 for ch in full if ch.strip())):
            return True
    return False


def format_references(metadata_list):
    """根据《社会学研究》体例生成参考文献字符串
    
    体例要点：
    1. 同一作者的后续作品，作者名用"——"替代（中英文统一用中文破折号）
    2. 英文作者使用全名（非缩写）
    3. 中文译注作品的外国作者格式为"姓, 名"（逗号隔开）
    """
    cn_refs = []
    en_refs = []
    
    for m in metadata_list:
        creators = m.get("creators", [])
        if not creators:
            author_str = "佚名"
        else:
            if m["is_chinese"]:
                if _is_translated_work(m):
                    # --- 中文译注作品 ---
                    # Zotero 中外国作者名通常含"·"（间隔号），如"查尔斯·泰勒"
                    # 第二个及之后的中文作者通常是译者（即使未标记为 translator）
                    authors = []
                    translators = []
                    found_foreign = False
                    for c in creators:
                        role = c.get("creatorType", "author")
                        ln = c.get("lastName", "")
                        fn = c.get("firstName", "")
                        full = ln + fn
                        is_foreign = "·" in full or (full and all(ord(ch) < 0x4e00 for ch in full if ch.strip()))
                        
                        if role == "translator":
                            translators.append(ln + fn)
                        elif is_foreign:
                            found_foreign = True
                            # 外国作者：姓,名（无空格，与中文体例一致）
                            if fn:
                                authors.append(f"{ln},{fn}")
                            elif "·" in ln:
                                # lastName 含间隔号（如"查尔斯·泰勒"）
                                # 拆分并逆序为"泰勒,查尔斯"
                                parts = ln.split("·")
                                surname = parts[-1]  # 最后一段是姓
                                given = "·".join(parts[:-1])  # 前面的是名
                                authors.append(f"{surname},{given}")
                            else:
                                authors.append(ln)
                        elif found_foreign:
                            # 外国作者之后的中文作者，推断为译者
                            translators.append(ln + fn)
                        else:
                            authors.append(ln + fn)
                    author_str = "、".join(authors)
                    if translators:
                        author_str += "," + "、".join(translators) + "译"
                else:
                    # --- 普通中文作品 ---
                    names = [c["lastName"] + c.get("firstName", "") for c in creators]
                    author_str = "、".join(names[:3]) + ("等" if len(names) > 3 else "")
            else:
                # --- 英文作品：使用全名 ---
                # 体例：第一作者 "姓, 名"；第二作者起 "名 姓"；两人用 & 连接
                if len(creators) == 0:
                    author_str = "Anonymous"
                elif len(creators) == 1:
                    fn = creators[0].get("firstName", "")
                    ln = creators[0].get("lastName", "")
                    author_str = f"{ln}, {fn}" if fn else ln
                elif len(creators) == 2:
                    # 第一作者：姓, 名
                    fn1 = creators[0].get("firstName", "")
                    ln1 = creators[0].get("lastName", "")
                    first = f"{ln1}, {fn1}" if fn1 else ln1
                    # 第二作者：名 姓（用 & 连接）
                    fn2 = creators[1].get("firstName", "")
                    ln2 = creators[1].get("lastName", "")
                    second = f"{fn2} {ln2}" if fn2 else ln2
                    author_str = f"{first} & {second}"
                else:
                    # 三人及以上：第一作者姓,名，后续名 姓，用逗号连接
                    # 参考文献列表必须列出全部作者
                    parts = []
                    for i, c in enumerate(creators):
                        fn = c.get("firstName", "")
                        ln = c.get("lastName", "")
                        if i == 0:
                            parts.append(f"{ln}, {fn}" if fn else ln)
                        else:
                            parts.append(f"{fn} {ln}" if fn else ln)
                    # 最后两人之间用 & 连接
                    if len(parts) > 1:
                        author_str = ", ".join(parts[:-1]) + " & " + parts[-1]
                    else:
                        author_str = parts[0]
                
        year = m["year"]
        # 清理 Zotero 标题中可能残留的 HTML 标签（如 <i>hukou</i>）
        title = re.sub(r'<[^>]+>', '', m["title"])
        journal = m["publicationTitle"]
        
        if m["is_chinese"]:
            vol_issue = f"第{m['issue']}期" if m['issue'] else ""
            ref_str = f"{author_str},{year},《{title}》,《{journal}》{vol_issue}。"
            cn_refs.append((author_str, year, ref_str))
        else:
            vol = m['volume']
            issue = f"({m['issue']})" if m['issue'] else ""
            vol_issue = f"{vol}{issue}" if vol else ""
            # 体例：姓,名 年份,"文章名." *期刊名* 卷号(期号).
            # #1: 作者与年份之间无逗号（用空格）
            # #4: 句号在引号内 "Title."
            # #5: 期刊名前无逗号（直接空格）
            ref_str = f'{author_str} {year},"{title}." *{journal}* {vol_issue}.'
            en_refs.append((author_str, year, ref_str))
            
    # 排序：先按作者名排序，同一作者内再按年份升序（保证——替换后时间顺序正确）
    cn_refs.sort(key=lambda x: (x[0], x[1]))
    en_refs.sort(key=lambda x: (x[0].lower(), x[1]))
    
    # --- 同一作者后续作品用"——"替代 ---
    def apply_dash_replacement(ref_list, is_english=False):
        result = []
        prev_author = None
        for author, year, ref_str in ref_list:
            if author == prev_author and prev_author:
                if is_english:
                    # #6: 英文破折号后空一格，无逗号：—— Year,"Title."
                    ref_str = ref_str.replace(author + " ", "—— ", 1)
                else:
                    # 中文破折号后不加空格：——,Year,
                    ref_str = ref_str.replace(author, "——", 1)
            prev_author = author
            result.append(ref_str)
        return result
    
    cn_formatted = apply_dash_replacement(cn_refs, is_english=False)
    en_formatted = apply_dash_replacement(en_refs, is_english=True)
    
    out = ["**中文文献**\n"]
    out.extend(cn_formatted)
    out.append("\n**英文文献**\n")
    out.extend(en_formatted)
    
    return "\n".join(out)

def _split_sentences(text):
    """将文本按句子分割（中英文混合）。"""
    # 按中文句号、问号、感叹号和连续换行分割
    parts = re.split(r'(?<=[。！？\n])\s*|\n{2,}', text)
    sentences = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        # 过长的段落（可能没有句号），按英文句号再分割
        if len(p) > 300:
            sub = re.split(r'(?<=\.)\s+(?=[A-Z])', p)
            sentences.extend(s.strip() for s in sub if s.strip())
        else:
            sentences.append(p)
    return sentences


def _is_noise_sentence(sent):
    """判断是否为噪声句（参考文献、页眉、URL、纯数字等）。"""
    s = sent.strip()
    if len(s) < 5:
        return True
    # 纯数字行（页码）
    if re.match(r'^[\d\s\-.]+$', s):
        return True
    # URL 行
    if re.match(r'^https?://', s):
        return True
    # 典型参考文献行
    if re.match(r'^[\[【]\d+[\]】]', s):
        return True
    # 期刊格式引用行（如：Vol. 12, No. 3, pp.）
    if re.search(r'(Vol\.\s*\d|pp\.\s*\d|第\d+卷|第\d+期)', s) and len(s) < 100:
        return True
    return False


def extract_smart_snippets(fulltext, keywords, max_snippets=5, context_sentences=1):
    """智能片段提取：整句边界、去噪、命中密度评分、上下文扩展。

    返回列表，每项: {text, keywords_hit, density_score, position_pct}
    按 density_score 降序排序。
    """
    if not fulltext or not keywords:
        return []

    # 去掉参考文献区后的内容
    ref_markers = ['参考文献', 'References', 'REFERENCES', 'Bibliography']
    body = fulltext
    for marker in ref_markers:
        pos = fulltext.rfind(marker)
        if pos != -1 and pos > len(fulltext) * 0.5:  # 在后半段才算
            body = fulltext[:pos]
            break

    sentences = _split_sentences(body)
    if not sentences:
        return []

    # 对每个句子计算关键词命中
    scored = []
    for i, sent in enumerate(sentences):
        if _is_noise_sentence(sent):
            continue
        hits = [kw for kw in keywords if kw in sent]
        if not hits:
            continue
        # 密度 = 命中关键词数 / 句子长度（归一化）
        density = len(hits) / max(len(sent), 1) * 100
        scored.append({
            'index': i,
            'text': sent,
            'keywords_hit': hits,
            'density_score': round(density, 3),
            'position_pct': round(i / max(len(sentences), 1) * 100),
        })

    # 按密度降序排序
    scored.sort(key=lambda x: -x['density_score'])

    # 去重（避免相邻句子重复入选）
    selected = []
    selected_indices = set()
    for item in scored:
        if item['index'] in selected_indices:
            continue
        if len(selected) >= max_snippets:
            break

        # 扩展上下文
        start = max(0, item['index'] - context_sentences)
        end = min(len(sentences), item['index'] + context_sentences + 1)
        context = ' '.join(
            s for j, s in enumerate(sentences[start:end], start)
            if not _is_noise_sentence(s)
        )

        selected.append({
            'text': context.strip(),
            'keywords_hit': item['keywords_hit'],
            'density_score': item['density_score'],
            'position_pct': item['position_pct'],
        })
        # 标记已选中的索引区间
        for j in range(start, end):
            selected_indices.add(j)

    return selected


def search_fulltext(fulltext_map, metadata_list, keyword_query, max_context=200, max_snippets_per_doc=5):
    """兼容旧接口：调用 extract_smart_snippets 后格式化为文本输出。"""
    results = []
    id_to_meta = {m["itemID"]: m for m in metadata_list}
    keywords = [k.strip() for k in keyword_query.split() if k.strip()]

    for item_id, content in fulltext_map.items():
        if item_id not in id_to_meta:
            continue
        meta = id_to_meta[item_id]
        snippets = extract_smart_snippets(content, keywords, max_snippets=max_snippets_per_doc)
        if snippets:
            results.append(f"**{meta['citeKey']}** ({meta['title']}):")
            for s in snippets:
                kws = ','.join(s['keywords_hit'])
                results.append(f"- (词:{kws}, 评分:{s['density_score']:.1f}): {s['text']}")
            results.append("")

    return "\n".join(results)

def parse_mcp_items(mcp_items):
    """将 MCP get_collection_items 返回的条目列表转换为内部元数据格式。
    
    参数:
        mcp_items: MCP JSON 中的 data 数组
    返回:
        (raw_results, attachments_by_key)
        raw_results: 与 get_item_metadata 输出格式一致的列表
        attachments_by_key: {itemKey: [attachment_dicts]} 用于全文读取
    """
    raw_results = []
    attachments_by_key = {}
    
    for item in mcp_items:
        item_key = item.get("key", "")
        title = item.get("title", "")
        if not title:
            continue
        
        # 收集附件信息
        attachments_by_key[item_key] = item.get("attachments", [])
        
        # 解析作者
        creators_raw = item.get("creators", [])
        creators = []
        for c in creators_raw:
            creators.append({
                "firstName": c.get("firstName", ""),
                "lastName": c.get("lastName", ""),
                "creatorType": c.get("creatorType", "author"),
            })
        
        # 年份提取
        year = "n.d."
        date_str = item.get("date", "")
        if date_str:
            m = re.search(r"(\d{4})", date_str)
            if m:
                year = m.group(1)
        
        # 期刊/出版社
        pub_title = item.get("publicationTitle", "")
        if not pub_title:
            pub_title = item.get("university", "")
        if not pub_title:
            pub_title = item.get("publisher", "")
        if not pub_title:
            pub_title = item.get("bookTitle", "")
        
        # 引文作者格式
        if creators:
            first_author_last = creators[0]["lastName"] or creators[0]["firstName"]
            is_chinese = bool(re.search(r"[\u4e00-\u9fff]", first_author_last))
            
            if len(creators) == 1:
                cite_author = first_author_last
            elif len(creators) == 2:
                second = creators[1]["lastName"] or creators[1]["firstName"]
                if is_chinese:
                    cite_author = f"{first_author_last}、{second}"
                else:
                    cite_author = f"{first_author_last} & {second}"
            else:
                if is_chinese:
                    cite_author = f"{first_author_last}等"
                else:
                    cite_author = f"{first_author_last} et al."
            first_author_base = first_author_last
        else:
            cite_author = "佚名"
            first_author_base = "佚名"
            is_chinese = True
        
        raw_results.append({
            "itemID": item_key,  # MCP 模式下用 itemKey 代替 itemID
            "itemKey": item_key,
            "title": title,
            "author_str": cite_author,
            "first_author_base": first_author_base,
            "year": year,
            "is_chinese": is_chinese,
            "creators": creators,
            "publicationTitle": pub_title,
            "volume": item.get("volume", ""),
            "issue": item.get("issue", ""),
            "pages": item.get("pages", ""),
            "abstractNote": item.get("abstractNote", ""),
            "url": item.get("url", ""),
            "DOI": item.get("DOI", ""),
            "has_fulltext": False,
            "has_annotations": False,
            "annotation_count": 0,
            "reading_level": "A",
        })
    
    return raw_results, attachments_by_key


def _dedup_and_assign_citekeys(raw_results, fulltext_map):
    """标题去重 + 同作者同年后缀分配（从 get_item_metadata 中提取的公共逻辑）。"""
    # 1. 标题去重
    title_groups = defaultdict(list)
    for m in raw_results:
        norm_title = re.sub(r'[^\w\s]', '', m["title"]).lower().replace(" ", "")
        title_groups[norm_title].append(m)

    dedup_results = []
    for norm_title, items in title_groups.items():
        if len(items) == 1:
            dedup_results.append(items[0])
        else:
            with_ft = [it for it in items if it["itemID"] in fulltext_map]
            if with_ft:
                dedup_results.append(with_ft[-1])
            else:
                dedup_results.append(items[-1])

    # 2. 同作者同年后缀分配
    author_year_groups = defaultdict(list)
    for m in dedup_results:
        k = f"{m['author_str']}_{m['year']}"
        author_year_groups[k].append(m)
        
    for k, items in author_year_groups.items():
        if len(items) == 1:
            items[0]["citeKey"] = f"({items[0]['author_str']}, {items[0]['year']})"
        else:
            items.sort(key=lambda x: x["title"])
            for i, it in enumerate(items):
                suffix = chr(97 + i)
                it["citeKey"] = f"({it['author_str']}, {it['year']}{suffix})"
                it["year"] = f"{it['year']}{suffix}"
                
    return dedup_results


def _generate_outputs(metadata, fulltext_map, annotation_map, args):
    """生成所有产出文件（metadata.json, whitelist, references, annotations, search）。"""
    os.makedirs(args.output_dir, exist_ok=True)
    
    # a. 完整元数据 JSON
    meta_path = os.path.join(args.output_dir, "metadata.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
        
    # b. 白名单 JSON
    whitelist = {
        m["citeKey"]: {
            "title": m["title"],
            "journal": m["publicationTitle"],
            "citeKey": m["citeKey"],
            "has_fulltext": m["has_fulltext"],
            "has_annotations": m["has_annotations"],
            "reading_level": m["reading_level"]
        }
        for m in metadata
    }
    wl_path = os.path.join(args.output_dir, "citation_whitelist.json")
    with open(wl_path, "w", encoding="utf-8") as f:
        json.dump(whitelist, f, ensure_ascii=False, indent=2)
        
    # c. 格式化参考文献 .md
    refs_str = format_references(metadata)
    refs_path = os.path.join(args.output_dir, "references_formatted.md")
    with open(refs_path, "w", encoding="utf-8") as f:
        f.write(refs_str)
    
    # d. 用户注释导出 .json
    if annotation_map:
        id_to_cite = {m["itemID"]: m["citeKey"] for m in metadata}
        annot_export = {}
        for iid, annots in annotation_map.items():
            ck = id_to_cite.get(iid)
            if ck:
                annot_export[ck] = annots
        annot_path = os.path.join(args.output_dir, "annotations.json")
        with open(annot_path, "w", encoding="utf-8") as f:
            json.dump(annot_export, f, ensure_ascii=False, indent=2)
        print(f"[*] 用户注释已导出: {annot_path}")
        
    # e. 全文搜索结果 .md
    search_keys = getattr(args, 'search_keys', '')
    if search_keys:
        search_str = search_fulltext(fulltext_map, metadata, search_keys)
        search_path = os.path.join(args.output_dir, "search_results.md")
        with open(search_path, "w", encoding="utf-8") as f:
            f.write(f"# 全文搜索结果\n\n**搜索词**: {search_keys}\n\n" + search_str)
    
    # f. 覆盖率诊断报告
    if getattr(args, 'coverage_report', False):
        print_coverage_report(metadata, fulltext_map, annotation_map)


def _run_mcp_mode(args):
    """MCP 混合模式：MCP 实时元数据 + 本地全文 + [可选]SQLite 注释。"""
    t0 = time.time()
    
    # 1. 加载 MCP 导出的 JSON
    with open(args.from_mcp_json, "r", encoding="utf-8") as f:
        mcp_data = json.load(f)
    
    # 支持两种格式：直接数组 或 {data: [...]}
    if isinstance(mcp_data, dict) and "data" in mcp_data:
        mcp_items = mcp_data["data"]
    elif isinstance(mcp_data, list):
        mcp_items = mcp_data
    else:
        print("❌ 错误: MCP JSON 格式不正确，需要 data 数组或条目列表")
        sys.exit(1)
    
    print(f"[*] MCP 模式: 从 {args.from_mcp_json} 加载到 {len(mcp_items)} 条文献")
    
    # 2. 解析为内部格式
    raw_results, attachments_by_key = parse_mcp_items(mcp_items)
    print(f"[*] 解析有效文献: {len(raw_results)}")
    
    # 3. 从附件路径读取本地全文（零 token）
    fulltext_map = get_fulltext_from_attachments(attachments_by_key)
    print(f"[*] 本地全文缓存命中: {len(fulltext_map)}/{len(raw_results)}")
    
    # 4. 去重 + citeKey 分配
    metadata = _dedup_and_assign_citekeys(raw_results, fulltext_map)
    print(f"[*] 去重后文献数: {len(metadata)}")
    
    # 5. [可选] 从 SQLite 读取用户注释（注释不受集合变更影响）
    annotation_map = {}
    default_zotero = _detect_zotero_path()
    default_db = os.path.join(default_zotero, "zotero.sqlite")
    db_path = getattr(args, 'db', default_db) or default_db
    
    if os.path.exists(db_path):
        try:
            conn, tmp_dir = connect_readonly(db_path)
            try:
                # 通过 itemKey 反查 itemID 来获取注释
                item_keys = [m["itemKey"] for m in metadata]
                if item_keys:
                    placeholders = ",".join("?" * len(item_keys))
                    cur = conn.execute(
                        f"SELECT itemID, key FROM items WHERE key IN ({placeholders})",
                        item_keys
                    )
                    key_to_id = {row["key"]: row["itemID"] for row in cur}
                    
                    if key_to_id:
                        sqlite_annots = get_annotations(conn, list(key_to_id.values()))
                        # 将 itemID-keyed 注释映射回 itemKey
                        id_to_key = {v: k for k, v in key_to_id.items()}
                        for iid, annots in sqlite_annots.items():
                            k = id_to_key.get(iid)
                            if k:
                                annotation_map[k] = annots
                    print(f"[*] 用户注释(SQLite补充): {len(annotation_map)} 篇")
            finally:
                conn.close()
                shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception as e:
            print(f"⚠️ SQLite 注释读取失败（不影响主流程）: {e}")
    
    # 6. 填充 has_fulltext / has_annotations / reading_level
    for m in metadata:
        iid = m["itemID"]  # MCP 模式下 itemID == itemKey
        m["has_fulltext"] = iid in fulltext_map
        m["has_annotations"] = iid in annotation_map
        m["annotation_count"] = len(annotation_map.get(iid, []))
        # 数据驱动的阅读层级分配：注释≥5条 → C层（核心文献）
        if m["annotation_count"] >= 5:
            m["reading_level"] = "C"
        elif m["has_annotations"] or m["has_fulltext"]:
            m["reading_level"] = "B"
        else:
            m["reading_level"] = "A"
    
    # 7. 生成全部产出
    _generate_outputs(metadata, fulltext_map, annotation_map, args)
    
    print(f"[*] 耗时: {time.time()-t0:.2f}s")
    print(f"[*] 所有产物已生成至: {args.output_dir}")


def _run_sqlite_mode(args):
    """经典 SQLite 直读模式（原有逻辑）。"""
    default_zotero = _detect_zotero_path()
    default_db = os.path.join(default_zotero, "zotero.sqlite")
    db_path = getattr(args, 'db', default_db) or default_db
    zotero_path = getattr(args, 'zotero_path', default_zotero) or default_zotero
    
    print(f"[*] 集合目标: {args.collections}")
    
    conn, tmp_dir = connect_readonly(db_path)
    
    try:
        t0 = time.time()
        item_ids = get_collection_item_ids(conn, args.collections)
        print(f"[*] 获取到总文献数: {len(item_ids)}")
        
        fulltext_map = get_fulltext(conn, item_ids, zotero_path)
        annotation_map = get_annotations(conn, item_ids)
        print(f"[*] 有用户注释的文献数: {len(annotation_map)}")
        
        metadata = get_item_metadata(conn, item_ids, fulltext_map)
        print(f"[*] 成功获取全文数/去重后文献数: {len(fulltext_map)}/{len(metadata)}")
        
        for m in metadata:
            iid = m["itemID"]
            m["has_fulltext"] = iid in fulltext_map
            m["has_annotations"] = iid in annotation_map
            m["annotation_count"] = len(annotation_map.get(iid, []))
            # 数据驱动的阅读层级分配：注释≥5条 → C层（核心文献）
            if m["annotation_count"] >= 5:
                m["reading_level"] = "C"
            elif m["has_annotations"] or m["has_fulltext"]:
                m["reading_level"] = "B"
            else:
                m["reading_level"] = "A"
        
        _generate_outputs(metadata, fulltext_map, annotation_map, args)
                
        print(f"[*] 耗时: {time.time()-t0:.2f}s")
        print(f"[*] 所有产物已生成至: {args.output_dir}")
        
    finally:
        conn.close()
        shutil.rmtree(tmp_dir, ignore_errors=True)


def supplement_from_global(whitelist_path, metadata_path, db_path, zotero_path):
    """
    全局库回退搜索（P1-2）：对比白名单与已提取的 metadata，
    对白名单中但 metadata 中缺失的文献，从 Zotero 全局库中搜索补充。

    用法：
      python zotero_extractor.py --supplement-whitelist whitelist.json --output-dir 工作目录

    返回：补充的文献数量
    """
    with open(whitelist_path, 'r', encoding='utf-8') as f:
        whitelist = json.load(f)
    with open(metadata_path, 'r', encoding='utf-8') as f:
        metadata = json.load(f)

    # 构建已有文献的 (first_author, year) 集合
    existing_keys = set()
    for m in metadata:
        fa = m.get('first_author_base', m.get('author_str', ''))
        yr = m.get('year', '')
        existing_keys.add((fa, yr))

    # 从白名单中找出缺失的条目
    missing = []
    for cite_key, info in whitelist.items():
        # 解析 citeKey 格式：(作者, 年份) 或 (作者 et al., 年份)
        m = re.match(r'\((.+?),\s*(\d{4}[a-z]?)\)', cite_key)
        if not m:
            continue
        author_str = m.group(1).strip()
        year = m.group(2).strip()

        # 提取首作者
        first_author = author_str
        for sep in ['、', ' & ', ' et al.', '等']:
            if sep in first_author:
                first_author = first_author.split(sep)[0].strip()
                break

        if (first_author, year) not in existing_keys:
            missing.append({
                'citeKey': cite_key,
                'first_author': first_author,
                'year': year,
                'title': info.get('title', ''),
            })

    if not missing:
        print("[*] 全局库回退：白名单文献全部已在 metadata 中，无需搜索。")
        return 0

    print(f"[*] 全局库回退：发现 {len(missing)} 篇白名单文献不在 metadata 中")

    # 从 Zotero 全局库搜索
    conn, tmp_dir = connect_readonly(db_path)
    found_count = 0
    new_items = []

    try:
        for item in missing:
            # 按年份搜索
            cur = conn.execute("""
                SELECT i.itemID, i.key
                FROM items i
                JOIN itemData id ON i.itemID = id.itemID
                JOIN itemDataValues idv ON id.valueID = idv.valueID
                JOIN fields f ON id.fieldID = f.fieldID
                WHERE f.fieldName = 'date'
                AND idv.value LIKE ?
                AND i.itemTypeID NOT IN (
                    SELECT itemTypeID FROM itemTypes WHERE typeName IN ('attachment', 'note', 'annotation')
                )
            """, (f"%{item['year'][:4]}%",))

            candidates = [(row["itemID"], row["key"]) for row in cur]

            for item_id, item_key in candidates:
                # 检查作者是否匹配
                cur2 = conn.execute("""
                    SELECT c.lastName, c.firstName
                    FROM itemCreators ic
                    JOIN creators c ON ic.creatorID = c.creatorID
                    WHERE ic.itemID = ?
                    ORDER BY ic.orderIndex
                    LIMIT 1
                """, (item_id,))
                row = cur2.fetchone()
                if not row:
                    continue

                db_first = (row["lastName"] or "") + (row["firstName"] or "")
                # 模糊匹配首作者
                if item['first_author'] in db_first or db_first in item['first_author']:
                    found_count += 1
                    print(f"  ✅ 找到: {item['citeKey']} → itemID={item_id} key={item_key}")
                    new_items.append(item_id)
                    break
            else:
                print(f"  ❌ 未找到: {item['citeKey']} ({item['first_author']},{item['year']})")

        # 如果找到了新文献，提取其元数据
        if new_items:
            fulltext_map = get_fulltext(conn, new_items, zotero_path)
            new_metadata = get_item_metadata(conn, new_items, fulltext_map)

            # 追加到现有 metadata
            metadata.extend(new_metadata)
            with open(metadata_path, 'w', encoding='utf-8') as f:
                json.dump(metadata, f, ensure_ascii=False, indent=2)

            # 追加到白名单
            for m in new_metadata:
                whitelist[m['citeKey']] = {
                    'title': m['title'],
                    'journal': m['publicationTitle'],
                    'citeKey': m['citeKey'],
                    'has_fulltext': m['itemID'] in fulltext_map,
                    'has_annotations': False,
                    'reading_level': 'B' if m['itemID'] in fulltext_map else 'A',
                }
            with open(whitelist_path, 'w', encoding='utf-8') as f:
                json.dump(whitelist, f, ensure_ascii=False, indent=2)

            print(f"[*] 已追加 {len(new_metadata)} 篇至 metadata.json 和 whitelist")
    finally:
        conn.close()
        shutil.rmtree(tmp_dir, ignore_errors=True)

    return found_count


def main():
    default_zotero = _detect_zotero_path()
    default_db = os.path.join(default_zotero, "zotero.sqlite")

    parser = argparse.ArgumentParser(
        description="Zotero 文献提取器（支持 SQLite 直读和 MCP 混合模式）"
    )
    parser.add_argument("--db", default=default_db, help=f"SQLite 路径 (默认: {default_db})")
    parser.add_argument("--zotero-path", default=default_zotero, help=f"Zotero 根目录 (默认: {default_zotero})")
    parser.add_argument("--collections", nargs="+", help="要提取的集合名称列表（SQLite 模式必须）")
    parser.add_argument("--from-mcp-json", default="", help="MCP 导出的 JSON 文件路径（启用混合模式）")
    parser.add_argument("--output-dir", required=True, help="输出目录")
    parser.add_argument("--search-keys", default="", help="执行全文搜索的关键词，空格分隔")
    parser.add_argument("--max-context", type=int, default=500, help="每个片段的上下文字符数（默认500）")
    parser.add_argument("--coverage-report", action="store_true", help="打印覆盖率诊断报告")
    parser.add_argument("--supplement-whitelist", default="",
                        help="全局库回退模式：指定白名单 JSON 路径，自动搜索缺失文献")
    
    args = parser.parse_args()
    
    # 全局库回退模式
    if args.supplement_whitelist:
        wl_path = args.supplement_whitelist
        meta_path = os.path.join(args.output_dir, "metadata.json")
        if not os.path.exists(wl_path):
            print(f"❌ 错误: 白名单不存在: {wl_path}")
            sys.exit(1)
        if not os.path.exists(meta_path):
            print(f"❌ 错误: metadata.json 不存在: {meta_path}")
            sys.exit(1)
        zotero_path = getattr(args, 'zotero_path', default_zotero) or default_zotero
        supplement_from_global(wl_path, meta_path, args.db, zotero_path)
        return

    if args.from_mcp_json:
        # === MCP 混合模式 ===
        if not os.path.exists(args.from_mcp_json):
            print(f"❌ 错误: MCP JSON 文件不存在: {args.from_mcp_json}")
            sys.exit(1)
        _run_mcp_mode(args)
    else:
        # === 经典 SQLite 模式 ===
        if not args.collections:
            print("❌ 错误: SQLite 模式下必须指定 --collections")
            sys.exit(1)
        _run_sqlite_mode(args)

if __name__ == "__main__":
    main()

