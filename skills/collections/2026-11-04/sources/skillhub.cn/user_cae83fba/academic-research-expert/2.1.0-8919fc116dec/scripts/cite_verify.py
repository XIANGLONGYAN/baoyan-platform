#!/usr/bin/env python3
"""Citation verification gate: DOI truth + BibTeX reconciliation + magnitude floor.

Pure standard library. No third-party imports (see agent.yaml safety.allowed_sources).

Usage:
  # DOI truth check only
  python cite_verify.py --doi 10.1136/bmj.n71

  # BibTeX reconciliation + magnitude gate
  python cite_verify.py --bib refs.bib --manuscript draft.md --profile review

  # one DOI per line
  python cite_verify.py --file dois.txt

Exit codes:
  0 = no red flags
  1 = at least one red flag (repairable; deliver with disclosure)
  2 = usage or input error
  3 = upstream unavailable (degraded; must not present as verified)

Policy: never treat unverified items as verified in skill outputs.
Magnitude thresholds are always echoed in output so "threshold=0 so it passed"
can never happen silently (see references/citation-red-flags.md).
"""

from __future__ import annotations

import argparse
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

CROSSREF = "https://api.crossref.org/works/{doi}"
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.I)
UA = "academic-research-expert/2.1 (mailto:research-skill@example.com)"

# Magnitude floors per output type: (min_entries, min_distinct_cited)
PROFILES = {
    "journal": (10, 5),
    "review": (30, 15),
    "funding": (20, 10),
    "thesis_chapter": (40, 20),
}

BIB_ENTRY_RE = re.compile(r"@\s*(\w+)\s*[\{\(]\s*([^,\s\}\)]+)\s*,", re.I)
BIB_TYPE_RE = re.compile(r"@\s*(\w+)\s*[\{\(]")
CITEKEY_PATTERNS = (
    re.compile(r"\\cite[a-zA-Z]*\s*[\{\[]\s*([^}\]]+?)\s*[\}\]]"),
    re.compile(r"\[@([^\]]+?)\]"),
    re.compile(r"(?<![\w`])@([A-Za-z][\w:.+-]+)"),
)
REQUIRED_FIELDS = {
    "article": ("author", "title", "journal", "year"),
    "book": ("author", "title", "publisher", "year"),
    "inproceedings": ("author", "title", "booktitle", "year"),
    "phdthesis": ("author", "title", "school", "year"),
    "mastersthesis": ("author", "title", "school", "year"),
    "misc": ("author", "title", "year"),
}


def normalize_doi(raw: str) -> str:
    s = raw.strip()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s, flags=re.I)
    return s.strip().rstrip(".")


def _ssl_context(insecure: bool = False) -> ssl.SSLContext:
    if insecure:
        return ssl._create_unverified_context()
    return ssl.create_default_context()


def verify_doi(doi: str, timeout: float = 20.0, insecure: bool = False, retry: int = 1) -> dict:
    """Verify one DOI. Returns dict with state in {valid, invalid, empty, error}."""
    doi = normalize_doi(doi)
    if not doi:
        return {"doi": doi, "ok": False, "state": "empty", "error": "empty_doi"}
    if not DOI_RE.match(doi):
        return {"doi": doi, "ok": False, "state": "empty", "error": "invalid_doi_format"}

    url = CROSSREF.format(doi=urllib.parse.quote(doi))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    delay = 5.0
    for attempt in range(retry + 1):
        try:
            ctx = _ssl_context(insecure)
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            msg = data.get("message") or {}
            titles = msg.get("title")
            containers = msg.get("container-title")
            return {
                "doi": doi,
                "ok": True,
                "state": "valid",
                "title": titles[0] if isinstance(titles, list) and titles else "",
                "container": (
                    containers[0] if isinstance(containers, list) and containers else ""
                ),
                "type": msg.get("type"),
            }
        except urllib.error.HTTPError as e:
            state = "invalid" if 400 <= e.code < 500 else "error"
            return {"doi": doi, "ok": False, "state": state, "error": f"http_{e.code}"}
        except Exception as e:  # noqa: BLE001 — gate must always return structured failure
            if attempt < retry:
                time.sleep(delay)
                continue
            return {
                "doi": doi,
                "ok": False,
                "state": "error",
                "error": f"{type(e).__name__}:{e}",
            }
    return {"doi": doi, "ok": False, "state": "error", "error": "unreachable"}


