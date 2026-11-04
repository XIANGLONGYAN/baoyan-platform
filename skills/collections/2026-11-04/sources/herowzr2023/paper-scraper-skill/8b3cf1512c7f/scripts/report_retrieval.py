from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from lib.manifest import (
    atomic_json,
    doi_manifest_path,
    load_json,
    summarize,
    utc_now,
    write_doi_manifest,
)
from lib.metadata import normalize_doi
from lib.verification import validate_pdf_file
from providers import detect_provider

MAIN_HEADING = "## 论文总表"
DOWNLOAD_HEADING = "## DOI下载结果"
SI_HEADING = "## Supporting Information（SI）结果"
SOURCE_HEADING = "## 来源与核验说明"


def normalize_path(value: str) -> Path:
    text = str(value).strip()
    if (
        sys.platform == "win32"
        and text.startswith("/")
        and len(text) > 3
        and text[2] == ":"
    ):
        text = text[1:]
    return Path(text).expanduser().resolve()


def parse_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def table_after(lines: list[str], heading: str) -> tuple[int, int, list[list[str]]]:
    heading_index = lines.index(heading)
    start = next(
        index
        for index in range(heading_index + 1, len(lines))
        if lines[index].startswith("|")
    )
    end = start
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    rows = [parse_row(line) for line in lines[start + 2 : end]]
    return start, end, rows


def load_report(
    path: Path,
) -> tuple[list[str], list[dict[str, Any]], dict[int, list[str]], dict[int, list[str]]]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    _, _, main_rows = table_after(lines, MAIN_HEADING)
    _, _, download_rows = table_after(lines, DOWNLOAD_HEADING)
    _, _, si_rows = table_after(lines, SI_HEADING)
    papers: list[dict[str, Any]] = []
    for row in main_rows:
        if len(row) < 15 or not row[0].isdigit():
            continue
        papers.append(
            {
                "index": int(row[0]),
                "title": row[1],
                "year": int(row[2]),
                "authors": [
                    value.strip() for value in row[3].split(";") if value.strip()
                ],
                "journal": row[4],
                "journal_rank": row[5],
                "doi": normalize_doi(row[11]),
                "doi_url": row[12],
                "official_page": row[13],
                "recommendation": row[14],
            }
        )
    return (
        lines,
        papers,
        {int(row[0]): row for row in download_rows if row and row[0].isdigit()},
        {int(row[0]): row for row in si_rows if row and row[0].isdigit()},
    )


def _route(source: str) -> str:
    lowered = source.lower()
    if "local doi api" in lowered:
        return "local_doi_api"
    if "institution" in lowered or "机构" in source or "authorized browser" in lowered:
        return "institutional_browseract_legacy_verified"
    if "open" in lowered or "oa" in lowered:
        return "public_browseract"
    return "verified_existing_file"


