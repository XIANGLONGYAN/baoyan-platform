#!/usr/bin/env python3
"""
自包含文献搜索脚本 — 不依赖 OpenClaw skill 系统
跨平台兼容：Windows/Mac/Linux + Python 3.6+
用法：
  python literature_search.py --query "关键词" --limit 5
  python literature_search.py --doi "10.xxxx/xxxxx"

API Sources: OpenAlex (免费, 无需 API key), Crossref (免费)
"""
import json
import sys
import urllib.request
import urllib.parse
import urllib.error
import time

BASE_OPENALEX = "https://api.openalex.org"
BASE_CROSSREF = "https://api.crossref.org/works"

# 礼貌访问标识（非必需，但有助于提高配额）
USER_EMAIL = "anonymous@example.org"

def search_openalex(query, limit=5):
    """OpenAlex 学术搜索（免费，无配额限制）"""
    params = {
        "search": query,
        "per_page": limit,
        # ⚠️ 排序字段必须是 OpenAlex 认可的值。曾误写 citedness_score（该字段不存在）
        #    → 每次请求都被拒 400，主源长期失效，只在 stderr 留一行警告 ——
        #    用户看到的是「搜不到文献」，而不是「接口挂了」，很难发现。
        # ⚠️ 也别改成 cited_by_count:desc —— 那会按全库被引数排序，
        #    检索「铁路电力调度测试」却返回《氢能综述》这类高被引但完全跑题的文献。
        #    search 场景要用相关度（与不传 sort 的 OpenAlex 默认行为一致）。
        "sort": "relevance_score:desc",
    }
    headers = {"User-Agent": f"mailto:{USER_EMAIL}"}
    url = f"{BASE_OPENALEX}/works?{urllib.parse.urlencode(params)}"
    
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        
        results = []
        skipped = [0]
        last_err = [None]
        for work in data.get("results") or []:
            # ⚠️ OpenAlex 的字段可能**显式为 null**（如 primary_location / source /
            #    author）。`work.get("primary_location", {})` 挡不住这种情况 ——
            #    键存在、值是 None，紧接着的 .get() 就抛
            #    "'NoneType' object has no attribute 'get'"。
            #    中文关键词命中这类记录的概率很高，历史上正是它让中文检索
            #    每次都整段失败、静默降级到 Crossref。
            #    单条记录解析失败不应连累整页 —— 逐条兜底、跳过并计数。
            try:
                loc = work.get("primary_location") or {}
                src = loc.get("source") or {}
                authors = []
                for a in (work.get("authorships") or [])[:5]:
                    name = ((a or {}).get("author") or {}).get("display_name")
                    if name:
                        authors.append(name)
                results.append({
                    "title": work.get("title") or "",
                    "year": work.get("publication_year"),
                    "doi": work.get("doi"),
                    "cited_by": work.get("cited_by_count", 0),
                    "authors": authors,
                    "venue": src.get("display_name") or "",
                    "abstract": work.get("abstract_inverted_index"),
                    "source": "openalex",
                })
            except Exception as e:
                skipped[0] += 1
                last_err[0] = e
        if skipped[0]:
            print(f"⚠️ OpenAlex 有 {skipped[0]} 条记录字段缺失已跳过"
                  f"（末条原因：{last_err[0]}）", file=sys.stderr)
        return results
    except Exception as e:
        print(f"⚠️ OpenAlex 搜索失败: {e}", file=sys.stderr)
        return []

def _first_year(item):
    """从 Crossref 记录里取年份，容忍日期字段为 null 或结构缺失。

    原先写作 item.get("published-print", {}).get("date-parts", [[None]])[0][0]，
    若 published-print 键存在但值为 null（Crossref 里很常见），
    或 date-parts 为空列表，就会抛 'NoneType'/'IndexError' 把整次检索打断。
    """
    for key in ("published-print", "published", "published-online", "created"):
        try:
            parts = ((item.get(key) or {}).get("date-parts") or [[None]])[0]
            y = (parts or [None])[0]
        except (IndexError, TypeError, AttributeError):
            y = None
        if y:
            return y
    return None


