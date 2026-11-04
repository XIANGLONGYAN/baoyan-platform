"""Documented legacy code search, explicit public-only output, slow pagination."""
import hashlib
import json
from pathlib import Path
import subprocess
import time
import urllib.parse
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "skills/collections/2026-11-04/searches/github-code"
PLAN = [
    ("mentor", "保研"), ("information", "推免"), ("outreach", "套磁"),
    ("mentor", '"advisor selection"'), ("resume", '"academic cv"'),
    ("application_writing", '"personal statement"'), ("application_writing", '"research proposal"'),
    ("language", '"self introduction"'), ("language", "英语口语"),
    ("interview", '"mock interview"'), ("interview", "模拟面试"),
    ("research", '"literature review"'), ("research", "文献综述"),
    ("information", '"deadline monitor"'), ("profile", '"document extraction"'),
    ("documents", '"pdf ocr"'), ("documents", '"presentation slides"'),
    ("planning", '"study plan"'), ("decision", '"offer comparison"'),
    ("mentor", "保研 fork:true"),
]
OUT.mkdir(parents=True, exist_ok=True)
for category, term in PLAN:
    query = term + " filename:SKILL.md"
    key = hashlib.sha256(query.encode()).hexdigest()[:20]
    for page in range(1, 11):
        target = OUT / (key + "-page" + str(page) + ".json")
        if target.exists():
            old = json.loads(target.read_text())
            if old.get("is_last_accessible_page"):
                break
            continue
        endpoint = "search/code?" + urllib.parse.urlencode({"q": query, "per_page": 100, "page": page})
        p = subprocess.run(["gh", "api", endpoint], capture_output=True, text=True, timeout=90)
        try:
            response = json.loads(p.stdout)
        except ValueError:
            response = {}
        public = []
        omitted = 0
        for item in response.get("items", []):
            repo = item.get("repository", {})
            if repo.get("private") is not False:
                omitted += 1
                continue
            public.append({"path": item["path"], "sha": item["sha"], "url": item["html_url"],
                           "repository": {"nameWithOwner": repo["full_name"], "isPrivate": False,
                                          "isFork": repo.get("fork", False), "url": repo["html_url"]}})
        total = response.get("total_count")
        last = p.returncode != 0 or len(response.get("items", [])) < 100 or page == 10
        record = {"channel": "github-legacy-code-search", "round": "direct-code-expansion",
                  "category": category, "query": query, "page": page, "per_page": 100,
                  "retrieved_at": datetime.now(timezone.utc).isoformat(), "exit_code": p.returncode,
                  "total_count_reported": total, "incomplete_results": response.get("incomplete_results"),
                  "public_results": public, "private_or_unconfirmed_omitted": omitted,
                  "is_last_accessible_page": last, "api_1000_result_cap_reached": page == 10 and len(response.get("items", [])) == 100,
                  "scope_limit": "legacy default-branch index; some forks/archived/large files are not indexed"}
        if p.returncode:
            record["api_error_status"] = response.get("status")
            record["api_error_message"] = response.get("message", "github_search_unavailable")[:200]
        target.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({"query": query, "page": page, "public": len(public), "reported_total": total,
                          "exit_code": p.returncode}, ensure_ascii=False), flush=True)
        if p.returncode:
            break
        time.sleep(7)
        if last:
            break