def prepare(
    report: Path, *, destination: Path, account_id: str, institution: str
) -> dict[str, Any]:
    _, papers, downloads, si_rows = load_report(report)
    destination.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    valid_existing = 0
    valid_si = 0
    for paper in papers:
        row = downloads.get(paper["index"], [])
        path = normalize_path(row[3]) if len(row) > 3 and row[3] else None
        verification = (
            validate_pdf_file(path, paper["doi"], paper)
            if path and path.is_file()
            else None
        )
        record = {
            **paper,
            "provider": detect_provider(
                paper["doi"], url=paper["official_page"], metadata=paper
            ).name,
            "existing_pdf_path": str(path) if path else "",
            "existing_pdf_valid": bool(verification and verification.valid),
            "existing_pdf_verification": verification.to_dict() if verification else {},
            "previous_status": row[4] if len(row) > 4 else "",
            "previous_source": row[5] if len(row) > 5 else "",
            "previous_failure": row[6] if len(row) > 6 else "",
        }
        if verification and verification.valid and path is not None:
            valid_existing += 1
            manifest = {
                **paper,
                "provider": record["provider"],
                "account_id": account_id,
                "institution": institution,
                "access_route": _route(record["previous_source"]),
                "version_type": "publisher_version",
                "source_page": paper["official_page"],
                "pdf_url": "",
                "pdf_path": str(path),
                "si_path": "",
                "doi_verified": verification.doi_verified,
                "bibliographic_match": verification.bibliographic_match,
                "title_score": verification.title_score,
                "size_bytes": verification.size_bytes,
                "pages": verification.pages,
                "sha256": verification.sha256,
                "attempts": 0,
                "retry_records": [],
                "human_verification": {},
                "downloaded_at": "",
                "status": "verified_cached",
                "failure_reason": "",
                "si": {},
            }
            si_row = si_rows.get(paper["index"], [])
            si_path = (
                normalize_path(si_row[4]) if len(si_row) > 4 and si_row[4] else None
            )
            if si_path and si_path.is_file():
                si_verification = validate_pdf_file(si_path)
                if si_verification.valid:
                    valid_si += 1
                    manifest["si_path"] = str(si_path.parent)
                    manifest["si"] = {
                        "status": "si_complete",
                        "downloaded": 1,
                        "files": [
                            {
                                "path": str(si_path),
                                "bytes": si_verification.size_bytes,
                                "sha256": si_verification.sha256,
                                "detected_type": "pdf",
                                "download_status": "verified_existing",
                            }
                        ],
                    }
            write_doi_manifest(destination, manifest)
        records.append(record)

    (destination / "dois.txt").write_text(
        "\n".join(paper["doi"] for paper in papers) + "\n", encoding="utf-8"
    )
    atomic_json(destination / "metadata.json", {"records": papers})
    result = {
        "report": str(report),
        "destination": str(destination),
        "account_id": account_id,
        "institution": institution,
        "paper_count": len(papers),
        "valid_existing_pdf_count": valid_existing,
        "valid_existing_si_count": valid_si,
        "records": records,
        "prepared_at": utc_now(),
    }
    atomic_json(destination / "prepare_inventory.json", result)
    return result


def _short_name(paper: dict[str, Any]) -> str:
    first_author = str((paper.get("authors") or ["Unknown"])[0]).strip()
    author = (
        re.sub(r"[^A-Za-z0-9-]+", "_", first_author.split()[-1]).strip("_") or "Unknown"
    )
    words = re.findall(r"[A-Za-z0-9]+", str(paper.get("title") or ""))[:6]
    short = "_".join(words) or "paper"
    return f"{int(paper['index']):02d}_{author}_{paper['year']}_{short}.pdf"


def _copy_verified(source: Path, target: Path) -> Path:
    payload_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file():
        if hashlib.sha256(target.read_bytes()).hexdigest() == payload_hash:
            return target
        target = target.with_name(
            f"{target.stem}.verified-{payload_hash[:12]}{target.suffix}"
        )
    shutil.copy2(source, target)
    return target


def _markdown_table(header: list[str], rows: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
        *("| " + " | ".join(str(cell) for cell in row) + " |" for row in rows),
    ]


