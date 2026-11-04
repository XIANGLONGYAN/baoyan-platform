"""Public Gitee search and source snapshots; never executes downloaded files."""
import json
import subprocess
import time
import urllib.parse

import collect


def get(path):
    p = subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                        "--max-time", "35", "https://gitee.com/api/v5/" + path],
                       capture_output=True, text=True, timeout=45)
    if p.returncode:
        raise RuntimeError("gitee_curl_exit_" + str(p.returncode))
    return json.loads(p.stdout)


queries = ["保研", "推免", "skill 简历", "skill 面试", "skill 论文", "skill PPT", "skill OCR", "skill 学习"]
queue = {"kaelinda/skill-hub": ["gitee-web-search:application_writing:rm-ai-style"]}
for query in queries:
    try:
        response = get("search/repositories?" + urllib.parse.urlencode({"q": query, "page": 1, "per_page": 50}))
        result = {"query": query, "channel": "gitee-public-api", "page": 1, "per_page": 50,
                  "retrieved_at": collect.now(), "results": response,
                  "pagination_scope": "first returned repository page; content SKILL.md still to verify"}
        for entry in response if isinstance(response, list) else []:
            name = entry.get("full_name", "")
            if name and "skill" in (name + " " + entry.get("description", "")).lower():
                queue.setdefault(name, []).append("gitee-search:" + query)
    except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
        result = {"query": query, "channel": "gitee-public-api", "error": str(error), "retrieved_at": collect.now()}
    collect.write_json(collect.OUT / "searches/gitee" / (collect.sha(query.encode())[:16] + ".json"), result)
    collect.report({"gitee_query": query, "result_count": len(result.get("results", [])), "error": result.get("error")})
    time.sleep(1)

for name, origins in queue.items():
    host_name = "gitee.com/" + name
    try:
        meta = get("repos/" + name)
        head = get("repos/" + name + "/commits/" + meta["default_branch"])
        commit = head["sha"]
        tree = get("repos/" + name + "/git/trees/" + commit + "?recursive=1")
        m = {"repository": host_name, "url": "https://gitee.com/" + name, "commit": commit,
             "default_branch": meta["default_branch"], "stars": meta.get("stargazers_count"),
             "license": None, "retrieved_at": collect.now(), "tree_truncated": tree.get("truncated", False), "tree": tree["tree"]}
        collect.write_json(collect.CACHE / "repos" / (host_name.lower().replace("/", "--") + ".json"), m)
        skills = [e for e in tree["tree"] if e["type"] == "blob" and e["path"].rsplit("/", 1)[-1].lower() == "skill.md"]
        selected = [e for e in skills if collect.classify(e["path"]) or "rm-ai-style" in e["path"] or e["path"] == "SKILL.md"]
        records = [collect.snapshot(m, item, origins) for item in selected]
        result = {k: m[k] for k in ("repository", "url", "commit", "license", "stars", "retrieved_at", "tree_truncated")}
        result.update(status="processed", discovery_origins=origins, skill_paths_found=[e["path"] for e in skills],
                      selected_paths=[e["path"] for e in selected], unprocessed_paths=[e["path"] for e in skills if e not in selected],
                      snapshots=sum(r["status"] in ("collected", "partial") for r in records),
                      metadata_only=sum(r["status"] == "metadata-only" for r in records),
                      failed=sum(r["status"] == "acquisition-failed" for r in records))
    except (KeyError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        result = {"repository": host_name, "status": "repository-unavailable", "error": str(error), "retrieved_at": collect.now()}
    collect.write_json(collect.OUT / "repositories" / (host_name.lower().replace("/", "--") + ".json"), result)
    collect.report({k: result[k] for k in ("repository", "status", "snapshots", "metadata_only", "failed") if k in result})
collect.summarize()
