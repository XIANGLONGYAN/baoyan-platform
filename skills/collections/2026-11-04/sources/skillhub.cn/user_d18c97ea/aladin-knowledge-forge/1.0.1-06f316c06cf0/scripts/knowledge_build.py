#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
knowledge_build.py —— 阿拉丁·个人知识库工作台 · 知识抽取与结构化层
把归一后的 IR（aladin.kb-ir/v1）加工成结构化知识库（aladin.kb-build/v1）：
  1. 实体/关键词抽取（中英混排 + 数字 + URL + #标签 + @提及）
  2. PARA 域分类（Project / Area / Resource / Archive / 未分类）
  3. 双向链接（显式 [[笔记名]] + 隐式实体共现，输出 links_out 与全局 links_in 反向链接）
  4. Zettelkasten 原子笔记拆分（按句/段切分为自包含原子卡）
  5. MOC 内容地图（按域 + 按高频主题聚合导航）
  6. 渐进式总结（5 层：原文→高亮句→核心句→一句话→标签）
  7. 间隔复习卡（Anki/复习清单可消费）
  8. 单笔记质量评分（0-100）+ A-D 门禁（READY/REVIEW/SPARSE）
  9. 知识库健康度（连通度/域覆盖/孤立笔记/冗余）
纯标准库、零 API、零密钥、离线可跑、内容确定性可复算。
"""
import argparse
import json
import os
import re
import sys
import datetime
import math

BUILD_VERSION = "aladin.kb-build/v1"

# ---------- 停用词（中文常见虚词 + 英文停用词） ----------
CN_STOP = set("的 了 和 是 在 我 有 也 就 不 都 而 及 与 或 一个 一种 这个 那个 我们 你们 他们 它们 因为 所以 但是 如果 可以 进行 通过 对于 以及 之后 之前 关于 这些 那些 这样 那样 什么 怎么 如何 一些 很多 自己 没有 不是 就是 还是 已经 可能 应该 需要 成为 目前 由于 例如 包括 根据 方面 问题 情况 工作 时间 使用 方式 一种 这种 那种".split())
EN_STOP = set("the a an and or but of to in on for with is are was were be been being this that these those it its as at by from we you they he she i my your our their not no if then so can will would should may might do does did have has had".split())

# ---------- 领域关键词（PARA 启发式） ----------
DOMAIN_KEYWORDS = {
    "Project": ["项目", "计划", "目标", "里程碑", "deadline", "截止", "交付", "进行中", "待办", "本周", "排期", "上线", "发布", "冲刺", "kpi", "okr"],
    "Area": ["职责", "负责", "持续", "日常", "运营", "维护", "健康", "财务", "习惯", "长期", "领域", "管理", "每季度", "每月", "每周"],
    "Resource": ["参考", "资料", "模板", "清单", "指南", "怎么", "如何", "教程", "方法", "技巧", "最佳实践", "文档", "手册", "库", "速查", "原则"],
    "Archive": ["已完成", "归档", "历史", "过去", "结项", "复盘", "旧", "2023", "2024", "2025", "年终", "总结去年"],
}


# ---------- 句子切分 ----------
def split_sentences(text):
    text = text.replace("\r\n", "\n").strip()
    # 保护 URL / 英文缩写
    parts = re.split(r"(?<=[。！？!?；;\.\n])", text)
    sents = []
    buf = ""
    for p in parts:
        buf += p
        if buf.strip():
            sents.append(buf.strip())
            buf = ""
    if buf.strip():
        sents.append(buf.strip())
    # 去掉纯标点/空
    return [s for s in sents if re.search(r"[\u4e00-\u9fffA-Za-z0-9]", s)]


# ---------- 实体/关键词抽取 ----------
def _lcs_len(a, b):
    """最长公共子串长度（用于判定相邻滑动碎片）。"""
    la, lb = len(a), len(b)
    if la == 0 or lb == 0:
        return 0
    dp0 = [0] * (lb + 1)
    best = 0
    for i in range(1, la + 1):
        dp1 = [0] * (lb + 1)
        ca = a[i - 1]
        for j in range(1, lb + 1):
            if ca == b[j - 1]:
                dp1[j] = dp0[j - 1] + 1
                if dp1[j] > best:
                    best = dp1[j]
        dp0 = dp1
    return best


def extract_entities(text, top_n=18):
    ents = {"chinese": [], "english": [], "numbers": [], "urls": [], "tags": [], "mentions": []}
    # URL
    for m in re.findall(r"https?://[^\s，。！？）)】\]]+", text):
        ents["urls"].append(m)
    # #标签
    for m in re.findall(r"#([^\s#，。！？]+)", text):
        ents["tags"].append(m)
    # @提及
    for m in re.findall(r"@([A-Za-z0-9_\u4e00-\u9fff]+)", text):
        ents["mentions"].append(m)
    # 数字/金额
    for m in re.findall(r"\d+(?:\.\d+)?\s?(?:%|万|亿|元|个|天|次|年|月|日|小时|分钟|人|页|篇)?", text):
        if re.search(r"\d", m):
            ents["numbers"].append(m)

    cn_blob = re.sub(r"[A-Za-z0-9]+", " ", text)
    # 边字符（出现在词首/词尾会破坏词性，如虚词、方位词、标点）
    EDGE_BAD = set("的 了 是 在 我 有 也 就 不 都 而 及 与 或 这 那 他 它 们 会 把 被 给 让 使 将 从 到 以 为 之 其 此 该 等 中 上 下 里 内 外 前 后 时 处 对 据 因 但 如 若 则 并 且 又 再 更 最 。 ， 、 ！ ？ ； ： ． ·".split())
    PUNCT_C = set("。，、！？；：．·…—“”‘’（）()【】《》〈〉「」『』\n\t ")
    # 中文分词：取标点/英文/数字/空白界定的「最大汉字串」，再取其所有 2-5 字连续子段。
    # 这样每个候选词都是真实连续短语的一部分，避免窗口滑动产生的边界碎片。
    runs = re.findall(r"[\u4e00-\u9fff]{2,}", cn_blob)
    candidates = {}
    first_pos = {}  # 每个子段首次出现的全局位置（run_idx, offset），用于锚定去重
    for run_idx, run in enumerate(runs):
        if run in CN_STOP:
            continue
        L = len(run)
        for n in (2, 3, 4, 5):
            if n > L:
                break
            for i in range(L - n + 1):
                w = run[i:i + n]
                if w in CN_STOP or w[0] in EDGE_BAD or w[-1] in EDGE_BAD:
                    continue
                if w[0] == "域" and w not in ("领域", "区域", "水域", "海域", "流域", "音域", "疆域", "值域", "视野"):
                    continue
                candidates[w] = candidates.get(w, 0) + 1
                pos = (run_idx, i)
                if w not in first_pos:
                    first_pos[w] = pos
    # 长词优先；丢弃锚点落在某已保留更长词「滑动窗口」内的短碎片。
    # 锚点 (run_idx, offset) 落在保留词 [koff, koff+len(kw)) 区间内 => 该碎片是同一短语的滑动窗口，丢弃。
    cn_sorted = sorted(((w, c) for w, c in candidates.items() if c >= 1 and len(w) >= 2),
                       key=lambda x: (-len(x[0]), -x[1]))
    final = []
    for w, c in cn_sorted:
        if len(final) >= top_n:
            break
        ridx, off = first_pos[w]
        dominated = False
        for kw, kc in final:
            kri, koff = first_pos[kw]
            if kri == ridx and koff <= off < koff + len(kw):
                dominated = True
                break
        if dominated:
            continue
        final.append((w, c))
    ents["chinese"] = [{"term": w, "count": c} for w, c in final]

    # 英文词
    en_counts = {}
    for m in re.findall(r"[A-Za-z][A-Za-z0-9_\-]+", text):
        ml = m.lower()
        if ml in EN_STOP or len(ml) < 3:
            continue
        en_counts[ml] = en_counts.get(ml, 0) + 1
    ents["english"] = [{"term": w, "count": c} for w, c in
                       sorted(en_counts.items(), key=lambda x: (-x[1], x[0]))[:8]]
    return ents


def all_terms(ents):
    """聚合所有实体词（小写）用于共现/链接。"""
    terms = set()
    for d in ents["chinese"]:
        terms.add(d["term"])
    for d in ents["english"]:
        terms.add(d["term"].lower())
    for t in ents["tags"]:
        terms.add("#" + t.lower())
    return terms


# ---------- PARA 域分类 ----------
def classify_domain(title, body):
    blob = (title + " " + body).lower()
    scores = {}
    for dom, kws in DOMAIN_KEYWORDS.items():
        s = sum(blob.count(k) for k in kws)
        if s:
            scores[dom] = s
    if not scores:
        return "未分类"
    best = max(scores.items(), key=lambda x: x[1])
    return best[0]


# ---------- 显式 [[wikilink]] 解析 ----------
def explicit_links(body, title_index):
    out = []
    for m in re.findall(r"\[\[([^\]]+)\]\]", body):
        name = m.strip()
        if name in title_index:
            out.append(title_index[name])
    return out


# ---------- 单笔记处理 ----------
def build_note(rec, idx):
    body = rec["raw_text"]
    # 去除 [[wikilink]] 括号，避免其进入实体统计
    clean_body = re.sub(r"\[\[([^\]]+)\]\]", r"\1", body)
    ents = extract_entities(clean_body)
    terms = all_terms(ents)
    sentences = split_sentences(body)

    # 关键句：含实体高频词的句子优先
    term_weights = {}
    for d in ents["chinese"]:
        term_weights[d["term"]] = d["count"]
    for d in ents["english"]:
        term_weights[d["term"].lower()] = d["count"]

    scored = []
    for s in sentences:
        sw = sum(term_weights.get(t, 0) for t in term_weights if t in s.lower())
        sw += 0.5 if len(s) >= 12 else 0
        scored.append((sw, s))
    scored.sort(key=lambda x: -x[0])
    key_sentences = [s for _, s in scored[: max(3, min(6, len(sentences) // 3 + 2))]]
    if not key_sentences and sentences:
        key_sentences = [sentences[0]]

    core_sentence = scored[0][1] if scored else body[:60]

    # 一句话摘要
    oneliner = re.sub(r"[。！？!?；;]+.*$", "", core_sentence).strip()
    oneliner = oneliner[:80] if len(oneliner) > 80 else oneliner

    summary = {
        "layer1_full": body,
        "layer2_highlights": key_sentences,
        "layer3_core": core_sentence,
        "layer4_oneliner": oneliner,
        "layer5_label": ents["chinese"][0]["term"] if ents["chinese"] else (rec["title"][:10] if rec["title"] else "未命名"),
    }

    # 原子笔记拆分
    atoms = []
    cur = ""
    for s in sentences:
        if len(cur) + len(s) <= 220:
            cur += s
        else:
            if cur:
                atoms.append(cur.strip())
            cur = s
    if cur:
        atoms.append(cur.strip())
    # 确保至少一张
    if not atoms:
        atoms = [body[:200]]
    atomic = [{"id": f"{rec['id']}-A{j+1:02d}", "text": a} for j, a in enumerate(atoms)]

    domain = classify_domain(rec["title"], body)

    return {
        "id": rec["id"],
        "title": rec["title"],
        "word_count": rec["word_count"],
        "entities": ents,
        "domain": domain,
        "key_sentences": key_sentences,
        "summary": summary,
        "atomic_notes": atomic,
        "atom_count": len(atomic),
        "terms": sorted(terms),
        "links_out_explicit": [],  # 由全局填充
        "links_out_implicit": [],  # 由全局填充
        "links_in": [],
    }


def main():
    ap = argparse.ArgumentParser(description="knowledge build -> structured KB")
    ap.add_argument("ir_path", help="IR json 路径（knowledge_ingest.py 输出）")
    ap.add_argument("--out", default="build.json", help="输出 build.json 路径")
    args = ap.parse_args()

    ir = json.load(open(args.ir_path, encoding="utf-8"))
    records = ir.get("records", [])
    if not records:
        sys.stderr.write("[error] IR 中无有效记录\n")
        sys.exit(2)

    notes = [build_note(r, i) for i, r in enumerate(records)]

    # 标题->id 索引（用于 [[wikilink]]）
    title_index = {}
    for n in notes:
        t = n["title"].strip()
        if t:
            title_index.setdefault(t, n["id"])

    # 全局实体共现索引：term -> set(note id)
    term_index = {}
    for n in notes:
        for t in n["terms"]:
            term_index.setdefault(t, set()).add(n["id"])

    # 双向链接：隐式（共现 >=2 显著实体）
    for n in notes:
        explicit = explicit_links(n["summary"]["layer1_full"], title_index)
        n["links_out_explicit"] = explicit
        implicit = set()
        for t in n["terms"]:
            peers = term_index.get(t, set())
            for pid in peers:
                if pid == n["id"]:
                    continue
                # 仅当该 term 在目标笔记也出现，且共享显著实体>=2
                implicit.add(pid)
        # 计算共享实体数，过滤弱连接
        shared = {}
        for pid in implicit:
            if pid == n["id"]:
                continue
            pt = next(x for x in notes if x["id"] == pid)
            common = set(n["terms"]) & set(pt["terms"])
            if len(common) >= 2:
                shared[pid] = len(common)
        n["links_out_implicit"] = sorted(shared.keys(), key=lambda k: -shared[k])

    # 反向链接 links_in
    by_id = {n["id"]: n for n in notes}
    for n in notes:
        for pid in set(n["links_out_explicit"]) | set(n["links_out_implicit"]):
            if pid in by_id:
                by_id[pid]["links_in"].append(n["id"])

    # MOC 内容地图：按域 + 按高频主题
    moc_by_domain = {}
    for n in notes:
        moc_by_domain.setdefault(n["domain"], []).append(n["id"])
    # 高频主题词（出现于 >=2 篇）
    theme_index = {}
    for t, ids in term_index.items():
        if len(ids) >= 2 and not t.startswith("#"):
            theme_index[t] = sorted(ids)
    moc_by_theme = dict(sorted(theme_index.items(), key=lambda x: -len(x[1]))[:20])

    # 间隔复习卡
    cards = []
    for n in notes:
        for s in n["key_sentences"][:3]:
            cards.append({
                "note_id": n["id"],
                "note_title": n["title"],
                "type": "fact",
                "front": f"《{n['title']}》的一条关键知识：",
                "back": s,
            })
    # 主题回顾卡
    for t, ids in list(moc_by_theme.items())[:8]:
        cards.append({
            "note_id": None,
            "note_title": "主题回顾",
            "type": "theme",
            "front": f"主题「{t}」关联了哪些笔记？",
            "back": "、".join(by_id[i]["title"] for i in ids),
        })

    # 质量评分 + 门禁
    for n in notes:
        score = 0
        score += 15 if n["word_count"] >= 80 else (8 if n["word_count"] >= 30 else 3)  # 完整性
        score += min(25, len(n["entities"]["chinese"]) * 3 + len(n["entities"]["english"]) * 2)  # 实体丰富度
        conn = len(n["links_out_explicit"]) + len(n["links_out_implicit"]) + len(n["links_in"])
        score += min(25, conn * 4)  # 连通度
        score += min(20, n["atom_count"] * 3)  # 原子结构
        score += 15 if n["summary"]["layer4_oneliner"] else 5  # 摘要
        score = max(0, min(100, score))
        n["quality_score"] = score
        n["quality_gate"] = "READY" if score >= 75 else ("REVIEW" if score >= 50 else "SPARSE")

    # 知识库健康度
    n_notes = len(notes)
    orphan = [n["id"] for n in notes if not n["links_in"] and not n["links_out_explicit"] and not n["links_out_implicit"]]
    domains_covered = sorted(set(n["domain"] for n in notes))
    avg_links = sum(len(n["links_out_explicit"]) + len(n["links_out_implicit"]) for n in notes) / max(1, n_notes)
    # 冗余：共享实体>=5 的笔记对
    redundancy = []
    for i in range(n_notes):
        for j in range(i + 1, n_notes):
            common = set(notes[i]["terms"]) & set(notes[j]["terms"])
            if len(common) >= 5:
                redundancy.append({"a": notes[i]["id"], "b": notes[j]["id"], "common": len(common)})
    health = {
        "note_count": n_notes,
        "domain_coverage": domains_covered,
        "avg_outlinks": round(avg_links, 2),
        "orphan_notes": orphan,
        "orphan_count": len(orphan),
        "redundancy_pairs": redundancy[:20],
        "connectivity_score": round(min(100, avg_links * 12 + (n_notes - len(orphan)) / max(1, n_notes) * 40), 1),
    }

    build = {
        "version": BUILD_VERSION,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "source_ir": ir.get("version"),
        "notes": notes,
        "moc": {"by_domain": moc_by_domain, "by_theme": moc_by_theme},
        "review_cards": cards,
        "health": health,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(build, f, ensure_ascii=False, indent=2)
    sys.stderr.write(f"[ok] build 写入 {args.out}：{n_notes} 篇，孤立 {len(orphan)}，域覆盖 {domains_covered}\n")


if __name__ == "__main__":
    main()
