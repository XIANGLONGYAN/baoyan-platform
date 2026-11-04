"""Continue public SkillsMP pagination within its documented anonymous quota."""
import json
import subprocess
import time
import urllib.parse
from datetime import datetime, timezone

import collect

OUT = collect.OUT / "searches/skillsmp"
today = datetime.now(timezone.utc).date().isoformat()
rows = [json.loads(f.read_text()) for f in OUT.glob("*.json")]
used = sum(r.get("retrieved_at", "").startswith(today) for r in rows)
latest = {}
for row in rows:
    if row.get("http_status") == "200" and row.get("response", {}).get("success"):
        query = row["query"]
        if query not in latest or row["page"] > latest[query]["page"]:
            latest[query] = row
ordered = sorted(latest, key=lambda q: (not any(w in q for w in ("保研", "推免", "套磁", "导师")), q))
while used < 50 and ordered:
    next_queries = []
    for query in ordered:
        if used >= 50:
            break
        previous = latest[query]
        if not previous["response"].get("data", {}).get("pagination", {}).get("hasNext"):
            continue
        page = previous["page"] + 1
        path = OUT / (collect.sha((previous["category"] + "|" + query + "|page" + str(page)).encode())[:24] + ".json")
        params = urllib.parse.urlencode({"q": query, "limit": 50, "page": page})
        url = "https://skillsmp.com/api/v1/skills/search?" + params
        p = subprocess.run(["curl", "--silent", "--show-error", "--location", "--max-time", "30",
                            "--write-out", "\n%{http_code}", url], capture_output=True, text=True, timeout=40)
        body, _, status = p.stdout.rpartition("\n")
        try:
            response = json.loads(body)
        except ValueError:
            response = {"parseable_json": False, "received_bytes": len(body)}
        row = {"channel": "skillsmp-public-api", "query": query, "category": previous["category"],
               "round": "pagination-followup", "page": page, "limit": 50, "http_status": status,
               "retrieved_at": collect.now(), "url": url, "response": response,
               "pagination_scope": "Continue hasNext while within documented anonymous 50/day quota"}
        collect.write_json(path, row)
        used += 1
        collect.report({"skillsmp_query": query, "page": page, "http_status": status, "requests_today": used})
        if status in ("401", "403", "429"):
            raise SystemExit(0)
        if status == "200" and response.get("success"):
            latest[query] = row
            next_queries.append(query)
        time.sleep(7)
    ordered = next_queries
collect.write_json(OUT / "pagination-progress.json", {"updated_at": collect.now(), "utc_date": today,
                   "requests_logged_today": used, "documented_anonymous_daily_limit": 50,
                   "queries_still_reporting_next": [q for q, r in latest.items() if r["response"].get("data", {}).get("pagination", {}).get("hasNext")],
                   "not_complete_market_export": True})