def parse_bibtex(text: str) -> tuple[list[dict], list[dict]]:
    """Parse BibTeX. Single-line and multi-line entries are treated equally.

    Returns (entries, malformed).
    """
    entries: list[dict] = []
    malformed: list[dict] = []

    for m in BIB_ENTRY_RE.finditer(text):
        etype = m.group(1).lower()
        key = m.group(2).strip()
        tail = text[m.end():]
        stop = re.search(r"@\s*\w+\s*[\{\(]", tail)
        body = tail[: stop.start()] if stop else tail
        line_no = text.count("\n", 0, m.start()) + 1
        required = REQUIRED_FIELDS.get(etype)
        entry = {"type": etype, "key": key, "line": line_no, "fields": body}
        if required is None:
            entry["unknown_type"] = True
        else:
            missing = [f for f in required if not re.search(rf"\b{f}\s*=", body, re.I)]
            if missing:
                entry["missing_fields"] = missing
        entries.append(entry)

    if not entries and text.strip():
        malformed.append(
            {
                "code": "MALFORMED_ENTRY",
                "detail": "no parsable BibTeX entry found",
                "line": 1,
                "where": None,
            }
        )
    return entries, malformed


def extract_citekeys(text: str) -> set[str]:
    """Extract citekeys from manuscript. Supports LaTeX \\cite, Pandoc [@key], Typst @key."""
    keys: set[str] = set()
    for pat in CITEKEY_PATTERNS:
        for m in pat.finditer(text):
            for part in re.split(r"[;,]", m.group(1)):
                k = part.strip().lstrip("@").strip()
                if k and re.match(r"^[A-Za-z][\w:.+-]*$", k):
                    keys.add(k)
    return keys


def reconcile(entries: list[dict], cited: set[str]) -> dict:
    """Two-way reconciliation between manuscript citekeys and BibTeX entries."""
    bib_keys = [e["key"] for e in entries]
    bib_key_set = set(bib_keys)
    seen: set[str] = set()
    duplicates: list[str] = []
    for k in bib_keys:
        if k in seen:
            duplicates.append(k)
        seen.add(k)

    findings: list[dict] = []
    malformed: list[dict] = []

    for e in entries:
        if e.get("unknown_type"):
            findings.append(
                {
                    "code": "UNKNOWN_ENTRY_TYPE",
                    "detail": f"条目类型 {e['type']} 不在必需字段表内",
                    "line": e["line"],
                    "where": e["key"],
                }
            )
        missing = e.get("missing_fields")
        if missing:
            malformed.append(
                {
                    "code": "MALFORMED_ENTRY",
                    "detail": f"条目 {e['key']} 缺必需字段: {', '.join(missing)}",
                    "line": e["line"],
                    "where": e["key"],
                }
            )

    for k in sorted(cited - bib_key_set):
        findings.append(
            {
                "code": "DANGLING_CITEKEY",
                "detail": f"正文引用了 {k}，但参考文献里没有它",
                "line": None,
                "where": k,
            }
        )
    for k in sorted(bib_key_set - cited):
        findings.append(
            {
                "code": "UNCITED_ENTRY",
                "detail": f"参考文献有 {k}，但正文没有引用",
                "line": None,
                "where": k,
            }
        )
    for k in sorted(set(duplicates)):
        findings.append(
            {
                "code": "DUPLICATE_CITEKEY",
                "detail": f"citekey {k} 重复出现",
                "line": None,
                "where": k,
            }
        )

    return {
        "bib_entries": len(entries),
        "distinct_cited": len(cited),
        "dangling": sorted(cited - bib_key_set),
        "uncited": sorted(bib_key_set - cited),
        "duplicate": sorted(set(duplicates)),
        "malformed": malformed,
        "findings": findings,
    }


def tally_flags(red: dict) -> dict:
    counts = {
        "DANGLING_CITEKEY": len(red["dangling"]),
        "UNCITED_ENTRY": len(red["uncited"]),
        "DUPLICATE_CITEKEY": len(red["duplicate"]),
        "MALFORMED_ENTRY": len(red["malformed"]),
        "UNKNOWN_ENTRY_TYPE": sum(
            1 for f in red["findings"] if f["code"] == "UNKNOWN_ENTRY_TYPE"
        ),
        "THIN_COVERAGE": 0,
        "SINGLE_SOURCE": 0,
    }
    return counts