def finalize(report: Path, *, destination: Path) -> dict[str, Any]:
    lines, papers, old_downloads, _ = load_report(report)
    last_batch = json.loads(
        (destination / "retrieval_manifest.json").read_text(encoding="utf-8")
    )
    merged_by_doi = {
        normalize_doi(value.get("doi") or ""): dict(value)
        for value in last_batch.get("results") or []
        if isinstance(value, dict) and normalize_doi(value.get("doi") or "")
    }
    for paper in papers:
        per_doi_path = doi_manifest_path(destination, paper["doi"])
        if per_doi_path.is_file():
            value = load_json(per_doi_path)
            if value:
                merged_by_doi[paper["doi"]] = value
    merged_results = [
        merged_by_doi.get(paper["doi"], {**paper, "status": "failed_permanent"})
        for paper in papers
    ]
    manifest = {
        **last_batch,
        "request": {
            **(last_batch.get("request") or {}),
            "dois": [paper["doi"] for paper in papers],
        },
        "results": merged_results,
    }
    for value in manifest.get("results") or []:
        if normalize_doi(value.get("doi") or "").startswith("10.48550/arxiv."):
            value["version_type"] = "preprint"
            if value.get("status") == "publisher_open_access":
                value["status"] = "preprint_download"
        if value.get("status") == "preflight_failed":
            value["preflight_status"] = "preflight_failed"
            value["status"] = "failed_permanent"
        preflight = value.get("session_preflight") or {}
        if (
            value.get("pdf_path")
            and value.get("status")
            in {"provider_browseract_download", "provider_profile_download"}
            and preflight.get("passed", preflight.get("status") == "passed")
            and preflight.get("institutional_access_verified") is True
        ):
            value["status"] = "institutional_download"
            value["access_route"] = "institutional_browseract"
            value["institutional_access_verified"] = True
            value["access_evidence"] = (
                "same account/provider BrowserAct session passed the unexpired institutional "
                "baseline preflight before target retrieval"
            )
            write_doi_manifest(destination, value)
        if (
            value.get("status") == "institutional_download"
            and value.get("institutional_access_verified") is not True
        ):
            value["status"] = "provider_browseract_download"
            value["access_route"] = "provider_browseract_unclassified"
            value["institutional_access_verified"] = False
            value["access_evidence"] = (
                "verified publisher PDF obtained through the dedicated profile, but "
                "institutional entitlement was not independently proven"
            )
            write_doi_manifest(destination, value)
    manifest["summary"] = summarize(
        manifest.get("results") or [],
        len(manifest.get("request", {}).get("dois") or []),
    )
    atomic_json(destination / "retrieval_manifest.json", manifest)
    results = {
        normalize_doi(value.get("doi")): value
        for value in manifest.get("results") or []
    }
    final_pdf_root = report.parent / "PDFs"
    download_rows: list[list[str]] = []
    si_rows: list[list[str]] = []
    summary_records: list[dict[str, Any]] = []
    valid_main = 0
    inventory = load_json(destination / "prepare_inventory.json")
    original_valid_main = int(inventory.get("valid_existing_pdf_count") or 0)
    original_valid_si = int(inventory.get("valid_existing_si_count") or 0)
    original_valid_dois = {
        normalize_doi(value.get("doi") or "")
        for value in inventory.get("records") or []
        if isinstance(value, dict) and value.get("existing_pdf_valid")
    }
    new_main = 0
    versions: dict[str, int] = {
        "publisher_version": 0,
        "accepted_manuscript": 0,
        "working_paper": 0,
        "preprint": 0,
    }
    new_versions = dict.fromkeys(versions, 0)
    si_files = 0
    for paper in papers:
        result = dict(results.get(paper["doi"]) or {})
        source = Path(str(result.get("pdf_path") or ""))
        verification = (
            validate_pdf_file(source, paper["doi"], paper) if source.is_file() else None
        )
        final_path = ""
        if verification and verification.valid:
            valid_main += 1
            old_path = str((old_downloads.get(paper["index"]) or ["", "", "", ""])[3])
            target = (
                normalize_path(old_path)
                if old_path
                else final_pdf_root / _short_name(paper)
            )
            before = target.is_file()
            promoted = _copy_verified(source, target)
            new_main += int(not before)
            final_path = str(promoted)
            version = str(result.get("version_type") or "publisher_version")
            versions[version] = versions.get(version, 0) + 1
            if paper["doi"] not in original_valid_dois:
                new_versions[version] = new_versions.get(version, 0) + 1
            status = "成功"
            route = str(result.get("access_route") or "verified_cache")
            pdf_source = f"{route}; version={version}; DOI/PDF结构验证通过"
            failure = ""
        else:
            status = "失败"
            pdf_source = "未获得经过验证的PDF"
            failure = str(
                result.get("failure_reason")
                or result.get("local_api_failure")
                or "未找到合法且匹配的PDF"
            )
        download_rows.append(
            [
                str(paper["index"]),
                paper["title"],
                paper["doi"],
                final_path,
                status,
                pdf_source,
                failure,
            ]
        )
        si = result.get("si") or {}
        files = [
            value
            for value in si.get("files") or []
            if isinstance(value, dict) and Path(str(value.get("path") or "")).is_file()
        ]
        si_files += len(files)
        si_path = str(Path(str(files[0]["path"]))) if files else ""
        si_status = {
            "si_complete": "成功",
            "si_partial": "部分成功",
            "si_not_found": "未获得",
        }.get(str(si.get("status") or ""), str(si.get("status") or "未检查"))
        si_rows.append(
            [
                str(paper["index"]),
                paper["title"],
                paper["doi"],
                si_status,
                si_path,
                str(si.get("failure_reason") or si.get("status") or ""),
                str(files[0].get("pages") or "") if files else "",
                str(files[0].get("sha256") or "") if files else "",
            ]
        )
        summary_records.append(
            {
                **paper,
                **result,
                "final_pdf_path": final_path,
                "final_download_status": status,
                "final_failure_reason": failure,
            }
        )

    download_start, download_end, _ = table_after(lines, DOWNLOAD_HEADING)
    lines[download_start:download_end] = _markdown_table(
        ["序号", "论文题目", "DOI", "本地PDF路径", "下载状态", "PDF来源", "失败原因"],
        download_rows,
    )
    si_start, si_end, _ = table_after(lines, SI_HEADING)
    lines[si_start:si_end] = _markdown_table(
        [
            "序号",
            "论文题目",
            "DOI",
            "SI状态",
            "SI本地路径",
            "SI来源/说明",
            "页数",
            "SHA-256",
        ],
        si_rows,
    )
    new_main = max(0, valid_main - original_valid_main)
    failed_main = len(papers) - valid_main
    for index, line in enumerate(lines):
        if line.startswith("检索截止："):
            lines[index] = re.sub(
                r"(?:当前)?成功获得并严格验证PDF\s*\d+篇，(?:(?:仍失败\d+篇且均|其余失败均)保留具体错误|主PDF失败\d+篇)。",
                f"当前成功获得并严格验证PDF {valid_main}篇，主PDF失败{failed_main}篇。",
                line,
            )
        elif line.startswith("全部30个DOI"):
            lines[index] = (
                f"全部30个DOI已由新版Python + BrowserAct统一流水线重新处理；{original_valid_main}篇既有主文经重新验证后作为缓存复用，"
                f"新增{new_main}篇，合计{valid_main}篇有效。Windows不允许文件名包含“*”，因此继续采用等价格式"
                "“序号_第一作者_年份_论文简称.pdf”。"
            )
        elif line.startswith(("仅对已严格验证的", "对当前")):
            lines[index] = (
                f"对当前{valid_main}篇有效主文检查SI：完整{manifest['summary'].get('si_complete', 0)}篇、"
                f"部分成功{manifest['summary'].get('si_partial', 0)}篇；“未获得”不等于论文必然没有SI。"
            )
        elif line.startswith("| DOI下载 |"):
            lines[index] = (
                f"| DOI下载 | 全部30个DOI按新版BrowserAct链路处理；现有有效缓存{original_valid_main}篇，新增主文{new_main}篇，"
                f"最终有效{valid_main}篇、失败{failed_main}篇；BrowserAct会话未配置机构成功证据的下载均明确标记为访问类型未确认。 |"
            )
        elif line.startswith("| PDF校验 |"):
            lines[index] = (
                "| PDF校验 | 成功文件必须通过%PDF-签名、解析器、页数、体积、SHA-256及目标DOI验证；"
                "无法提取DOI时仅接受严格题名、作者、年份和期刊书目匹配。 |"
            )
        elif line.startswith("| 补充材料 |"):
            lines[index] = (
                f"| 补充材料 | 当前验证SI文件{si_files}份：既有Springer Nature PDF 1份，"
                "本轮新增Wiley官方ZIP 1份；其余按各Provider实际状态记录为未找到、等待验证或未检查。 |"
            )

    summary_heading = "## BrowserAct重试汇总"
    if summary_heading in lines:
        block_start = lines.index(summary_heading)
        block_end = next(
            (
                index
                for index in range(block_start + 1, len(lines))
                if lines[index].startswith("## ")
            ),
            len(lines),
        )
        del lines[block_start:block_end]
    source_index = lines.index(SOURCE_HEADING)
    summary_block = [
        summary_heading,
        "",
        "| 指标 | 结果 |",
        "| --- | --- |",
        f"| DOI总数 | {len(papers)} |",
        f"| 原有有效主文 | {original_valid_main} |",
        f"| 新增正式出版版本 | {new_versions.get('publisher_version', 0)} |",
        f"| 新增accepted manuscript | {new_versions.get('accepted_manuscript', 0)} |",
        f"| 新增working paper | {new_versions.get('working_paper', 0)} |",
        f"| 新增preprint | {new_versions.get('preprint', 0)} |",
        f"| 最终有效主文 | {valid_main} |",
        f"| 仍失败 | {failed_main} |",
        f"| SI文件 | {si_files} |",
        f"| SI完整论文 | {manifest['summary'].get('si_complete', 0)} |",
        f"| SI部分成功论文 | {manifest['summary'].get('si_partial', 0)} |",
        f"| 等待人工验证（含SI） | {manifest['summary'].get('waiting_for_human_verification', 0)} |",
        "| 统一账号 | zjnu / Zhejiang Normal University |",
        "",
        (
            "说明：`provider_browseract_download` 表示正式PDF已严格验证，但配置中没有足够的"
            "机构成功选择器证据，因此不将其冒充为已证明的机构订阅下载。"
        ),
        "",
    ]
    lines[source_index:source_index] = summary_block
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    summary = {
        "schema": "paper-scraper-report-summary/v3",
        "report": str(report),
        "retrieval_manifest": str(destination / "retrieval_manifest.json"),
        "account_id": manifest.get("request", {}).get("account_id"),
        "institution": manifest.get("request", {}).get("institution"),
        "total": len(papers),
        "valid_main_pdf": valid_main,
        "new_main_pdf": new_main,
        "version_counts": versions,
        "new_version_counts": new_versions,
        "si_file_count": si_files,
        "new_si_file_count": max(0, si_files - original_valid_si),
        "retrieval_summary": manifest.get("summary") or {},
        "records": summary_records,
        "updated_at": utc_now(),
    }
    atomic_json(report.parent / "financial_sentiment_download_summary_v3.json", summary)
    return summary


