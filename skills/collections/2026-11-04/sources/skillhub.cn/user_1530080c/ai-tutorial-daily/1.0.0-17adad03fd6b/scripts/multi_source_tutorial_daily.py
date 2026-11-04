#!/usr/bin/env python3
"""
Multi-Source AI Tutorial Daily Report Aggregator
Pulls from: AI HOT + Hacker News + 掘金 + 阮一峰周刊
Outputs: single-file HTML dashboard
"""

import json
import os
import re
import sys
import urllib.request
import urllib.parse
import datetime
import html
from difflib import SequenceMatcher

# ─── Config ───
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", ".")
TMP_DIR = "/tmp"
AIHOT_UA = "aihot-skill/1.2.1 (+https://aihot.virxact.com/aihot-skill/)"

# Tutorial keyword filters (case-insensitive)
TUTORIAL_KEYWORDS = [
    # Chinese
    "教程", "指南", "手册", "实战", "白皮书", "蓝皮书", "橙皮书",
    "上手", "入门", "实操", "演练", "攻略", "秘籍", "避坑",
    "playbook", "quickstart", "walkthrough", "how-to", "how to",
    "tutorial", "guide", "setup", "getting started", "best practice",
    "最佳实践", "实践者", "全公开", "课程", "培训", "学院",
    "微调", "fine-tun", "prompt", "提示词", "流水线", "pipeline",
]
# Exclude pure news (no actionable content)
NEWS_EXCLUDE = [
    "周活破", "额度缩水", "额度重置", "降 价", "降价", "融资",
    "估值", "ipo", "募资", "营收", "财报", "股价",
]

SECTION_DEFS = [
    ("official", "📖 官方手册与 Playbook", "官方发布的方法论、Playbook 与规范文档"),
    ("toolstart", "🛠️ 工具上手教程", "具体工具的安装、配置与十分钟快速上手"),
    ("devops", "🔧 开发实战与流水线", "微调、RAG、CI/CD 集成与端到端开发实战"),
    ("tips", "💡 提示词与使用技巧", "Prompt 工程、使用模式与效率技巧"),
    ("course", "🎓 课程与学习资源", "免费课程、培训体系与系统化学习路径"),
]


def fetch_url(url, headers=None, data=None, timeout=15):
    """Fetch URL and return bytes."""
    req = urllib.request.Request(url)
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    if data:
        req.data = data.encode("utf-8")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception as e:
        sys.stderr.write(f"  [WARN] fetch failed: {url[:80]} → {e}\n")
        return None


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


# ─── Source Fetchers ───

def fetch_aihot():
    """Fetch AI HOT items: tip category + keyword searches."""
    keywords = ["教程", "指南", "playbook", "实战", "guide", "tutorial", "手册", "白皮书"]
    all_items = []
    # tip category
    raw = fetch_url(
        "https://aihot.virxact.com/api/v1/items?mode=all&category=tip&window=7d&limit=30",
        headers={"User-Agent": AIHOT_UA},
    )
    if raw:
        with open(f"{TMP_DIR}/ms_tip.json", "wb") as f:
            f.write(raw)
        d = json.loads(raw)
        all_items.extend(d.get("items", []))
    # keyword searches
    for kw in keywords:
        encoded = urllib.parse.quote(kw)
        raw = fetch_url(
            f"https://aihot.virxact.com/api/v1/items?mode=all&q={encoded}&window=7d&limit=30",
            headers={"User-Agent": AIHOT_UA},
        )
        if raw:
            fname = f"{TMP_DIR}/ms_{kw}.json"
            with open(fname, "wb") as f:
                f.write(raw)
            d = json.loads(raw)
            all_items.extend(d.get("items", []))
    # normalize
    results = []
    seen_ids = set()
    for it in all_items:
        if it["id"] in seen_ids:
            continue
        seen_ids.add(it["id"])
        pub = it.get("publishedAt") or it.get("discoveredAt") or ""
        results.append({
            "title": it.get("title", ""),
            "summary": (it.get("summary") or "")[:80],
            "url": it.get("links", {}).get("original", ""),
            "source": "AI HOT",
            "source_detail": it.get("source", {}).get("name", ""),
            "published_at": pub,
            "points": 0,
            "category_hint": it.get("category", ""),
        })
    return results


