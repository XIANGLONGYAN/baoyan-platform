"""Improve recall for observed code-search caps with disjoint byte-size ranges."""
import json
import math
import time
import urllib.parse

import collect

source = json.loads((collect.OUT / "searches/github-code/capped-queries.json").read_text())
output = collect.OUT / "searches/github-size-partitions"


def fetch(query, lo, hi, page):
    scoped = query + " size:" + str(lo) + ".." + str(hi)
    key = collect.sha((scoped + "|" + str(page)).encode())[:24]
    file = output / (key + ".json")
    if file.exists():
        return json.loads(file.read_text())
    r = collect.api("search/code?" + urllib.parse.urlencode({"q": scoped, "per_page": 100, "page": page}))
    public = []
    for item in r.get("items", []):
        repo = item.get("repository", {})
        if repo.get("private") is not False:
            continue
        public.append({"path": item["path"], "sha": item["sha"], "url": item["html_url"],
                       "repository": {"nameWithOwner": repo["full_name"], "isPrivate": False, "url": repo["html_url"]}})
    result = {"channel": "github-public-code-size-partition", "base_query": query, "query": scoped,
              "size_low_bytes": lo, "size_high_bytes": hi, "page": page, "per_page": 100,
              "retrieved_at": collect.now(), "reported_total": r.get("total_count", 0),
              "incomplete_results": r.get("incomplete_results"), "public_results": public,
              "scope": "Documented legacy code-search file-size ranges; no popularity threshold"}
    collect.write_json(file, result)
    collect.report({"size_partition_query": scoped, "page": page, "reported_total": result["reported_total"], "public": len(public)})
    time.sleep(7)
    return result


for capped in source["queries"]:
    query = capped["query"]
    state_path = output / (collect.sha(query.encode())[:24] + "-progress.json")
    state = json.loads(state_path.read_text()) if state_path.exists() else {"base_query": query, "pending_ranges": [[0, 393215]], "resolved_ranges": [], "unresolved_caps": []}
    while state["pending_ranges"]:
        lo, hi = state["pending_ranges"][0]
        try:
            first = fetch(query, lo, hi, 1)
            total = first["reported_total"]
            if total > 1000 and lo < hi:
                mid = (lo + hi) // 2
                state["pending_ranges"] = [[lo, mid], [mid+1, hi]] + state["pending_ranges"][1:]
            elif total > 1000:
                state["unresolved_caps"].append({"size": lo, "reported_total": total})
                state["pending_ranges"].pop(0)
            else:
                for page in range(2, math.ceil(total / 100) + 1):
                    fetch(query, lo, hi, page)
                state["resolved_ranges"].append({"lo": lo, "hi": hi, "reported_total": total})
                state["pending_ranges"].pop(0)
            state["updated_at"] = collect.now()
            collect.write_json(state_path, state)
        except (RuntimeError, ValueError) as error:
            state["last_error"] = str(error)[:180]
            collect.write_json(state_path, state)
            break