def main() -> int:
    p = argparse.ArgumentParser(description="Verify DOIs and reconcile BibTeX")
    p.add_argument("--doi", action="append", default=[], help="DOI (repeatable)")
    p.add_argument("--file", help="Text file with one DOI per line")
    p.add_argument("--json-line", action="store_true", help="Read DOI from stdin JSON line")
    p.add_argument("--bib", help="BibTeX file for reconciliation")
    p.add_argument("--manuscript", help="Manuscript file to extract citekeys from")
    p.add_argument(
        "--profile",
        choices=sorted(PROFILES),
        help="Magnitude profile (default: auto by mode, or journal if only DOIs given)",
    )
    p.add_argument("--min-entries", type=int, help="Override min_entries threshold")
    p.add_argument("--min-distinct-cited", type=int, help="Override min_distinct_cited threshold")
    p.add_argument("--timeout", type=float, default=20.0)
    p.add_argument("--retry", type=int, default=1)
    p.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS verification (local debug only; forbidden in production gates)",
    )
    args = p.parse_args()

    dois: list[str] = list(args.doi)
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    dois.append(line)
    if args.json_line:
        raw = sys.stdin.read().strip()
        if raw:
            obj = json.loads(raw)
            if isinstance(obj, dict) and obj.get("doi"):
                dois.append(str(obj["doi"]))
            elif isinstance(obj, list):
                dois.extend(str(x) for x in obj)

    has_bib = bool(args.bib or args.manuscript)
    if not dois and not has_bib:
        print("No DOIs and no BibTeX/manuscript provided", file=sys.stderr)
        return 2

    profile = args.profile or ("journal" if not has_bib else "review")
    min_entries = args.min_entries if args.min_entries is not None else PROFILES[profile][0]
    min_distinct = (
        args.min_distinct_cited
        if args.min_distinct_cited is not None
        else PROFILES[profile][1]
    )

    # DOI truth check
    results = [verify_doi(d, timeout=args.timeout, insecure=args.insecure, retry=args.retry) for d in dois]
    passed = sum(1 for r in results if r.get("ok"))
    total = len(results)
    doi_states = {"valid": 0, "invalid": 0, "empty": 0, "error": 0}
    for r in results:
        st = r.get("state")
        if st in doi_states:
            doi_states[st] += 1

    # Reconciliation
    red = {
        "bib_entries": 0,
        "distinct_cited": 0,
        "dangling": [],
        "uncited": [],
        "duplicate": [],
        "malformed": [],
        "findings": [],
    }
    if has_bib:
        bib_text = ""
        if args.bib:
            try:
                with open(args.bib, encoding="utf-8") as f:
                    bib_text = f.read()
            except OSError as e:
                print(f"Cannot read bib file: {e}", file=sys.stderr)
                return 2
        manuscript_text = ""
        if args.manuscript:
            try:
                with open(args.manuscript, encoding="utf-8") as f:
                    manuscript_text = f.read()
            except OSError as e:
                print(f"Cannot read manuscript file: {e}", file=sys.stderr)
                return 2
        entries, malformed = parse_bibtex(bib_text)
        cited = extract_citekeys(manuscript_text)
        red = reconcile(entries, cited)
        if malformed:
            red["malformed"] = malformed + red["malformed"]
            red["findings"] = malformed + red["findings"]

    red_flags = tally_flags(red)
    if has_bib:
        if red["bib_entries"] < min_entries:
            red_flags["THIN_COVERAGE"] = 1
        if red["distinct_cited"] < min_distinct or (
            red["distinct_cited"] == 1 and min_distinct > 0
        ):
            red_flags["SINGLE_SOURCE"] = 1
    else:
        # Pure DOI mode: no BibTeX to reconcile, so the magnitude floor does not apply.
        # Still surface failed truth checks as a red flag so the exit code is meaningful.
        if doi_states["invalid"] or doi_states["empty"]:
            red_flags["UNVERIFIED_DOI"] = doi_states["invalid"] + doi_states["empty"]

    all_red = sum(red_flags.values())
    total_checked = total + red["distinct_cited"] if has_bib else total
    total_passed = passed if not has_bib else min(passed, red["distinct_cited"]) if dois else red["distinct_cited"]

    degraded = total > 0 and doi_states["error"] >= max(1, total // 2)
    gate_status = (
        "passed"
        if all_red == 0 and not degraded
        else "degraded"
        if degraded
        else "partial"
        if total_passed
        else "blocked"
    )

    out = {
        "config": {
            "profile": profile,
            "min_entries": min_entries,
            "min_distinct_cited": min_distinct,
            "network": "crossref",
            "timeout_seconds": args.timeout,
            "retry": args.retry,
            "insecure": bool(args.insecure),
        },
        "stats": {
            "bib_entries": red["bib_entries"],
            "distinct_cited": red["distinct_cited"],
            "dangling": red["dangling"],
            "uncited": red["uncited"],
            "duplicate": red["duplicate"],
            "malformed": [m["where"] for m in red["malformed"]],
            "doi_states": doi_states,
            "passed": total_passed,
            "total": total_checked,
        },
        "red_flags": red_flags,
        "findings": red["findings"],
        "results": results,
        "pass": all_red == 0 and not degraded,
        "gate_status": gate_status,
        "policy_note": (
            "gate_status=degraded 或 blocked 时，禁止在交付物中呈现为「已验证」外观"
            if gate_status in ("degraded", "blocked")
            else "阈值已在 config 中回显，不可为 0"
        ),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))

    if degraded:
        return 3
    return 0 if all_red == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