def fetch_hn():
    """Fetch Hacker News stories via Algolia API."""
    queries = [
        ("Claude Code tutorial", 30),
        ("AI coding agent", 80),
        ("Codex CLI", 30),
        ("LLM fine tuning guide", 50),
        ("AI coding tool", 50),
    ]
    results = []
    for query, min_pts in queries:
        encoded = urllib.parse.quote(query)
        url = f"https://hn.algolia.com/api/v1/search?query={encoded}&tags=story&hitsPerPage=10&numericFilters=points%3E{min_pts}"
        raw = fetch_url(url, timeout=12)
        if not raw:
            continue
        d = json.loads(raw)
        for h in d.get("hits", []):
            pub_ts = h.get("created_at_i", 0)
            pub = datetime.datetime.fromtimestamp(pub_ts).isoformat() + "Z" if pub_ts else ""
            results.append({
                "title": h.get("title", ""),
                "summary": f"HN {h.get('points', 0)} 赞 · {h.get('num_comments', 0)} 评论",
                "url": h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID','')}",
                "source": "Hacker News",
                "source_detail": f"Hacker News · {h.get('points', 0)}pt",
                "published_at": pub,
                "points": h.get("points", 0),
                "category_hint": "",
            })
    return results


def fetch_juejin():
    """Fetch 掘金 AI category recommended feed."""
    payload = json.dumps({
        "id_type": 2, "sort_type": 200, "cate_id": "6809637767543259144",
        "cursor": "0", "limit": 20, "need_detail": False,
    })
    raw = fetch_url(
        "https://api.juejin.cn/recommend_api/v1/article/recommend_cate_feed",
        headers={"Content-Type": "application/json"},
        data=payload,
    )
    if not raw:
        return []
    d = json.loads(raw)
    results = []
    for a in (d.get("data") or []):
        info = a.get("article_info", {})
        pub_ts = info.get("publish_time", 0)
        pub = datetime.datetime.fromtimestamp(pub_ts).isoformat() + "Z" if pub_ts else ""
        title = info.get("title", "")
        # filter clickbait
        if any(x in title for x in ["跳槽", "涨薪", "薪资", "劝退", "很简单"]):
            continue
        results.append({
            "title": title,
            "summary": (info.get("brief_content", "") or "")[:80],
            "url": f"https://juejin.cn/post/{info.get('article_id','')}",
            "source": "掘金",
            "source_detail": "掘金 AI 分类",
            "published_at": pub,
            "points": info.get("digg_count", 0),
            "category_hint": "",
        })
    return results


def fetch_ruanyf():
    """Fetch 阮一峰科技爱好者周刊 latest issues."""
    raw = fetch_url(
        "https://api.github.com/repos/ruanyf/weekly/issues?state=open&per_page=5&sort=created&direction=desc",
        timeout=12,
    )
    if not raw:
        return []
    items = json.loads(raw)
    if not isinstance(items, list):
        return []
    results = []
    for it in items[:3]:
        title = it.get("title", "")
        # only include if looks like a tool/tutorial recommendation
        if not any(k in title.lower() for k in ["自荐", "工具", "开源", "教程", "skill"]):
            continue
        pub = it.get("created_at", "")
        results.append({
            "title": f"阮一峰周刊投稿：{title}",
            "summary": (it.get("body", "") or "")[:80].replace("\n", " "),
            "url": it.get("html_url", ""),
            "source": "阮一峰周刊",
            "source_detail": "ruanyf/weekly",
            "published_at": pub,
            "points": 0,
            "category_hint": "",
        })
    return results


# ─── Filtering & Categorization ───

def is_tutorial(item):
    """Check if item is tutorial-type content (not pure news)."""
    text = (item["title"] + " " + item["summary"]).lower()
    # exclude pure news
    for ex in NEWS_EXCLUDE:
        if ex in text:
            return False
    # include if matches tutorial keywords
    for kw in TUTORIAL_KEYWORDS:
        if kw.lower() in text:
            return True
    # HN: include if points > 200 (high-quality discussion likely has tutorial value)
    if item["source"] == "Hacker News" and item["points"] > 200:
        return True
    return False


