#!/usr/bin/env python3
"""Build privacy-preserving aggregate features from a political-science PDF corpus.

The program deliberately keeps the source PDFs outside the skill package.  It
uses Poppler's ``pdftotext`` and ``pdfinfo`` executables, analyses text in
memory, and writes only measurements—not abstracts, paragraphs, quotations, or
other reconstructable full text.

Outputs under ``--work-dir``:

* ``articles/<id>.json``: one private feature record per successfully parsed PDF
* ``article-features.csv``: a private, flat audit table
* ``errors.json``: private extraction failures, if any
* ``aggregate-public.json``: a title/path-free aggregate suitable for review

The work directory and its subdirectories are forced to mode 0700; output
files are atomically written with mode 0600.  Method tags are conservative
keyword signals for corpus description.  They are not determinations of an
article's actual research design and must not be used as bibliometric labels
without human validation.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Sequence


SCHEMA_VERSION = 1
CLASSIFICATION_NOTE = (
    "Research-method tags are conservative keyword signals, not determinations "
    "of the article's true design. Validate them against the source manually."
)
CJK_RE = re.compile(
    r"[\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
    r"\U00020000-\U0002ebef\U00030000-\U000323af]"
)
TOKEN_RE = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*|\d+(?:\.\d+)?|" + CJK_RE.pattern)
SENTENCE_RE = re.compile(r"[^。！？!?；;\n]{3,}[。！？!?；;]?")
ABSTRACT_RE = re.compile(
    r"(?:^|\n)\s*[【\[]?\s*(?:摘\s*要|内容\s*提\s*要)\s*[】\]]?\s*[:：]?\s*"
    r"(?P<abstract>.*?)"
    r"(?=\n\s*[【\[]?\s*(?:关键词|关键字|Key\s*words?)\s*[】\]]?\s*[:：]?"
    r"|\n\s*[【\[]?\s*(?:中图分类号|作者简介)\s*[】\]]?\s*[:：]?"
    r"|\Z)",
    re.I | re.M | re.S,
)
KEYWORD_LABEL_RE = re.compile(
    r"(?:^|\n)[ \t]*[【\[]?[ \t]*(?:关[ \t]*键[ \t]*(?:词|字)|Key[ \t]*words?)"
    r"[ \t]*[】\]]?[ \t]*[:：]?[ \t]*",
    re.I | re.M,
)
KEYWORD_BOUNDARY_RE = re.compile(
    r"^(?:"
    r"[【\[]?[ \t]*(?:作者简介|基金项目|收稿日期|DOI|摘[ \t]*要|"
    r"Abstract|Citation)[ \t]*[】\]]?[ \t]*[:：]?"
    r"|[*∗※†‡]"
    r"|《?(?:国际政治科学|世界经济与政治|公共行政评论)》?"
    r"|(?:19|20)\d{2}[ \t]*年[ \t]*第?[ \t]*\d+[ \t]*期"
    r"|第[ \t]*\d+[ \t]*卷"
    r"|总第[ \t]*\d+[ \t]*期"
    r")",
    re.I,
)
KEYWORD_INTERLEAVED_METADATA_RE = re.compile(
    r"^[【\[]?[ \t]*(?:中图分类号|文献标识码|文章编号)[ \t]*[】\]]?"
    r"[ \t]*[:：]?[ \t]*(?P<value>.*)$",
    re.I,
)
REFERENCE_RE = re.compile(r"(?m)^\s*(?:参考文献|References)\s*[:：]?\s*$", re.I)
FIRST_HEADING_RE = re.compile(
    r"^(?:[一二三四五六七八九十百]{1,4}[、.．]|第[一二三四五六七八九十百]+[章节])\s*\S.{0,80}$"
)
SECOND_HEADING_RE = re.compile(
    r"^(?:[（(][一二三四五六七八九十百0-9]{1,4}[）)]|"
    r"\d+\.\d+(?:\.\d+)?[、.．]?)\s*\S.{0,80}$"
)
THIRD_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+){2,}[、.．]?|[①②③④⑤⑥⑦⑧⑨⑩])\s*\S.{0,80}$"
)
SPECIAL_HEADING_RE = re.compile(
    r"^(引言|导言|绪论|问题的提出|研究设计|研究方法|结语|余论|结论|结论与展望)"
    r"(?:\s*[:：].*)?$"
)
YEAR_AUTHOR_CITATION_RE = re.compile(
    r"(?:\([A-Za-z\u3400-\u9fff][^()\n]{0,35},?\s*(?:19|20)\d{2}[a-z]?\)|"
    r"\[\s*\d+(?:\s*[-,，]\s*\d+)*\s*\]|"
    r"[①②③④⑤⑥⑦⑧⑨⑩]|参见|详见)"
)

# Patterns intentionally demand design-specific wording rather than isolated
# generic words.  Counts are recorded, but no matching passage is emitted.
METHOD_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "normative_or_conceptual_theory": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"规范(?:分析|研究|理论)",
            r"概念(?:分析|辨析|界定)",
            r"理论(?:建构|推演|分析框架)",
            r"政治哲学(?:分析|研究)",
            r"规范性论证",
        )
    ),
    "case_study": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"(?:案例|个案)研究",
            r"(?:单|多|比较)案例设计",
            r"(?:选取|选择).{0,18}(?:作为|为)(?:典型|关键|研究)?案例",
            r"案例内分析",
        )
    ),
    "process_tracing": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"过程追踪",
            r"process[\s-]?tracing",
            r"因果过程观察",
            r"机制性过程证据",
        )
    ),
    "historical_or_archival": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"历史制度主义",
            r"历史(?:比较|分析)法",
            r"档案(?:材料|资料|研究|文献)",
            r"(?:一手|原始)史料",
            r"历史档案",
        )
    ),
    "comparative_research": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"比较(?:研究|政治|分析|案例|方法)",
            r"跨国比较",
            r"跨地区比较",
            r"最相似(?:系统|案例)设计",
            r"最不相似(?:系统|案例)设计",
        )
    ),
    "survey": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"问卷(?:调查|设计|数据)",
            r"调查问卷",
            r"(?:全国|居民|社会|抽样)调查数据",
            r"survey\s+(?:data|experiment|questionnaire)",
        )
    ),
    "interview": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"(?:深度|半结构|结构式|开放式|专家|精英)访谈",
            r"访谈(?:资料|材料|数据|对象|提纲)",
            r"口述史访谈",
            r"焦点小组",
        )
    ),
    "text_narrative_or_discourse": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"文本分析",
            r"内容分析(?:法)?",
            r"话语分析",
            r"叙事分析",
            r"主题模型",
            r"词频分析",
            r"语料库(?:分析|方法)",
        )
    ),
    "network_analysis": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"社会网络分析",
            r"网络分析(?:法)?",
            r"指数随机图模型",
            r"ERGM",
            r"中心性(?:指标|分析)",
            r"关系网络数据",
        )
    ),
    "econometric_regression": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"(?:多元|线性|逻辑斯蒂|Logit|Probit|面板|分位数|空间)回归",
            r"回归(?:模型|分析|结果)",
            r"双重差分",
            r"断点回归",
            r"工具变量(?:法|模型)?",
            r"固定效应模型",
            r"事件研究法",
        )
    ),
    "experiment": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"(?:实验室|田野|调查|问卷|随机对照)实验",
            r"实验(?:设计|组|处理组|控制组)",
            r"随机(?:分配|指派)",
            r"conjoint\s+experiment",
            r"survey\s+experiment",
        )
    ),
    "mixed_methods": tuple(
        re.compile(pattern, re.I)
        for pattern in (
            r"混合研究方法",
            r"混合方法(?:研究|设计)?",
            r"定量与定性(?:相结合|结合)",
            r"多方法(?:研究|设计|验证)",
            r"方法三角互证",
        )
    ),
}

CONNECTOR_GROUPS: dict[str, tuple[str, ...]] = {
    "contrast": ("然而", "但是", "但", "不过", "相反", "与此不同"),
    "concession": ("诚然", "固然", "尽管", "即便", "毋庸讳言"),
    "causal": ("因此", "因而", "由此", "故而", "正因如此", "其原因在于"),
    "conditional": ("如果", "若", "只有", "除非", "在此条件下", "取决于"),
    "sequence": ("首先", "其次", "再次", "最后", "其一", "其二", "一方面", "另一方面"),
    "reformulation": ("换言之", "也就是说", "具体而言", "简言之", "概言之"),
    "inference_or_summary": ("可见", "这意味着", "据此", "综上", "总而言之", "由此可知"),
    "evidence_introduction": ("根据", "数据显示", "结果表明", "研究发现", "案例显示", "史料表明"),
    "boundary_or_qualification": ("可能", "或许", "未必", "一定程度上", "原则上", "通常而言"),
}
SELF_REFERENCE = ("本文", "本研究", "笔者", "我们", "作者")
ARGUMENT_SIGNAL_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "research_question": tuple(
        re.compile(pattern)
        for pattern in (
            r"研究问题",
            r"本文(?:试图|旨在|意在)(?:回答|解释|探讨)",
            r"(?:为何|何以|如何).{0,30}[？?]",
            r"需要回答的问题",
        )
    ),
    "mechanism": tuple(
        re.compile(pattern)
        for pattern in (
            r"因果机制",
            r"作用机制",
            r"影响机制",
            r"传导机制",
            r"机制(?:在于|是指|表现为)",
            r"通过.{0,24}(?:进而|从而|影响|导致)",
        )
    ),
    "evidence": tuple(
        re.compile(pattern)
        for pattern in (
            r"数据(?:显示|表明)",
            r"(?:回归|实验|调查)结果(?:显示|表明)",
            r"研究发现",
            r"(?:访谈|档案|史料|案例)(?:材料|资料|证据)?(?:显示|表明|发现)",
            r"证据(?:显示|表明|支持)",
        )
    ),
    "boundary": tuple(
        re.compile(pattern)
        for pattern in (
            r"(?:本文|本研究)的(?:不足|局限)",
            r"受限于",
            r"适用范围",
            r"边界条件",
            r"不能(?:据此|由此)推论",
            r"仍需(?:进一步|后续)",
            r"仅适用于",
        )
    ),
}
SEMANTIC_HEADING_PATTERNS: dict[str, re.Pattern[str]] = {
    "introduction": re.compile(r"引言|导言|绪论"),
    "problem_or_question": re.compile(r"问题|研究疑问"),
    "literature_or_theory": re.compile(r"文献|理论|分析框架|研究述评"),
    "design_or_method": re.compile(r"研究设计|研究方法|数据与方法|案例选择"),
    "analysis_or_findings": re.compile(r"分析|发现|结果|检验"),
    "discussion": re.compile(r"讨论|反思|解释"),
    "conclusion_or_boundary": re.compile(r"结语|结论|余论|局限|展望"),
}
PRIVATE_CSV_FIELDS = (
    "article_id",
    "journal_code",
    "discipline",
    "title",
    "source_file",
    "pdf_sha256",
    "page_count",
    "text_char_count",
    "text_quality",
    "title_char_count",
    "abstract_present",
    "abstract_char_count",
    "keyword_count",
    "heading_count",
    "sentence_count",
    "mean_sentence_chars",
    "citation_signal_count",
    "method_tags",
    "research_question_signal_count",
    "mechanism_signal_count",
    "evidence_signal_count",
    "boundary_signal_count",
)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Extract privacy-preserving political-science corpus features from PDFs. "
            "Requires pdftotext and pdfinfo."
        )
    )
    parser.add_argument(
        "--pdf-dir",
        type=Path,
        help="Corpus root searched recursively for PDF files.",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        help="Private output directory (created/chmod 0700).",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        help=(
            "Optional manifest.json with records containing journalCode, discipline, "
            "status, title, filePath, bytes, sha256, and pageCount. With a manifest, "
            "unlisted PDFs are excluded unless --include-unlisted is explicit."
        ),
    )
    parser.add_argument(
        "--discipline",
        default="political-science",
        help="Manifest discipline to select (default: political-science).",
    )
    parser.add_argument(
        "--expected-count",
        type=positive_int,
        help="Expected number of selected manifest records (for this update: 30).",
    )
    parser.add_argument(
        "--include-unlisted",
        action="store_true",
        help="Explicitly include PDFs not represented anywhere in the manifest.",
    )
    parser.add_argument(
        "--timeout",
        type=positive_int,
        default=180,
        help="Per-command timeout in seconds (default: 180).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return non-zero for any selection, integrity, or analysis diagnostic.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in text-feature tests without reading any PDFs.",
    )
    args = parser.parse_args(argv)
    if not args.self_test and (args.pdf_dir is None or args.work_dir is None):
        parser.error("--pdf-dir and --work-dir are required unless --self-test is used")
    args.discipline = str(args.discipline).strip()
    if not args.discipline or len(args.discipline) > 100:
        parser.error("--discipline must contain 1-100 non-whitespace characters")
    return args


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def normalize_text(text: str) -> str:
    """Normalize layout artifacts while retaining sentence and line boundaries."""

    text = unicodedata.normalize("NFKC", text).replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    text = re.sub(r"[\t\u00a0\u3000]+", " ", text)
    text = re.sub(r"(?<=[\u3400-\u9fff]) +(?=[\u3400-\u9fff])", "", text)
    text = re.sub(r"[ ]{2,}", " ", text)
    text = re.sub(r"\n[ ]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def count_chars(text: str) -> int:
    return sum(1 for character in text if not character.isspace())


def sentence_lengths(text: str) -> list[int]:
    lengths: list[int] = []
    for match in SENTENCE_RE.finditer(text):
        length = count_chars(match.group(0).strip("。！？!?；; \n"))
        if length >= 3:
            lengths.append(length)
    return lengths


def percentile(values: Sequence[int], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 2)


def describe_lengths(values: Sequence[int]) -> dict[str, int | float]:
    return {
        "count": len(values),
        "mean": round(statistics.fmean(values), 2) if values else 0.0,
        "median": round(statistics.median(values), 2) if values else 0.0,
        "p90": percentile(values, 0.9),
        "max": max(values) if values else 0,
    }


def extract_abstract(text: str) -> str:
    match = ABSTRACT_RE.search(text[: min(len(text), 20000)])
    if not match:
        return ""
    # A hard analytical cap protects against malformed PDFs and prevents an
    # accidental abstract-to-body regex overrun.  The text itself is never saved.
    return match.group("abstract").strip()[:3000]


def extract_keywords(text: str) -> list[str]:
    window = text[: min(len(text), 20000)]
    match = KEYWORD_LABEL_RE.search(window)
    if not match:
        return []

    # PDF reading order often puts the first keyword on the label line and the
    # remaining keywords on separate lines.  Read a tightly bounded front-matter
    # block instead of treating the first physical line as the complete field.
    # The guards below deliberately prefer an undercount to absorbing author
    # notes, journal furniture, or the opening paragraph.
    keyword_lines: list[str] = []
    nonempty_seen = 0
    total_chars = 0
    skip_metadata_value = False
    for raw_line in window[match.end() :].splitlines()[:24]:
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line:
            continue
        nonempty_seen += 1
        if nonempty_seen > 14:
            break
        if skip_metadata_value:
            skip_metadata_value = False
            continue
        metadata_match = KEYWORD_INTERLEAVED_METADATA_RE.match(line)
        if metadata_match:
            # In multi-column PDFs these fields can be interleaved between the
            # first keyword and the rest.  Ignore the field without terminating
            # the keyword block; if its value was pushed to the next line, skip
            # that one physical line as well.
            skip_metadata_value = not metadata_match.group("value").strip()
            continue
        if (
            KEYWORD_BOUNDARY_RE.match(line)
            or FIRST_HEADING_RE.match(line)
            or SPECIAL_HEADING_RE.match(line)
        ):
            break
        line_chars = count_chars(line)
        if (
            line_chars > 100
            or re.search(r"[。！？!?]", line)
            or re.match(r"^(?:作者|本文作者|通讯作者|责任编辑|电子邮箱|E-?mail)\b", line)
        ):
            break
        if re.fullmatch(r"(?:[-—–·•]|\d){1,12}", line):
            continue
        if total_chars + line_chars > 360:
            break
        keyword_lines.append(line)
        total_chars += line_chars

    raw_items = re.split(r"[;；,，、|/]\s*|\n+", "\n".join(keyword_lines))
    keywords: list[str] = []
    seen: set[str] = set()
    for raw_item in raw_items:
        item = raw_item.strip(" \t.。;；,，、|/“”‘’\"'")
        normalized = re.sub(r"\s+", " ", item)
        if not 1 <= count_chars(normalized) <= 40 or normalized in seen:
            continue
        keywords.append(normalized)
        seen.add(normalized)
        if len(keywords) >= 20:
            break
    return keywords


def body_without_references(text: str) -> str:
    matches = list(REFERENCE_RE.finditer(text))
    threshold = int(len(text) * 0.45)
    for match in matches:
        if match.start() >= threshold:
            return text[: match.start()].rstrip()
    return text


def count_literal_groups(text: str, groups: dict[str, tuple[str, ...]]) -> dict[str, int]:
    return {
        group: sum(text.count(marker) for marker in markers)
        for group, markers in groups.items()
    }


def pattern_counts(
    text: str, groups: dict[str, tuple[re.Pattern[str], ...]]
) -> dict[str, int]:
    return {
        group: sum(len(pattern.findall(text)) for pattern in patterns)
        for group, patterns in groups.items()
    }


def heading_features(text: str) -> dict[str, Any]:
    levels: Counter[str] = Counter()
    semantic: Counter[str] = Counter()
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not 2 <= count_chars(line) <= 90:
            continue
        level = ""
        if SPECIAL_HEADING_RE.match(line) or FIRST_HEADING_RE.match(line):
            level = "level_1"
        elif SECOND_HEADING_RE.match(line):
            level = "level_2"
        elif THIRD_HEADING_RE.match(line):
            level = "level_3"
        if not level:
            continue
        levels[level] += 1
        for label, pattern in SEMANTIC_HEADING_PATTERNS.items():
            if pattern.search(line):
                semantic[label] += 1
    total = sum(levels.values())
    return {
        "total": total,
        "by_level": {key: levels.get(key, 0) for key in ("level_1", "level_2", "level_3")},
        "semantic_heading_counts": {
            key: semantic.get(key, 0) for key in SEMANTIC_HEADING_PATTERNS
        },
        "max_detected_depth": max(
            (int(key[-1]) for key, value in levels.items() if value), default=0
        ),
    }


def title_features(title: str) -> dict[str, Any]:
    compact = re.sub(r"\s+", "", title)
    return {
        "char_count": len(compact),
        "han_char_count": len(CJK_RE.findall(compact)),
        "has_question_mark": bool(re.search(r"[？?]", compact)),
        "has_colon": bool(re.search(r"[：:]", compact)),
        "has_dash_subtitle": "——" in compact or "—" in compact,
        "starts_with_question": bool(re.match(r"^(为何|何以|如何|是否)", compact)),
        "ends_with_research": bool(re.search(r"(研究|分析|解释|比较|考察)$", compact)),
    }


def keyword_features(keywords: Sequence[str]) -> dict[str, Any]:
    lengths = [count_chars(keyword) for keyword in keywords]
    return {
        "present": bool(keywords),
        "count": len(keywords),
        "mean_char_count": round(statistics.fmean(lengths), 2) if lengths else 0.0,
        "max_char_count": max(lengths) if lengths else 0,
    }


def text_quality(char_count: int, pages: int | None) -> str:
    if char_count < 300:
        return "very_low"
    if char_count < 1500:
        return "low"
    if pages and pages > 0 and char_count / pages < 300:
        return "low_per_page"
    return "usable"


def compute_features(text: str, title: str, page_count: int | None) -> dict[str, Any]:
    text = normalize_text(text)
    body = body_without_references(text)
    abstract = extract_abstract(text)
    keywords = extract_keywords(text)
    body_chars = count_chars(body)
    sentences = sentence_lengths(body)
    abstract_sentences = sentence_lengths(abstract)
    connectors = count_literal_groups(body, CONNECTOR_GROUPS)
    self_reference = {marker: body.count(marker) for marker in SELF_REFERENCE}
    method_counts = pattern_counts(body, METHOD_PATTERNS)
    argument_counts = pattern_counts(body, ARGUMENT_SIGNAL_PATTERNS)
    method_tags = sorted(label for label, count in method_counts.items() if count > 0)

    return {
        "text": {
            "char_count": body_chars,
            "han_char_count": len(CJK_RE.findall(body)),
            "token_count_approx": len(TOKEN_RE.findall(body)),
            "quality": text_quality(body_chars, page_count),
        },
        "title_statistics": title_features(title),
        "abstract_statistics": {
            "present": bool(abstract),
            "char_count": count_chars(abstract),
            "sentence_lengths": describe_lengths(abstract_sentences),
            "research_question_signal_count": pattern_counts(
                abstract, {"signal": ARGUMENT_SIGNAL_PATTERNS["research_question"]}
            )["signal"],
            "mechanism_signal_count": pattern_counts(
                abstract, {"signal": ARGUMENT_SIGNAL_PATTERNS["mechanism"]}
            )["signal"],
            "evidence_signal_count": pattern_counts(
                abstract, {"signal": ARGUMENT_SIGNAL_PATTERNS["evidence"]}
            )["signal"],
            "boundary_signal_count": pattern_counts(
                abstract, {"signal": ARGUMENT_SIGNAL_PATTERNS["boundary"]}
            )["signal"],
        },
        "keyword_statistics": keyword_features(keywords),
        "section_structure": heading_features(body),
        "sentence_lengths": describe_lengths(sentences),
        "connectors": {
            "counts": connectors,
            "per_10000_chars": {
                key: round(value * 10000 / body_chars, 3) if body_chars else 0.0
                for key, value in connectors.items()
            },
        },
        "self_reference": {
            "counts": self_reference,
            "total": sum(self_reference.values()),
            "per_10000_chars": (
                round(sum(self_reference.values()) * 10000 / body_chars, 3)
                if body_chars
                else 0.0
            ),
        },
        "argument_chain_signals": {
            "counts": argument_counts,
            "present": {key: value > 0 for key, value in argument_counts.items()},
        },
        "citation_signal_count": len(YEAR_AUTHOR_CITATION_RE.findall(body)),
        "method_signals": {
            "tags": method_tags,
            "counts": method_counts,
            "classification_note": CLASSIFICATION_NOTE,
        },
    }


def require_program(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise RuntimeError(f"required executable not found on PATH: {name}")
    return path


def run_checked(command: Sequence[str], timeout: int) -> str:
    result = subprocess.run(
        command,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
    )
    if result.returncode != 0:
        # Do not include possibly text-bearing stdout.  Poppler stderr normally
        # contains only diagnostics; cap and collapse it for safe logs.
        diagnostic = result.stderr.decode("utf-8", errors="replace")
        diagnostic = re.sub(r"\s+", " ", diagnostic).strip()[:400]
        raise RuntimeError(
            f"{Path(command[0]).name} failed with exit {result.returncode}: {diagnostic}"
        )
    return result.stdout.decode("utf-8", errors="replace")


def pdf_page_count(pdfinfo: str, path: Path, timeout: int) -> int | None:
    output = run_checked([pdfinfo, str(path)], timeout)
    match = re.search(r"(?mi)^Pages:\s*(\d+)\s*$", output)
    return int(match.group(1)) if match else None


def extract_pdf_text(pdftotext: str, path: Path, timeout: int) -> str:
    return run_checked(
        [pdftotext, "-enc", "UTF-8", "-nopgbrk", str(path), "-"], timeout
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_private_directory(path: Path) -> Path:
    if path.is_symlink():
        raise ValueError(f"private output directory must not be a symlink: {path}")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not path.is_dir():
        raise ValueError(f"not a directory: {path}")
    os.chmod(path, 0o700)
    return path.resolve()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    ensure_private_directory(path.parent)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        temporary.unlink(missing_ok=True)
        raise


def write_json(path: Path, value: Any) -> None:
    payload = json.dumps(
        value, ensure_ascii=False, indent=2, sort_keys=True
    ).encode("utf-8")
    atomic_write_bytes(path, payload + b"\n")


def write_csv(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=PRIVATE_CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    atomic_write_bytes(path, buffer.getvalue().encode("utf-8"))


def load_manifest(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return []
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict) and isinstance(payload.get("records"), list):
        records = payload["records"]
    else:
        raise ValueError("manifest must be a JSON list or an object with a records list")
    return [record for record in records if isinstance(record, dict)]


def path_is_within(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def resolve_manifest_pdf(
    raw_path: Any,
    root: Path,
    manifest_parent: Path,
    basename_index: dict[str, list[Path]],
) -> Path | None:
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    supplied = Path(raw_path)
    candidates = (
        [supplied]
        if supplied.is_absolute()
        else [manifest_parent / supplied, root / supplied]
    )
    for candidate in candidates:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if (
            resolved.is_file()
            and resolved.suffix.lower() == ".pdf"
            and path_is_within(root, resolved)
        ):
            return resolved
    matches = basename_index.get(supplied.name.casefold(), [])
    return matches[0] if len(matches) == 1 else None


def discover_sources(
    root: Path,
    manifest_path: Path | None,
    discipline: str,
    include_unlisted: bool,
    expected_count: int | None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    discovered: set[Path] = set()
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() != ".pdf":
            continue
        resolved = path.resolve()
        if path_is_within(root, resolved):
            discovered.add(resolved)
    all_pdfs = sorted(discovered, key=lambda path: str(path).casefold())
    basename_index: dict[str, list[Path]] = {}
    for path in all_pdfs:
        basename_index.setdefault(path.name.casefold(), []).append(path)

    records = load_manifest(manifest_path)
    manifest_parent = manifest_path.resolve().parent if manifest_path else root
    sources: list[dict[str, Any]] = []
    diagnostics: list[dict[str, str]] = []
    claimed: set[Path] = set()
    represented: set[Path] = set()
    path_keys = ("filePath", "file_path", "pdfPath", "localPath", "local_path")
    resolved_by_index: dict[int, Path] = {}
    for index, record in enumerate(records):
        raw_path = next((record.get(key) for key in path_keys if record.get(key)), "")
        path = resolve_manifest_pdf(raw_path, root, manifest_parent, basename_index)
        if path is not None:
            represented.add(path)
            resolved_by_index[index] = path

    selected = [
        (index, record)
        for index, record in enumerate(records)
        if str(record.get("discipline") or "").strip() == discipline
    ]
    if manifest_path and expected_count is not None and len(selected) != expected_count:
        diagnostics.append(
            {
                "stage": "manifest_selection",
                "record": "all",
                "error": (
                    f"selected {len(selected)} records for discipline={discipline}; "
                    f"expected {expected_count}"
                ),
            }
        )
    if manifest_path and not selected:
        diagnostics.append(
            {
                "stage": "manifest_selection",
                "record": "all",
                "error": f"no records selected for discipline={discipline}",
            }
        )

    seen_article_ids: set[str] = set()
    for index, record in selected:
        status = str(record.get("status") or "").strip()
        if status != "downloaded":
            diagnostics.append(
                {
                    "stage": "manifest_status",
                    "record": str(index + 1),
                    "error": f"status must be downloaded, found {status or 'missing'}",
                }
            )
            continue
        path = resolved_by_index.get(index)
        if path is None:
            diagnostics.append(
                {
                    "stage": "manifest_resolution",
                    "record": str(index + 1),
                    "error": "PDF path missing, outside --pdf-dir, or ambiguous by basename",
                }
            )
            continue
        article_id = str(record.get("articleId") or record.get("article_id") or "").strip()
        if article_id:
            if article_id in seen_article_ids:
                diagnostics.append(
                    {
                        "stage": "manifest_duplicate",
                        "record": str(index + 1),
                        "error": "duplicate article identifier",
                    }
                )
                continue
            seen_article_ids.add(article_id)
        if path in claimed:
            diagnostics.append(
                {
                    "stage": "manifest_duplicate",
                    "record": str(index + 1),
                    "error": "multiple selected records resolve to the same PDF",
                }
            )
            continue

        expected_bytes = record.get("bytes")
        expected_pages = record.get("pageCount", record.get("page_count"))
        expected_sha256 = str(record.get("sha256") or "").strip().lower()
        integrity_errors: list[str] = []
        if (
            not isinstance(expected_bytes, int)
            or isinstance(expected_bytes, bool)
            or expected_bytes <= 0
        ):
            integrity_errors.append("bytes must be a positive integer")
        if (
            not isinstance(expected_pages, int)
            or isinstance(expected_pages, bool)
            or expected_pages <= 0
        ):
            integrity_errors.append("pageCount must be a positive integer")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            integrity_errors.append("sha256 must be a 64-character lowercase hex digest")
        if integrity_errors:
            diagnostics.append(
                {
                    "stage": "manifest_integrity",
                    "record": str(index + 1),
                    "error": "; ".join(integrity_errors),
                }
            )
            continue

        claimed.add(path)
        sources.append(
            {
                "path": path,
                "journal_code": str(
                    record.get("journalCode") or record.get("journal_code") or "unknown"
                ).strip()
                or "unknown",
                "discipline": str(record.get("discipline") or "unknown").strip()
                or "unknown",
                "title": str(record.get("title") or path.stem).strip() or path.stem,
                "title_source": "manifest" if record.get("title") else "filename",
                "expected_bytes": expected_bytes,
                "expected_page_count": expected_pages,
                "expected_sha256": expected_sha256,
            }
        )

    accept_unlisted = manifest_path is None or include_unlisted
    unlisted = [path for path in all_pdfs if path not in represented]
    if manifest_path and unlisted and not include_unlisted:
        for position, path in enumerate(unlisted, start=1):
            diagnostics.append(
                {
                    "stage": "unlisted_pdf",
                    "record": str(position),
                    "error": f"unlisted PDF excluded: {safe_metadata(path.name)}",
                }
            )
    if accept_unlisted:
        for path in unlisted if manifest_path else all_pdfs:
            if path in claimed:
                continue
            sources.append(
                {
                    "path": path,
                    "journal_code": "unknown",
                    "discipline": discipline,
                    "title": path.stem,
                    "title_source": "filename",
                    "expected_bytes": None,
                    "expected_page_count": None,
                    "expected_sha256": "",
                }
            )
    if expected_count is not None and len(sources) != expected_count:
        diagnostics.append(
            {
                "stage": "source_count",
                "record": "all",
                "error": (
                    f"{len(sources)} verified source PDFs selected; "
                    f"expected {expected_count}"
                ),
            }
        )
    return sources, diagnostics


def safe_metadata(value: str, fallback: str = "unknown", limit: int = 300) -> str:
    value = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:limit] or fallback


def verify_pdf_envelope(source: dict[str, Any], path: Path) -> str:
    with path.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise RuntimeError("file does not begin with %PDF-")
    actual_bytes = path.stat().st_size
    expected_bytes = source.get("expected_bytes")
    if expected_bytes is not None and actual_bytes != expected_bytes:
        raise RuntimeError(
            f"manifest bytes mismatch: expected {expected_bytes}, found {actual_bytes}"
        )
    digest = sha256_file(path)
    expected_digest = str(source.get("expected_sha256") or "")
    if expected_digest and digest != expected_digest:
        raise RuntimeError("manifest SHA-256 mismatch")
    return digest


def verify_expected_page_count(source: dict[str, Any], page_count: int | None) -> None:
    expected_page_count = source.get("expected_page_count")
    if expected_page_count is not None and page_count != expected_page_count:
        raise RuntimeError(
            "manifest pageCount mismatch: "
            f"expected {expected_page_count}, found {page_count}"
        )


def title_qa_status(title: str, text: str, title_source: str) -> str:
    if title_source != "manifest":
        return "not_applicable_filename_title"
    normalized_title = re.sub(r"[^0-9A-Za-z\u3400-\u9fff]+", "", title).casefold()
    normalized_opening = re.sub(
        r"[^0-9A-Za-z\u3400-\u9fff]+", "", text[:12_000]
    ).casefold()
    if len(normalized_title) >= 4 and normalized_title in normalized_opening:
        return "matched_opening_text"
    return "manual_review_required"


def analyse_source(
    source: dict[str, Any],
    root: Path,
    pdftotext: str,
    pdfinfo: str,
    timeout: int,
) -> dict[str, Any]:
    path: Path = source["path"]
    digest = verify_pdf_envelope(source, path)
    page_count = pdf_page_count(pdfinfo, path, timeout)
    verify_expected_page_count(source, page_count)
    text = extract_pdf_text(pdftotext, path, timeout)
    article_id = digest[:20]
    title = safe_metadata(str(source["title"]), path.stem)
    metadata = {
        "article_id": article_id,
        "journal_code": safe_metadata(str(source["journal_code"])),
        "discipline": safe_metadata(str(source["discipline"])),
        "title": title,
        "title_source": source["title_source"],
        "title_qa_status": title_qa_status(title, text, source["title_source"]),
        "source_file": safe_metadata(path.name),
        "source_relative_path_sha256": hashlib.sha256(
            str(path.relative_to(root)).encode("utf-8")
        ).hexdigest(),
        "pdf_sha256": digest,
        "page_count": page_count,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "privacy": {
            "contains_full_text": False,
            "contains_abstract_or_excerpt": False,
            "access": "private_article_features",
        },
        "metadata": metadata,
        "features": compute_features(text, title, page_count),
    }


def private_csv_row(record: dict[str, Any]) -> dict[str, Any]:
    metadata = record["metadata"]
    features = record["features"]
    abstract = features["abstract_statistics"]
    arguments = features["argument_chain_signals"]["counts"]
    return {
        "article_id": metadata["article_id"],
        "journal_code": metadata["journal_code"],
        "discipline": metadata["discipline"],
        "title": metadata["title"],
        "source_file": metadata["source_file"],
        "pdf_sha256": metadata["pdf_sha256"],
        "page_count": metadata["page_count"] or "",
        "text_char_count": features["text"]["char_count"],
        "text_quality": features["text"]["quality"],
        "title_char_count": features["title_statistics"]["char_count"],
        "abstract_present": int(abstract["present"]),
        "abstract_char_count": abstract["char_count"],
        "keyword_count": features["keyword_statistics"]["count"],
        "heading_count": features["section_structure"]["total"],
        "sentence_count": features["sentence_lengths"]["count"],
        "mean_sentence_chars": features["sentence_lengths"]["mean"],
        "citation_signal_count": features["citation_signal_count"],
        "method_tags": "|".join(features["method_signals"]["tags"]),
        "research_question_signal_count": arguments["research_question"],
        "mechanism_signal_count": arguments["mechanism"],
        "evidence_signal_count": arguments["evidence"],
        "boundary_signal_count": arguments["boundary"],
    }


def mean(values: Iterable[float | int]) -> float:
    collected = list(values)
    return round(statistics.fmean(collected), 3) if collected else 0.0


def aggregate_group(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    method_articles: Counter[str] = Counter()
    method_hits: Counter[str] = Counter()
    connector_hits: Counter[str] = Counter()
    argument_articles: Counter[str] = Counter()
    argument_hits: Counter[str] = Counter()
    semantic_headings: Counter[str] = Counter()
    quality: Counter[str] = Counter()
    total_chars = 0
    total_self_reference = 0
    for record in records:
        features = record["features"]
        total_chars += features["text"]["char_count"]
        quality[features["text"]["quality"]] += 1
        for label, count in features["method_signals"]["counts"].items():
            method_hits[label] += count
            if count:
                method_articles[label] += 1
        for label, count in features["connectors"]["counts"].items():
            connector_hits[label] += count
        total_self_reference += features["self_reference"]["total"]
        for label, count in features["argument_chain_signals"]["counts"].items():
            argument_hits[label] += count
            if count:
                argument_articles[label] += 1
        semantic_headings.update(
            features["section_structure"]["semantic_heading_counts"]
        )

    count = len(records)
    return {
        "article_count": count,
        "extraction_quality_articles": dict(sorted(quality.items())),
        "metadata_completeness": {
            "abstract_present_articles": sum(
                record["features"]["abstract_statistics"]["present"] for record in records
            ),
            "keywords_present_articles": sum(
                record["features"]["keyword_statistics"]["present"] for record in records
            ),
        },
        "title_statistics": {
            "mean_char_count": mean(
                record["features"]["title_statistics"]["char_count"] for record in records
            ),
            "question_title_articles": sum(
                record["features"]["title_statistics"]["has_question_mark"]
                for record in records
            ),
            "subtitle_articles": sum(
                record["features"]["title_statistics"]["has_dash_subtitle"]
                for record in records
            ),
        },
        "abstract_statistics": {
            "mean_char_count": mean(
                record["features"]["abstract_statistics"]["char_count"] for record in records
            ),
            "mean_sentence_chars": mean(
                record["features"]["abstract_statistics"]["sentence_lengths"]["mean"]
                for record in records
                if record["features"]["abstract_statistics"]["present"]
            ),
        },
        "keyword_statistics": {
            "mean_keyword_count": mean(
                record["features"]["keyword_statistics"]["count"] for record in records
            ),
        },
        "section_structure": {
            "mean_heading_count": mean(
                record["features"]["section_structure"]["total"] for record in records
            ),
            "mean_max_detected_depth": mean(
                record["features"]["section_structure"]["max_detected_depth"]
                for record in records
            ),
            "semantic_heading_totals": {
                key: semantic_headings.get(key, 0) for key in SEMANTIC_HEADING_PATTERNS
            },
        },
        "sentence_statistics": {
            "mean_article_sentence_length": mean(
                record["features"]["sentence_lengths"]["mean"] for record in records
            ),
            "mean_article_p90_sentence_length": mean(
                record["features"]["sentence_lengths"]["p90"] for record in records
            ),
        },
        "connector_totals": {
            "counts": {key: connector_hits.get(key, 0) for key in CONNECTOR_GROUPS},
            "per_10000_chars": {
                key: (
                    round(connector_hits.get(key, 0) * 10000 / total_chars, 3)
                    if total_chars
                    else 0.0
                )
                for key in CONNECTOR_GROUPS
            },
        },
        "self_reference": {
            "total": total_self_reference,
            "per_10000_chars": (
                round(total_self_reference * 10000 / total_chars, 3)
                if total_chars
                else 0.0
            ),
        },
        "argument_chain_signals": {
            label: {
                "articles": argument_articles.get(label, 0),
                "hits": argument_hits.get(label, 0),
            }
            for label in ARGUMENT_SIGNAL_PATTERNS
        },
        "method_signals": {
            label: {
                "articles": method_articles.get(label, 0),
                "hits": method_hits.get(label, 0),
            }
            for label in METHOD_PATTERNS
        },
        "citation_signal_total": sum(
            record["features"]["citation_signal_count"] for record in records
        ),
    }


def public_aggregate(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    by_journal: dict[str, list[dict[str, Any]]] = {}
    by_discipline: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        metadata = record["metadata"]
        by_journal.setdefault(metadata["journal_code"], []).append(record)
        by_discipline.setdefault(metadata["discipline"], []).append(record)
    return {
        "schema_version": SCHEMA_VERSION,
        "artifact": "public_aggregate_only",
        "privacy": {
            "contains_titles": False,
            "contains_file_paths": False,
            "contains_article_ids": False,
            "contains_full_text_abstracts_keywords_or_excerpts": False,
        },
        "interpretation": {
            "method_classification": CLASSIFICATION_NOTE,
            "feature_scope": (
                "Counts and rates describe extraction-visible signals in this corpus; "
                "they do not establish quality, causality, or journal-wide prevalence."
            ),
        },
        "overall": aggregate_group(records),
        "by_journal_code": {
            key: aggregate_group(value) for key, value in sorted(by_journal.items())
        },
        "by_discipline": {
            key: aggregate_group(value) for key, value in sorted(by_discipline.items())
        },
    }


def run_self_test() -> None:
    with tempfile.TemporaryDirectory(prefix="political-corpus-self-test-") as temporary:
        corpus_root = Path(temporary).resolve()
        law_pdf = corpus_root / "law.pdf"
        political_pdf = corpus_root / "political.pdf"
        pending_pdf = corpus_root / "pending.pdf"
        unlisted_pdf = corpus_root / "unlisted.pdf"
        for path, marker in (
            (law_pdf, b"law"),
            (political_pdf, b"political"),
            (pending_pdf, b"pending"),
            (unlisted_pdf, b"unlisted"),
        ):
            path.write_bytes(b"%PDF-1.4\n" + marker)

        def manifest_record(
            path: Path, discipline: str, status: str, article_id: str
        ) -> dict[str, Any]:
            return {
                "articleId": article_id,
                "discipline": discipline,
                "status": status,
                "filePath": str(path),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "pageCount": 1,
                "title": f"title-{article_id}",
                "journalCode": "TEST",
            }

        manifest_path = corpus_root / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "records": [
                        manifest_record(law_pdf, "law", "downloaded", "LAW1"),
                        manifest_record(
                            political_pdf,
                            "political-science",
                            "downloaded",
                            "POL1",
                        ),
                        manifest_record(
                            pending_pdf,
                            "political-science",
                            "pending",
                            "POL2",
                        ),
                    ]
                }
            ),
            encoding="utf-8",
        )
        selected, diagnostics = discover_sources(
            corpus_root,
            manifest_path,
            discipline="political-science",
            include_unlisted=False,
            expected_count=2,
        )
        assert [source["path"] for source in selected] == [political_pdf.resolve()]
        assert all(source["discipline"] == "political-science" for source in selected)
        assert any(item["stage"] == "manifest_status" for item in diagnostics)
        assert any(item["stage"] == "unlisted_pdf" for item in diagnostics)
        assert not any(
            item["stage"] == "manifest_status" and item["record"] == "1"
            for item in diagnostics
        )

        with_unlisted, _ = discover_sources(
            corpus_root,
            manifest_path,
            discipline="political-science",
            include_unlisted=True,
            expected_count=None,
        )
        assert {source["path"] for source in with_unlisted} == {
            political_pdf.resolve(),
            unlisted_pdf.resolve(),
        }

        _, count_diagnostics = discover_sources(
            corpus_root,
            manifest_path,
            discipline="political-science",
            include_unlisted=False,
            expected_count=3,
        )
        assert any(
            item["stage"] == "manifest_selection" for item in count_diagnostics
        )

        good_source = selected[0]
        verify_pdf_envelope(good_source, political_pdf)
        verify_expected_page_count(good_source, 1)
        for key, bad_value in (
            ("expected_bytes", political_pdf.stat().st_size + 1),
            ("expected_sha256", "0" * 64),
        ):
            altered = {**good_source, key: bad_value}
            try:
                verify_pdf_envelope(altered, political_pdf)
            except RuntimeError:
                pass
            else:
                raise AssertionError(f"{key} mismatch must be rejected")
        try:
            verify_expected_page_count(good_source, 2)
        except RuntimeError:
            pass
        else:
            raise AssertionError("pageCount mismatch must be rejected")

    sample = """