def search_crossref(query, limit=5):
    """Crossref 学术搜索（备用）"""
    params = {
        "query": query,
        "rows": limit,
        "sort": "relevance",
    }
    headers = {"User-Agent": f"mailto:{USER_EMAIL}"}
    url = f"{BASE_CROSSREF}?{urllib.parse.urlencode(params)}"
    
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        
        results = []
        skipped = [0]
        last_err = [None]
        for item in (data.get("message") or {}).get("items") or []:
            try:
                # Crossref 的作者项里，机构作者只有 name、没有 family；
                # 且 author 键本身可能是 null。两种都要容忍。
                authors = []
                for a in (item.get("author") or [])[:5]:
                    if not isinstance(a, dict):
                        continue
                    nm = a.get("family") or a.get("name")
                    if nm:
                        authors.append(nm)
                results.append({
                    "title": (item.get("title") or [""])[0] or "",
                    "year": _first_year(item),
                    "doi": f"https://doi.org/{item.get('DOI', '')}" if item.get("DOI") else None,
                    "cited_by": None,
                    "authors": authors,
                    "venue": (item.get("container-title") or [""])[0] or "",
                    "abstract": item.get("abstract"),
                    "source": "crossref",
                })
            except Exception as e:
                skipped[0] += 1
                last_err[0] = e
        if skipped[0]:
            print(f"⚠️ Crossref 有 {skipped[0]} 条记录字段缺失已跳过"
                  f"（末条原因：{last_err[0]}）", file=sys.stderr)
        return results
    except Exception as e:
        print(f"⚠️ Crossref 搜索失败: {e}", file=sys.stderr)
        return []

def format_gb7714(item):
    """格式化为 GB/T 7714 引用格式"""
    authors = "、".join(item.get("authors", [])) if item.get("authors") else "[佚名]"
    year = item.get("year") or "s.l."
    title = item.get("title", "[未命名]")
    venue = item.get("venue", "[出版地不详]")
    return f"{authors}. {title}[J]. {venue}, {year}."

def format_apa(item):
    """格式化为 APA 7th 引用格式"""
    authors = item.get("authors", [])
    year = item.get("year") or "n.d."
    title = item.get("title", "[Untitled]")
    venue = item.get("venue", "")
    author_str = ", ".join(authors[:5])
    if len(authors) > 5:
        author_str += " et al."
    return f"{author_str} ({year}). {title}. {venue}."

def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="自包含文献搜索")
    parser.add_argument("--query", "-q", help="搜索关键词")
    parser.add_argument("--doi", "-d", help="DOI 查询")
    parser.add_argument("--limit", "-n", type=int, default=5, help="结果数量")
    parser.add_argument("--format", "-f", choices=["json", "gb7714", "apa", "simple"],
                       default="json", help="输出格式")
    
    args = parser.parse_args(argv)
    
    if not args.query and not args.doi:
        print("❌ 请提供 --query 或 --doi", file=sys.stderr)
        return 1
    
    results = []
    query = args.query or args.doi
    
    # 搜索
    print(f"🔍 搜索: {query}", file=sys.stderr)
    results = search_openalex(query, args.limit)
    
    if not results:
        results = search_crossref(query, args.limit)
    
    if not results:
        print("❌ 未找到结果", file=sys.stderr)
        return 1
    
    # 输出
    if args.format == "json":
        print(json.dumps(results, ensure_ascii=False, indent=2))
    elif args.format == "simple":
        for i, r in enumerate(results, 1):
            title = r["title"][:60] if r["title"] else "[无标题]"
            year = r["year"] or "?"
            cited = r.get("cited_by", "?")
            print(f"[{i}] {title} ({year}) — 被引 {cited} 次")
    elif args.format == "gb7714":
        for i, r in enumerate(results, 1):
            print(f"[{i}] {format_gb7714(r)}")
    elif args.format == "apa":
        for i, r in enumerate(results, 1):
            print(f"[{i}] {format_apa(r)}")

if __name__ == "__main__":
    sys.exit(main())
