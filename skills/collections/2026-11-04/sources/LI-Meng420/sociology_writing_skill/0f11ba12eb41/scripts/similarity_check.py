"""
similarity_check.py — 段落与 AI 综述文本相似度检查

用法:
  python similarity_check.py --draft final_draft.md --bank literature_bank.json [--threshold 0.30]

功能:
  1. 将 final_draft.md 按空行分段
  2. 将每段与 literature_bank.json 中所有章节的 review_text 对比
  3. 计算两种相似度指标：
     - 字符 4-gram Jaccard 相似度（整体重叠率）
     - 最长公共子串占比（检测直接复制）
  4. 超过阈值的段落标红报警

无外部依赖，仅使用 Python 标准库。
"""

import argparse
import json
import re
import sys
from pathlib import Path


# ═══════════════════════════════════════════════
# 相似度计算
# ═══════════════════════════════════════════════

def char_ngrams(text, n=4):
    """提取字符级 n-gram 集合。"""
    text = re.sub(r'\s+', '', text)  # 去除空白
    if len(text) < n:
        return set()
    return {text[i:i+n] for i in range(len(text) - n + 1)}


def jaccard_similarity(set_a, set_b):
    """Jaccard 相似度。"""
    if not set_a or not set_b:
        return 0.0
    intersection = set_a & set_b
    union = set_a | set_b
    return len(intersection) / len(union)


def longest_common_substring(s1, s2):
    """最长公共子串长度（动态规划，空间优化版）。"""
    s1 = re.sub(r'\s+', '', s1)
    s2 = re.sub(r'\s+', '', s2)
    if not s1 or not s2:
        return 0, ""
    
    # 限制长度避免内存爆炸
    max_len = 5000
    s1 = s1[:max_len]
    s2 = s2[:max_len]
    
    m, n = len(s1), len(s2)
    prev = [0] * (n + 1)
    best_len = 0
    best_end = 0
    
    for i in range(1, m + 1):
        curr = [0] * (n + 1)
        for j in range(1, n + 1):
            if s1[i-1] == s2[j-1]:
                curr[j] = prev[j-1] + 1
                if curr[j] > best_len:
                    best_len = curr[j]
                    best_end = i
        prev = curr
    
    best_str = s1[best_end - best_len:best_end] if best_len > 0 else ""
    return best_len, best_str


def compute_similarity(paragraph, review_text):
    """计算段落与 review_text 的相似度指标。"""
    # 4-gram Jaccard
    pg_ngrams = char_ngrams(paragraph, 4)
    rt_ngrams = char_ngrams(review_text, 4)
    jaccard = jaccard_similarity(pg_ngrams, rt_ngrams)
    
    # 最长公共子串
    lcs_len, lcs_str = longest_common_substring(paragraph, review_text)
    para_len = len(re.sub(r'\s+', '', paragraph))
    lcs_ratio = lcs_len / para_len if para_len > 0 else 0.0
    
    return {
        "jaccard_4gram": jaccard,
        "lcs_length": lcs_len,
        "lcs_ratio": lcs_ratio,
        "lcs_text": lcs_str,
    }


# ═══════════════════════════════════════════════
# 段落提取
# ═══════════════════════════════════════════════

def extract_paragraphs(md_text):
    """从 Markdown 文本中提取正文段落（跳过标题、引用、参考文献）。"""
    paragraphs = []
    in_references = False
    
    for block in re.split(r'\n\s*\n', md_text):
        block = block.strip()
        if not block:
            continue
        
        # 跳过参考文献区
        if re.match(r'^#{1,3}\s*参考文献', block) or block == '参考文献':
            in_references = True
            continue
        if in_references:
            continue
        
        # 跳过标题行
        if re.match(r'^#{1,6}\s', block):
            continue
        
        # 跳过过短的段落（如作者行）
        clean = re.sub(r'\s+', '', block)
        if len(clean) < 50:
            continue
        
        paragraphs.append(block)
    
    return paragraphs