政治参与何以影响政策响应？
【 内容提要】本文试图回答制度环境如何影响政治参与。基于比较案例研究与过程追踪，
访谈资料和档案材料表明，该机制通过组织动员进而影响政策响应。研究仍存在局限。
【 关键词】政治参与；比较案例；过程追踪
一、问题的提出
本文采用比较案例研究和过程追踪，并开展半结构访谈。首先界定概念，
其次追踪因果机制。数据显示制度差异导致不同结果。
二、研究设计
本文还使用面板回归模型进行稳健性检验。
三、结论与展望
受限于案例范围，结论不能据此推论至所有国家。
参考文献
[1] Example.
"""
    features = compute_features(sample, "政治参与何以影响政策响应？", 12)
    sample_abstract = extract_abstract(normalize_text(sample))
    tags = set(features["method_signals"]["tags"])
    assert {"case_study", "process_tracing", "interview", "econometric_regression"} <= tags
    assert features["abstract_statistics"]["present"]
    assert count_chars(sample_abstract) > 60 and "研究仍存在局限" in sample_abstract
    assert features["keyword_statistics"]["count"] == 3
    assert features["argument_chain_signals"]["present"]["research_question"]
    assert features["argument_chain_signals"]["present"]["mechanism"]
    assert features["argument_chain_signals"]["present"]["evidence"]
    assert features["argument_chain_signals"]["present"]["boundary"]

    assert extract_keywords(
        normalize_text("【关键词】政治参与；比较案例；过程追踪\n一、问题的提出")
    ) == ["政治参与", "比较案例", "过程追踪"]
    assert extract_keywords(
        normalize_text(
            "【关键词】 “赛马机制”\n基层治理\n政策执行\n【中图分类号】D63"
        )
    ) == ["赛马机制", "基层治理", "政策执行"]
    assert extract_keywords(
        normalize_text(
            "【关键词】 “赛马机制”\n【中图分类号】D63\n竞争性激励\n"
            "科层组织\n压力型体制\n【文献标识码】A\n【文章编号】1234-5678\n"
            "一、问题的提出"
        )
    ) == ["赛马机制", "竞争性激励", "科层组织", "压力型体制"]
    assert extract_keywords(
        normalize_text(
            "【关键词】政策执行\n【中图分类号】\nD63\n组织机制\n"
            "【文献标识码】\nA\n二、研究设计"
        )
    ) == ["政策执行", "组织机制"]
    assert extract_keywords(
        normalize_text(
            "【关键词】\n\n政党竞争；政治代表\n制度变迁\n【作者简介】某某，教授"
        )
    ) == ["政党竞争", "政治代表", "制度变迁"]
    assert extract_keywords(
        normalize_text(
            "【关键词】国际信任度\n信号传递\n联盟政治\n"
            "* 本文作者感谢匿名评审人的意见。"
        )
    ) == ["国际信任度", "信号传递", "联盟政治"]
    assert extract_keywords(
        normalize_text(
            "关键词：国家能力\n制度韧性\n一、研究设计\n"
            "本文讨论制度韧性如何影响政策结果。"
        )
    ) == ["国家能力", "制度韧性"]
    assert extract_keywords(
        normalize_text(
            "关键词：政治参与；政治参与；公共政策\n"
            "本文讨论政治参与如何影响公共政策。"
        )
    ) == ["政治参与", "公共政策"]

    fake_record = {
        "metadata": {
            "journal_code": "TEST",
            "discipline": "political-science",
            "title": "PRIVATE_TITLE_SENTINEL",
            "article_id": "PRIVATE_ID_SENTINEL",
            "pdf_sha256": "PRIVATE_HASH_SENTINEL",
            "source_file": "PRIVATE_PATH_SENTINEL",
        },
        "features": features,
    }
    aggregate = public_aggregate([fake_record])
    rendered = json.dumps(aggregate, ensure_ascii=False)
    for sentinel in (
        "PRIVATE_TITLE_SENTINEL",
        "PRIVATE_ID_SENTINEL",
        "PRIVATE_HASH_SENTINEL",
        "PRIVATE_PATH_SENTINEL",
    ):
        assert sentinel not in rendered
    assert sample.strip() not in rendered
    assert set(aggregate["by_discipline"]) == {"political-science"}
    print("aggregate_political_corpus.py self-test: OK")


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        run_self_test()
        return 0

    root = args.pdf_dir.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"--pdf-dir is not a directory: {root}")
    manifest = args.manifest.resolve(strict=True) if args.manifest else None
    work_dir = ensure_private_directory(args.work_dir)
    articles_dir = ensure_private_directory(work_dir / "articles")
    pdftotext = require_program("pdftotext")
    pdfinfo = require_program("pdfinfo")
    sources, errors = discover_sources(
        root,
        manifest,
        discipline=args.discipline,
        include_unlisted=args.include_unlisted,
        expected_count=args.expected_count,
    )
    if not sources:
        write_json(work_dir / "errors.json", errors)
        raise RuntimeError(
            f"no verified PDFs selected for discipline={args.discipline} under {root}"
        )

    records: list[dict[str, Any]] = []
    for index, source in enumerate(sources, start=1):
        path: Path = source["path"]
        try:
            record = analyse_source(
                source, root, pdftotext, pdfinfo, args.timeout
            )
            records.append(record)
            if record["metadata"]["title_qa_status"] == "manual_review_required":
                errors.append(
                    {
                        "stage": "title_qa",
                        "source_file": safe_metadata(path.name),
                        "error_type": "ManualReviewRequired",
                        "error": (
                            "manifest title was not found in the opening text window; "
                            "manual source/title verification is required"
                        ),
                    }
                )
            write_json(articles_dir / f"{record['metadata']['article_id']}.json", record)
            print(f"[{index}/{len(sources)}] analysed {path.name}", file=sys.stderr)
        except (OSError, RuntimeError, subprocess.TimeoutExpired, UnicodeError) as exc:
            errors.append(
                {
                    "stage": "pdf_analysis",
                    "source_file": safe_metadata(path.name),
                    "error_type": type(exc).__name__,
                    "error": safe_metadata(str(exc), "analysis failed", limit=500),
                }
            )
            print(
                f"[{index}/{len(sources)}] failed {path.name}: {type(exc).__name__}",
                file=sys.stderr,
            )

    if not records:
        write_json(work_dir / "errors.json", errors)
        raise RuntimeError("no PDFs were successfully analysed")

    write_csv(work_dir / "article-features.csv", map(private_csv_row, records))
    write_json(work_dir / "aggregate-public.json", public_aggregate(records))
    write_json(work_dir / "errors.json", errors)
    summary = {
        "discipline": args.discipline,
        "expected_count": args.expected_count,
        "analysed": len(records),
        "failed_or_unresolved": len(errors),
        "aggregate": str(work_dir / "aggregate-public.json"),
        "classification_note": CLASSIFICATION_NOTE,
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if args.strict and errors else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(2)
