"""Versioned source-verification regression corpus; not a substitute for LLM evals."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .evidence import verify_quote
from .io_utils import asset_dir, read_json, sha256_file, utc_now_iso


def run_benchmark(cases_path: Path | None = None) -> dict[str, Any]:
    path = cases_path or asset_dir("benchmarks") / "source_cases.json"
    corpus = read_json(path)
    results = []
    for case in corpus["cases"]:
        actual = verify_quote(case["quote"], case.get("page"), case.get("markdown"), case.get("pages", []))
        results.append({"id": case["id"], "kind": case["kind"], "source": case["source"],
                        "expected": case["expected_status"], "actual": actual["status"],
                        "passed": actual["status"] == case["expected_status"]})
    return {"version": "0.3.0", "date": utc_now_iso(), "corpus_sha256": sha256_file(path),
            "scope": "Quote/page integrity only. Does not measure semantic understanding or OCR fidelity.",
            "sample_count": len(results), "passed": sum(r["passed"] for r in results),
            "failed": sum(not r["passed"] for r in results), "results": results}