# ═══════════════════════════════════════════════
# 主流程
# ═══════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="段落与 AI 综述文本相似度检查",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python similarity_check.py --draft final_draft.md --bank literature_bank.json
  python similarity_check.py --draft final_draft.md --bank literature_bank.json --threshold 0.25
  python similarity_check.py --draft drafts/sec1_引言.md --bank literature_bank.json --section 引言
        """,
    )
    parser.add_argument("--draft", required=True, help="草稿/终稿 Markdown 文件路径")
    parser.add_argument("--bank", required=True, help="literature_bank.json 路径")
    parser.add_argument("--threshold", type=float, default=0.30,
                        help="Jaccard 相似度报警阈值（默认 0.30）")
    parser.add_argument("--lcs-threshold", type=int, default=10,
                        help="最长公共子串报警长度（默认 10 字）")
    parser.add_argument("--section", default=None,
                        help="仅对比指定章节的 review_text（默认对比全部章节）")
    parser.add_argument("--output", default=None,
                        help="输出 JSON 报告路径（默认仅打印到终端）")

    args = parser.parse_args()

    # 读取文件
    draft_path = Path(args.draft)
    bank_path = Path(args.bank)

    if not draft_path.exists():
        print(f"❌ 草稿文件不存在: {draft_path}")
        sys.exit(1)
    if not bank_path.exists():
        print(f"❌ 文本库不存在: {bank_path}")
        sys.exit(1)

    draft_text = draft_path.read_text(encoding="utf-8")

    # ── 加载对比源（支持 JSON 文件 或 Markdown 目录） ──
    if bank_path.is_dir():
        # 目录模式：遍历所有 .md 文件，每份知识卡片作为一个对比源
        md_files = sorted(bank_path.glob("*.md"))
        if not md_files:
            print(f"❌ 目录中无 .md 文件: {bank_path}")
            sys.exit(1)
        review_texts = {}
        for md_file in md_files:
            content = md_file.read_text(encoding="utf-8").strip()
            if content:
                review_texts[md_file.stem] = content
        if not review_texts:
            print(f"❌ 目录中 .md 文件均为空: {bank_path}")
            sys.exit(1)
        bank_label = f"{bank_path.name}/ ({len(review_texts)} 份知识卡片)"
    else:
        # JSON 模式：原有 literature_bank.json 逻辑
        bank_data = json.loads(bank_path.read_text(encoding="utf-8"))
        sections = bank_data.get("sections", {})
        if args.section:
            if args.section not in sections:
                print(f"❌ 章节 '{args.section}' 不在 {bank_path.name} 中")
                print(f"   可用章节: {list(sections.keys())}")
                sys.exit(1)
            review_texts = {args.section: sections[args.section].get("review_text", "")}
        else:
            review_texts = {
                name: sec.get("review_text", "")
                for name, sec in sections.items()
                if sec.get("review_text")
            }
        bank_label = bank_path.name

    # 合并所有 review_text（用于整体对比）
    combined_review = "\n".join(review_texts.values())

    # 提取段落
    paragraphs = extract_paragraphs(draft_text)

    if not paragraphs:
        print("⚠️ 未提取到正文段落")
        sys.exit(0)

    print(f"=== 文本相似度检查 ===")
    print(f"  草稿: {draft_path.name}")
    print(f"  文本库: {bank_label}")
    print(f"  章节数: {len(review_texts)}")
    print(f"  段落数: {len(paragraphs)}")
    print(f"  Jaccard 阈值: {args.threshold:.0%}")
    print(f"  LCS 阈值: {args.lcs_threshold} 字")
    print()

    # 逐段对比
    results = []
    warnings = 0
    critical = 0

    for i, para in enumerate(paragraphs, 1):
        para_preview = re.sub(r'\s+', ' ', para)[:60]

        # 与合并后的全部 review_text 对比
        sim = compute_similarity(para, combined_review)

        # 找到最相似的单个章节
        best_section = ""
        best_jaccard = 0.0
        for sec_name, rt in review_texts.items():
            sec_sim = compute_similarity(para, rt)
            if sec_sim["jaccard_4gram"] > best_jaccard:
                best_jaccard = sec_sim["jaccard_4gram"]
                best_section = sec_name

        # 判定级别
        jaccard = sim["jaccard_4gram"]
        lcs_len = sim["lcs_length"]
        
        if jaccard >= args.threshold * 1.5 or lcs_len >= args.lcs_threshold * 2:
            level = "🔴 严重"
            critical += 1
        elif jaccard >= args.threshold or lcs_len >= args.lcs_threshold:
            level = "🟡 警告"
            warnings += 1
        else:
            level = "🟢 通过"

        result = {
            "paragraph_index": i,
            "preview": para_preview,
            "jaccard_4gram": round(jaccard, 3),
            "lcs_length": lcs_len,
            "lcs_ratio": round(sim["lcs_ratio"], 3),
            "lcs_text": sim["lcs_text"][:50],
            "best_match_section": best_section,
            "level": level,
        }
        results.append(result)

        # 打印
        level_str = level
        print(f"  段{i:>2} {level_str}  Jaccard={jaccard:.1%}  LCS={lcs_len}字({sim['lcs_ratio']:.0%})")
        print(f"       ← 最似章节: {best_section}")
        print(f"       {para_preview}...")
        if lcs_len >= args.lcs_threshold:
            print(f"       ⚠ 重复片段: \"{sim['lcs_text'][:40]}...\"")
        print()

    # 汇总
    print(f"=== 汇总 ===")
    print(f"  总段落: {len(paragraphs)}")
    print(f"  🟢 通过: {len(paragraphs) - warnings - critical}")
    print(f"  🟡 警告: {warnings}")
    print(f"  🔴 严重: {critical}")
    
    avg_jaccard = sum(r["jaccard_4gram"] for r in results) / len(results) if results else 0
    print(f"  平均 Jaccard: {avg_jaccard:.1%}")

    if critical > 0:
        print(f"\n  ❌ 发现 {critical} 段严重相似，建议重写")
    elif warnings > 0:
        print(f"\n  ⚠️ 发现 {warnings} 段需要注意，建议检查")
    else:
        print(f"\n  ✅ 全部段落通过相似度检查")

    # 输出 JSON 报告
    if args.output:
        report = {
            "draft_file": str(draft_path),
            "bank_file": str(bank_path),
            "threshold": args.threshold,
            "lcs_threshold": args.lcs_threshold,
            "total_paragraphs": len(paragraphs),
            "passed": len(paragraphs) - warnings - critical,
            "warnings": warnings,
            "critical": critical,
            "avg_jaccard": round(avg_jaccard, 3),
            "details": results,
        }
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"\n  报告已保存: {args.output}")


if __name__ == "__main__":
    main()