def categorize(item):
    """Assign item to one of 5 sections."""
    text = (item["title"] + " " + item["summary"]).lower()
    # official playbook
    if any(k in text for k in ["playbook", "sdlc", "官方", "anthropic", "openai 发布", "规范", "methodology"]):
        if any(k in text for k in ["playbook", "sdlc", "手册", "规范", "methodology"]):
            return "official"
    # tool quickstart
    if any(k in text for k in ["上手", "入门", "quickstart", "安装", "setup", "十分钟", "getting started", "速查"]):
        return "toolstart"
    if any(k in text for k in ["codex", "claude code", "trae", "qoder", "codebuddy", "cursor", "copilot"]):
        if any(k in text for k in ["教程", "指南", "guide", "tutorial", "上手", "使用"]):
            return "toolstart"
    # devops / fine-tuning / pipeline
    if any(k in text for k in ["微调", "fine-tun", "lora", "rag", "pipeline", "流水线", "ci/cd", "ocr", "agent dev", "sdk", "api"]):
        return "devops"
    # tips / prompts
    if any(k in text for k in ["prompt", "提示词", "技巧", "tip", "最佳实践", "best practice", "调参"]):
        return "tips"
    # course / training
    if any(k in text for k in ["课程", "培训", "学院", "academy", "学习", "teach", "教学", "免费开放"]):
        return "course"
    # fallback: if it's a guide/tutorial generic, put in toolstart
    if any(k in text for k in ["guide", "tutorial", "教程", "指南"]):
        return "toolstart"
    # if HN high-score coding agent, put in devops
    if item["source"] == "Hacker News" and "cod" in text:
        return "devops"
    return "toolstart"


def dedup(items):
    """Deduplicate by URL and title similarity."""
    seen_urls = set()
    seen_titles = []
    result = []
    for it in items:
        url = it["url"].rstrip("/").lower()
        if url in seen_urls:
            continue
        # title similarity check
        title_lower = it["title"].lower()[:60]
        is_dup = False
        for st in seen_titles:
            if SequenceMatcher(None, title_lower, st).ratio() > 0.72:
                is_dup = True
                break
        if is_dup:
            continue
        seen_urls.add(url)
        seen_titles.append(title_lower)
        result.append(it)
    return result


# ─── Time formatting ───

def format_time(iso_str):
    """Convert ISO to Beijing time human format."""
    if not iso_str:
        return ""
    try:
        # parse ISO
        ts = iso_str.replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(ts)
        # convert to Beijing
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        beijing = dt.astimezone(datetime.timezone(datetime.timedelta(hours=8)))
        now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
        diff = now - beijing
        if diff.days == 0:
            return f"今天 {beijing.strftime('%H:%M')}"
        elif diff.days == 1:
            return f"昨天 {beijing.strftime('%H:%M')}"
        elif diff.days < 7:
            return f"{diff.days} 天前"
        else:
            return f"{beijing.month} 月 {beijing.day} 日"
    except Exception:
        return ""


# ─── HTML Generation ───

SOURCE_COLORS = {
    "AI HOT": ("#6a3fc0", "#ede7f6"),
    "Hacker News": ("#ff6600", "#fff0e6"),
    "掘金": ("#1e80ff", "#e8f3ff"),
    "阮一峰周刊": ("#2e7d32", "#e8f5ee"),
}

