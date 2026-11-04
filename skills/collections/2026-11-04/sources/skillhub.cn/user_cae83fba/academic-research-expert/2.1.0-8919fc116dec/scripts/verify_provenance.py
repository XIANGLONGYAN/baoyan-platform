#!/usr/bin/env python3
"""Page-level provenance verification: is this claim actually in the source?

Pure standard library (argparse/json/re/sys/unicodedata/datetime/pathlib/typing/collections/difflib).

Design principle: MARK ONLY, NEVER DELETE. There is no --in-place flag and the
output has no removed_claims key. High-risk claims are flagged for human review;
removing a user's manuscript text is an irreversible destructive operation and
the decision belongs to the author (see agent.yaml human_review_must_not_be_automated).

Usage:
  python3 verify_provenance.py --source paper.txt --claims claims.json
  python3 verify_provenance.py --source paper.txt --claims claims.json --out audit.json
  python3 verify_provenance.py --source paper.txt --stats-only

Exit codes:
  0 = no claim flagged high risk
  1 = at least one claim flagged high risk (must surface in deliverable)
  2 = usage or input error (including PDF input)
  3 = source too short/empty to build an index
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

STRONG_TYPES = {"key_result", "direct_quote", "table_cell"}
MEDIUM_TYPES = {"paraphrase", "comparison", "summary_card"}
WEAK_TYPES = {"opinion", "question", "recommendation"}

PUNCT_RE = re.compile(r"[.,;:()\[\]{}\"'’“”，。；：、！？]")
WS_RE = re.compile(r"\s+")
NUMBER_RE = re.compile(r"(?<![A-Za-z_])\d+(?:[.,]\d+)?\s*(?:[kKmMbB%]|%)?(?![A-Za-z_])")
NAME_RE = re.compile(r"\b[A-Z][a-zA-Z]{2,}(?:[-_][A-Z0-9][a-zA-Z0-9]+)*\b")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
PAGE_RE = re.compile(r"(?:^|\n)(?:p{1,2}\.\s*)?(\d{1,4})(?=\s|$)")

DEGRADE_HIGH_RATIO = 0.60
DEGRADE_FAILED_COUNT = 3


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = WS_RE.sub(" ", text)
    text = PUNCT_RE.sub(" ", text)
    return text.lower().strip()


def tokenize(text: str) -> list[str]:
    return [t for t in normalize(text).split(" ") if t]


def ngrams(tokens: list[str], n: int) -> set[tuple]:
    return {tuple(tokens[i: i + n]) for i in range(len(tokens) - n + 1)}


def extract_numbers(text: str) -> set[str]:
    out = set()
    for m in NUMBER_RE.finditer(unicodedata.normalize("NFC", text)):
        tok = m.group(0).strip()
        tok = re.sub(r"(?<=\d),(?=\d{3}\b)", "", tok)  # 52,002 -> 52002
        tok = re.sub(r"\s+", "", tok)
        out.add(tok.lower())
    return out


def extract_names(text: str) -> set[str]:
    return {m.group(0).replace("_", "-").lower() for m in NAME_RE.finditer(text)}


def build_index(source: str) -> dict:
    tokens = tokenize(source)
    pages = [int(m.group(1)) for m in PAGE_RE.finditer(source)]
    return {
        "tokens": tokens,
        "grams5": ngrams(tokens, 5),
        "grams3": ngrams(tokens, 3),
        "numbers": extract_numbers(source),
        "names": extract_names(source),
        "cjk_ratio": len(CJK_RE.findall(source)) / max(1, len(source)),
        "total_pages": max(pages) if pages else 0,
    }


def check_claim(claim: dict, idx: dict, profile: str) -> dict:
    ctype = (claim.get("type") or "opinion").lower()
    text = claim.get("text") or ""
    if not text.strip():
        return {
            "id": claim.get("id"),
            "type": ctype,
            "text": text[:80],
            "ngram_match_confidence": "skipped",
            "match_details": {},
            "hallucination_risk": "unknown",
            "action_required": "manual_review",
            "suggested_action": "claim 为空，请补全或删除该条。",
        }

    if ctype in WEAK_TYPES:
        return {
            "id": claim.get("id"),
            "type": ctype,
            "text": text[:80],
            "ngram_match_confidence": "skipped",
            "match_details": {"reason": "weak_type_not_checked"},
            "hallucination_risk": "none",
            "action_required": "none",
        }

    ctokens = tokenize(text)
    c5 = ngrams(ctokens, 5)
    c3 = ngrams(ctokens, 3)

    hit5 = len(c5 & idx["grams5"]) if c5 else 0
    ratio5 = hit5 / len(c5) if c5 else 0.0
    hit3 = len(c3 & idx["grams3"]) if c3 else 0
    ratio3 = hit3 / len(c3) if c3 else 0.0
    independent3 = sum(1 for g in c3 if g in idx["grams3"])

    c_nums = extract_numbers(text)
    c_names = extract_names(text)
    nums_ok = c_nums & idx["numbers"]
    nums_bad = c_nums - idx["numbers"]
    names_ok = c_names & idx["names"]
    names_bad = c_names - idx["names"]

    cross_lang = bool(CJK_RE.search(text)) and idx["cjk_ratio"] < 0.2
    confidence = "failed"
    if cross_lang:
        if not nums_bad and not names_bad:
            confidence = "medium" if len(nums_ok) + len(names_ok) >= 2 else "low"
        else:
            confidence = "failed"
    elif ratio5 == 1.0 and not nums_bad and not names_bad:
        confidence = "high"
    elif ratio5 > 0 and not nums_bad and not names_bad:
        confidence = "medium"
    elif independent3 >= 2 and not nums_bad and not names_bad:
        confidence = "medium"
    elif independent3 >= 2 and (nums_bad or names_bad):
        confidence = "low"

    if profile == "strict" and confidence == "medium":
        confidence = "low"
    elif profile == "permissive" and confidence == "low" and not nums_bad and not names_bad:
        confidence = "medium"

    if confidence == "high":
        risk = "none"
    elif confidence == "medium":
        risk = "low"
    elif confidence == "low":
        risk = "medium"
    else:
        risk = "high"

    action = "none" if risk in ("none",) else ("human_review" if risk in ("medium", "high") else "none")

    result = {
        "id": claim.get("id"),
        "type": ctype,
        "text": text[:120],
        "ngram_match_confidence": confidence,
        "match_details": {
            "5gram_hit_ratio": round(ratio5, 3),
            "3gram_hit_ratio": round(ratio3, 3),
            "independent_3gram_hits": independent3,
            "numbers_matched": sorted(nums_ok),
            "numbers_mismatched": sorted(nums_bad),
            "names_matched": sorted(names_ok),
            "names_mismatched": sorted(names_bad),
            "cross_language_paraphrase": cross_lang,
        },
        "hallucination_risk": risk,
        "action_required": action,
    }

    if risk == "high":
        hint = ""
        cand = difflib.get_close_matches(
            " ".join(ctokens[:12]), " ".join(idx["tokens"][:400]), n=1, cutoff=0.1
        )
        if cand:
            hint = f" 原文相近片段：{cand[0][:100]}"
        result["suggested_action"] = (
            "此陈述在原文中未找到对应表述，且数字或专名有失配。请核对原文，或删除该陈述。"
            + hint
        )
    elif risk == "medium":
        result["suggested_action"] = "匹配度偏低，建议人工确认该陈述是否忠于原文。"

    # page check
    page = claim.get("page")
    if page is not None:
        if idx["total_pages"] and not (1 <= int(page) <= idx["total_pages"]):
            result["hallucination_risk"] = "high"
            result["action_required"] = "human_review"
            result["suggested_action"] = f"页码 {page} 超出原文总页数 {idx['total_pages']}。"
        result.setdefault("match_details", {})["page_verified"] = True
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify claims against source text (mark only, never delete)")
    ap.add_argument("--source", required=True, help="Source text file (.txt/.md). PDF is NOT supported.")
    ap.add_argument("--claims", help="JSON file with {\"claims\": [...]}")
    ap.add_argument("--out", help="Write audit JSON here (default: stdout only)")
    ap.add_argument("--profile", choices=["strict", "standard", "permissive"], default="standard")
    ap.add_argument("--stats-only", action="store_true", help="Report source stats only, no claim check")
    args = ap.parse_args()

    src_path = Path(args.source)
    if src_path.suffix.lower() == ".pdf":
        print(
            "PDF 输入不受支持。本脚本不解析 PDF，请粘贴文本层为 .txt 或 .md 后重试。",
            file=sys.stderr,
        )
        return 2
    if not src_path.exists():
        print(f"Source not found: {args.source}", file=sys.stderr)
        return 2
    source = src_path.read_text(encoding="utf-8", errors="ignore")
    if len(source.strip()) < 200:
        print("Source too short (<200 chars) to build ngram index.", file=sys.stderr)
        return 3

    idx = build_index(source)
    audit = {
        "audit_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_file": src_path.name,
        "source_stats": {
            "chars": len(source),
            "tokens": len(idx["tokens"]),
            "cjk_ratio": round(idx["cjk_ratio"], 4),
            "numbers": len(idx["numbers"]),
            "names": len(idx["names"]),
            "total_pages_detected": idx["total_pages"],
        },
        "policy": "mark_only_never_delete",
    }

    if args.stats_only:
        audit["total_claims_checked"] = 0
        print(json.dumps(audit, ensure_ascii=False, indent=2))
        return 0

    if not args.claims:
        print("--claims is required unless --stats-only is used.", file=sys.stderr)
        return 2
    claims_path = Path(args.claims)
    if not claims_path.exists():
        print(f"Claims file not found: {args.claims}", file=sys.stderr)
        return 2
    try:
        payload = json.loads(claims_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"Claims file is not valid JSON: {e}", file=sys.stderr)
        return 2

    claims = payload.get("claims") if isinstance(payload, dict) else payload
    if not isinstance(claims, list):
        print("Claims file must contain a list under `claims`.", file=sys.stderr)
        return 2

    results = [check_claim(c, idx, args.profile) for c in claims if isinstance(c, dict)]

    dist = Counter(r["ngram_match_confidence"] for r in results)
    breakdown = {
        "strong": sum(1 for r in results if r["type"] in STRONG_TYPES),
        "medium": sum(1 for r in results if r["type"] in MEDIUM_TYPES),
        "weak_skipped": sum(1 for r in results if r["type"] in WEAK_TYPES),
    }
    total = len(results)
    high_ratio = (dist.get("high", 0) / total) if total else 0.0
    flagged = [r["id"] for r in results if r["hallucination_risk"] in ("medium", "high")]

    reason = None
    if any(r["hallucination_risk"] == "high" and r["type"] in STRONG_TYPES for r in results):
        reason = "claims_flagged"
    elif dist.get("failed", 0) >= DEGRADE_FAILED_COUNT:
        reason = "failed_count_exceeds"
    elif total and high_ratio < DEGRADE_HIGH_RATIO:
        reason = "high_ratio_below_threshold"

    audit.update(
        {
            "total_claims_checked": total,
            "breakdown": breakdown,
            "match_distribution": {
                "high": dist.get("high", 0),
                "medium": dist.get("medium", 0),
                "low": dist.get("low", 0),
                "failed": dist.get("failed", 0),
                "skipped": dist.get("skipped", 0),
            },
            "claims": results,
            "flagged_for_user_review": flagged,
            "confidence_degraded": {
                "is_degraded": reason is not None,
                "reason": reason,
                "high_ratio": round(high_ratio, 3),
                "threshold": DEGRADE_HIGH_RATIO,
                "flagged_count": len(flagged),
                "advice_zh": (
                    "本次抽取的整体可信度偏低：建议核对关键数字，或提供更完整的原文上下文后重跑。"
                    if reason
                    else "整体可信度在可接受范围。"
                ),
            },
        }
    )

    out_text = json.dumps(audit, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(out_text + "\n", encoding="utf-8")
        print(json.dumps({"written": args.out, "flagged": len(flagged)}, ensure_ascii=False))
    else:
        print(out_text)

    return 1 if any(r["hallucination_risk"] == "high" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