def validate_report(report: Path) -> dict[str, Any]:
    lines, papers, downloads, si_rows = load_report(report)
    valid = 0
    failures: list[dict[str, Any]] = []
    for paper in papers:
        row = downloads.get(paper["index"])
        if not row or len(row) < 7:
            failures.append({"index": paper["index"], "reason": "download row missing"})
            continue
        if row[4] != "成功":
            continue
        path = normalize_path(row[3])
        verification = (
            validate_pdf_file(path, paper["doi"], paper) if path.is_file() else None
        )
        if verification and verification.valid:
            valid += 1
        else:
            failures.append(
                {
                    "index": paper["index"],
                    "reason": verification.message
                    if verification
                    else "PDF path missing",
                }
            )
    return {
        "report": str(report),
        "paper_rows": len(papers),
        "download_rows": len(downloads),
        "si_rows": len(si_rows),
        "valid_success_rows": valid,
        "summary_heading_count": lines.count("## BrowserAct重试汇总"),
        "failures": failures,
        "valid": len(papers) == len(downloads) == len(si_rows) == 30 and not failures,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("--report", required=True)
    prepare_parser.add_argument("--destination", required=True)
    prepare_parser.add_argument("--account", required=True)
    prepare_parser.add_argument("--institution", required=True)
    finalize_parser = sub.add_parser("finalize")
    finalize_parser.add_argument("--report", required=True)
    finalize_parser.add_argument("--destination", required=True)
    validate_parser = sub.add_parser("validate")
    validate_parser.add_argument("--report", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    report = normalize_path(args.report)
    if args.command == "prepare":
        destination = normalize_path(args.destination)
        result = prepare(
            report,
            destination=destination,
            account_id=args.account,
            institution=args.institution,
        )
    elif args.command == "finalize":
        destination = normalize_path(args.destination)
        result = finalize(report, destination=destination)
    else:
        result = validate_report(report)
    compact = {key: value for key, value in result.items() if key != "records"}
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
