"""Read Tencent SkillHub's public UI search API, without installing packages."""
import json
import math
import subprocess
import time
import urllib.parse

import collect

PLAN = [
    ("mentor", "保研"), ("outreach", "套磁"), ("information", "推免"),
    ("mentor", "导师"), ("resume", "学术简历"), ("resume", "academic cv"),
    ("application_writing", "研究计划"), ("application_writing", "个人陈述"),
    ("language", "自我介绍"), ("language", "英语面试"),
    ("interview", "模拟面试"), ("interview", "mock interview"),
    ("research", "文献综述"), ("research", "literature review"),
    ("documents", "PPT"), ("documents", "PDF OCR"),
    ("profile", "材料提取"), ("profile", "knowledge management"),
    ("planning", "申请管理"), ("planning", "study plan"),
    ("decision", "offer比较"), ("decision", "decision matrix"),
    ("information", "网站监测"), ("information", "小红书搜索"),
]
OUT = collect.OUT / "searches/tencent-skillhub"
for category, query in PLAN:
    page, last = 1, 1
    while page <= last:
        key = collect.sha((query + "|" + str(page)).encode())[:24]
        path = OUT / (key + ".json")
        if path.exists():
            row = json.loads(path.read_text())
        else:
            params = urllib.parse.urlencode({"keyword": query, "page": page, "pageSize": 50})
            url = "https://api.skillhub.cn/api/skills?" + params
            p = subprocess.run(["curl", "--silent", "--show-error", "--location", "--max-time", "30",
                                "--write-out", "\n%{http_code}", url], capture_output=True, text=True, timeout=40)
            body, _, status = p.stdout.rpartition("\n")
            try:
                response = json.loads(body)
            except ValueError:
                response = {"parseable_json": False, "received_bytes": len(body)}
            row = {"channel": "tencent-skillhub-public-ui-api", "query": query, "category": category,
                   "page": page, "page_size": 50, "url": url, "retrieved_at": collect.now(),
                   "http_status": status, "response": response,
                   "pagination_scope": "Public keyword matches; source relevance and SKILL.md existence unverified"}
            collect.write_json(path, row)
            time.sleep(7)
        response = row["response"]
        skills = response.get("data", {}).get("skills", [])
        total = response.get("data", {}).get("total", 0)
        collect.report({"skillhub_query": query, "page": page, "returned": len(skills), "reported_total": total})
        if row["http_status"] in ("401", "403", "429"):
            collect.report({"provider_access_limit": row["http_status"], "query": query})
            raise SystemExit(0)
        if row["http_status"] != "200" or response.get("code") != 0 or not skills:
            break
        last = max(last, math.ceil(total / 50))
        if len(skills) < 50:
            break
        page += 1