def gen_html(all_items, date_str):
    """Generate single-file HTML dashboard."""
    # categorize
    sections = {key: [] for key, _, _ in SECTION_DEFS}
    for it in all_items:
        cat = categorize(it)
        sections[cat].append(it)

    # sort each section by time desc
    for cat in sections:
        sections[cat].sort(key=lambda x: x.get("published_at", ""), reverse=True)

    # global numbering
    global_num = 0
    for key, _, _ in SECTION_DEFS:
        for it in sections[key]:
            global_num += 1
            it["_num"] = global_num

    total = global_num
    source_counts = {}
    for it in all_items:
        source_counts[it["source"]] = source_counts.get(it["source"], 0) + 1

    # build HTML
    weekday_cn = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    try:
        dt = datetime.datetime.strptime(date_str, "%Y-%m-%d")
        wd = weekday_cn[dt.weekday()]
    except Exception:
        wd = ""

    html_parts = []
    html_parts.append(f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AI 实战教程多源日报 · {date_str}</title>
<style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif; background:#f5f6f8; color:#1d2129; line-height:1.6; }}
.wrap {{ max-width:1080px; margin:0 auto; padding:0 20px 60px; }}
.hero {{ background:linear-gradient(135deg,#4f6ef2 0%,#7a5cf0 55%,#9d50e8 100%); color:#fff; border-radius:0 0 24px 24px; padding:44px 28px 36px; }}
.hero h1 {{ font-size:24px; font-weight:700; }}
.hero .sub {{ margin-top:8px; font-size:14px; opacity:.92; }}
.hero .meta {{ margin-top:18px; display:flex; flex-wrap:wrap; gap:10px; }}
.pill {{ background:rgba(255,255,255,.16); border:1px solid rgba(255,255,255,.28); border-radius:999px; padding:5px 14px; font-size:13px; }}
nav {{ position:sticky; top:0; z-index:50; background:rgba(255,255,255,.94); backdrop-filter:blur(10px); border-bottom:1px solid #e5e6eb; display:flex; gap:6px; overflow-x:auto; padding:10px 20px; justify-content:center; }}
nav a {{ text-decoration:none; color:#4e5969; font-size:13px; font-weight:500; padding:6px 14px; border-radius:999px; white-space:nowrap; transition:all .15s; }}
nav a:hover,nav a.active {{ background:#4f6ef2; color:#fff; }}
.section {{ margin-top:40px; }}
.section-head {{ display:flex; align-items:center; gap:10px; margin-bottom:18px; }}
.section-head h2 {{ font-size:19px; font-weight:700; }}
.section-head .count {{ background:#eef0f3; border-radius:999px; padding:2px 12px; font-size:13px; color:#86909c; }}
.section-head .desc {{ font-size:13px; color:#86909c; margin-left:8px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:16px; }}
.card {{ background:#fff; border-radius:14px; padding:20px; border:1px solid #e5e6eb; box-shadow:0 1px 3px rgba(0,0,0,.04); display:flex; flex-direction:column; }}
.card-num {{ font-size:12px; color:#86909c; font-weight:600; margin-bottom:6px; }}
.card h3 {{ font-size:15px; font-weight:600; margin-bottom:10px; line-height:1.4; }}
.card h3 a {{ color:#1d2129; text-decoration:none; }}
.card h3 a:hover {{ color:#4f6ef2; }}
.card .summary {{ font-size:13.5px; color:#4e5969; margin-bottom:12px; flex:1; }}
.card .footer {{ display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px; }}
.src-chip {{ display:inline-flex; align-items:center; gap:4px; font-size:11px; border-radius:5px; padding:2px 8px; font-weight:500; }}
.time {{ font-size:11.5px; color:#86909c; }}
.orig-link {{ font-size:12px; color:#4f6ef2; text-decoration:none; font-weight:500; }}
.orig-link:hover {{ text-decoration:underline; }}
.empty {{ text-align:center; padding:30px; color:#86909c; font-size:14px; background:#fff; border-radius:14px; border:1px dashed #e5e6eb; }}
footer {{ margin-top:56px; padding-top:20px; border-top:1px solid #e5e6eb; font-size:12.5px; color:#86909c; text-align:center; }}
@media(max-width:640px) {{ .hero h1 {{ font-size:20px; }} .section-head h2 {{ font-size:17px; }} }}
</style>
</head>
<body>
<div class="hero"><div class="wrap" style="padding:0;">
<h1>🛠️ AI 实战教程多源日报</h1>
<div class="sub">AI HOT × Hacker News × 掘金 × 阮一峰周刊 — 四源聚合去重，只留能上手的</div>
<div class="meta">
<span class="pill">📅 {date_str} · {wd}</span>
<span class="pill">共 {total} 条教程</span>
""")
    # source pills
    for src, cnt in sorted(source_counts.items(), key=lambda x: -x[1]):
        html_parts.append(f'<span class="pill">{src}: {cnt} 条</span>\n')

    # section pills
    html_parts.append('</div></div></div>\n')

    # nav
    html_parts.append('<nav id="nav">\n')
    for key, label, _ in SECTION_DEFS:
        cnt = len(sections[key])
        anchor = key
        html_parts.append(f'<a href="#{anchor}">{label} ({cnt})</a>\n')
    html_parts.append('</nav>\n<div class="wrap">\n')

    # sections
    for key, label, desc in SECTION_DEFS:
        items = sections[key]
        html_parts.append(f'<section class="section" id="{key}">\n')
        html_parts.append(f'<div class="section-head"><h2>{label}</h2><span class="count">{len(items)} 条</span><span class="desc">{desc}</span></div>\n')
        if not items:
            html_parts.append('<div class="empty">本期无内容</div>\n</section>\n')
            continue
        html_parts.append('<div class="grid">\n')
        for it in items:
            num = it["_num"]
            title = html.escape(it["title"])
            summary = html.escape(it["summary"][:60]) if it["summary"] else ""
            url = html.escape(it["url"])
            src = it["source"]
            fg, bg = SOURCE_COLORS.get(src, ("#555", "#eee"))
            src_detail = html.escape(it.get("source_detail", src))
            time_str = format_time(it.get("published_at", ""))
            html_parts.append(f"""<div class="card">
<div class="card-num">#{num}</div>
<h3><a href="{url}" target="_blank" rel="noopener noreferrer">{title}</a></h3>
<div class="summary">{summary}</div>
<div class="footer">
<span class="src-chip" style="color:{fg};background:{bg};">{src}</span>
<span class="time">{time_str}</span>
<a class="orig-link" href="{url}" target="_blank" rel="noopener noreferrer">原文 →</a>
</div>
</div>\n""")
        html_parts.append('</div>\n</section>\n')

    html_parts.append(f"""
<footer>
<p>共 {total} 条教程 · 数据源：AI HOT · Hacker News (Algolia API) · 掘金 AI 分类 · 阮一峰科技爱好者周刊</p>
<p style="margin-top:6px;">生成时间：北京时间 {date_str} · 四源聚合去重，教程关键词过滤</p>
</footer>
</div>
<script>
(function(){{
var links=document.querySelectorAll('nav a');
var secs=[];links.forEach(function(a){{secs.push(document.querySelector(a.getAttribute('href')));}});
function onScroll(){{
var idx=0;secs.forEach(function(s,i){{if(s&&s.getBoundingClientRect().top<140)idx=i;}});
links.forEach(function(a,i){{a.classList.toggle('active',i===idx);}});
}}
window.addEventListener('scroll',onScroll,{{passive:true}});onScroll();
}})();
</script>
</body></html>""")

    return "".join(html_parts)


# ─── Main ───

def main():
    print("=" * 60)
    print("AI 实战教程多源日报聚合器")
    print("=" * 60)

    # Fetch all sources
    print("\n[1/4] 拉取 AI HOT...")
    aihot_items = fetch_aihot()
    print(f"  → {len(aihot_items)} 条原始数据")

    print("\n[2/4] 拉取 Hacker News...")
    hn_items = fetch_hn()
    print(f"  → {len(hn_items)} 条原始数据")

    print("\n[3/4] 拉取掘金 AI 分类...")
    jj_items = fetch_juejin()
    print(f"  → {len(jj_items)} 条原始数据")

    print("\n[4/4] 拉取阮一峰周刊...")
    ryf_items = fetch_ruanyf()
    print(f"  → {len(ryf_items)} 条原始数据")

    # Merge
    all_raw = aihot_items + hn_items + jj_items + ryf_items
    print(f"\n合并前: {len(all_raw)} 条")

    # Dedup
    all_dedup = dedup(all_raw)
    print(f"去重后: {len(all_dedup)} 条")

    # Filter tutorials
    all_tutorials = [it for it in all_dedup if is_tutorial(it)]
    print(f"教程过滤后: {len(all_tutorials)} 条")

    # Source breakdown
    src_breakdown = {}
    for it in all_tutorials:
        src_breakdown[it["source"]] = src_breakdown.get(it["source"], 0) + 1
    print(f"来源分布: {src_breakdown}")

    # Date
    now_bj = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    date_str = now_bj.strftime("%Y-%m-%d")

    # Generate HTML
    print(f"\n生成 HTML 仪表盘 ({date_str})...")
    html_content = gen_html(all_tutorials, date_str)

    output_path = os.path.join(OUTPUT_DIR, "multi-source-tutorial-daily.html")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    print(f"\n✅ 已生成: {output_path}")
    print(f"   文件大小: {len(html_content):,} bytes")
    print(f"   教程总数: {len(all_tutorials)}")

    # Print section breakdown
    for key, label, _ in SECTION_DEFS:
        cnt = sum(1 for it in all_tutorials if categorize(it) == key)
        print(f"   {label}: {cnt} 条")

    return output_path


if __name__ == "__main__":
    main()
