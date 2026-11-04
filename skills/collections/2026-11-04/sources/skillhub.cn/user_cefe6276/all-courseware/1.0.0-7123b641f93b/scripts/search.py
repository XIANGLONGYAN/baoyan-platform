#!/usr/bin/env python3
"""GitHub 课件仓库批量检索器 —— 多关键词 × 多排序，落盘去重。"""
import json, os, subprocess, sys, time

BASE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(BASE, "raw")
os.makedirs(RAW, exist_ok=True)

QUERIES = [
    # 中文：通称
    '"教学课件"', '"课件库"', '"全套课件"', '"课件 ppt"', '"教案 课件"',
    '"课件" in:name', '"课件" in:readme', '"课件" in:description',
    '"微课"', '"慕课"', '"说课"', '"公开课"',
    # 中文：学段
    '"小学课件"', '"初中课件"', '"高中课件"', '"大学课件"', '"中职" 课件',
    # 中文：学科
    '"语文课件"', '"数学课件"', '"英语课件"', '"物理课件"', '"化学课件"',
    '"生物课件"', '"历史课件"', '"地理课件"', '"政治课件"', '"科学课件"',
    # 中文：高校课程
    '"数据结构" 课件', '"操作系统" 课件', '"计算机网络" 课件', '"计算机组成原理" 课件',
    '"编译原理" 课件', '"数据库" 课件', '"机器学习" 课件', '"深度学习" 课件',
    '"线性代数" 课件', '"高等数学" 课件', '"概率论" 课件', '"离散数学" 课件',
    '"Python" 课件', '"Java" 课件', '"C语言" 课件', '"算法" 课件',
    '"人工智能" 课件', '"软件工程" 课件', '"嵌入式" 课件', '"网络安全" 课件',
    # 中文：职业/培训/其他
    '"培训课件"', '"党课" 课件', '"企业培训" ppt', '"医学" 课件', '"护理" 课件',
    '"会计" 课件', '"考研" 课件', '"思政" 课件', '"创新创业" 课件',
    # 英文
    'courseware', '"lecture slides"', '"course slides"', '"teaching slides"',
    'pptx in:name', 'slides pptx education', '"classroom" ppt',
    '"university lecture" ppt', '"data structure" slides', '"machine learning" slides',
    '"operating system" slides', '"computer network" slides', '"linear algebra" slides',
    '"presentation template" pptx', 'ppt templates chinese', 'slides 课件',
]


def gh(path):
    p = subprocess.run(["gh", "api", path], capture_output=True, text=True,
                       env={**os.environ, "HOME": "/home/user"})
    if p.returncode != 0:
        return None, p.stderr.strip()[:200]
    try:
        return json.loads(p.stdout), None
    except Exception as e:
        return None, str(e)


def main():
    store_path = os.path.join(BASE, "repos.json")
    store = {}
    if os.path.exists(store_path):
        store = json.load(open(store_path))
    done = set(store.keys())
    print(f"已有 {len(done)} 个查询结果", file=sys.stderr)

    for i, q in enumerate(QUERIES):
        key = q
        if key in done:
            continue
        got = 0
        for page in (1, 2):
            path = ("search/repositories?q=" + __import__("urllib.parse", fromlist=["x"]).quote(q)
                    + f"&sort=stars&order=desc&per_page=100&page={page}")
            data, err = gh(path)
            if err:
                print(f"[{i}] {q} p{page} ERR {err}", file=sys.stderr)
                time.sleep(8)
                continue
            items = data.get("items") or []
            store.setdefault(key, [])
            for r in items:
                store[key].append({
                    "full_name": r["full_name"],
                    "stars": r["stargazers_count"],
                    "forks": r["forks_count"],
                    "size": r["size"],
                    "lang": r.get("language"),
                    "pushed": r.get("pushed_at"),
                    "archived": r.get("archived"),
                    "fork": r.get("fork"),
                    "desc": (r.get("description") or "")[:300],
                    "topics": r.get("topics") or [],
                    "branch": r.get("default_branch"),
                })
                got += 1
            if len(items) < 100:
                break
            time.sleep(1.2)
        print(f"[{i}/{len(QUERIES)}] {q} -> {got}", file=sys.stderr)
        json.dump(store, open(store_path, "w"), ensure_ascii=False)
        time.sleep(1.3)

    # 汇总去重
    agg = {}
    for q, items in store.items():
        for r in items:
            fn = r["full_name"]
            if fn in agg:
                if q not in agg[fn]["q"]:
                    agg[fn]["q"].append(q)
                continue
            d = dict(r)
            d["q"] = [q]
            agg[fn] = d
    out = os.path.join(BASE, "candidates.json")
    json.dump(list(agg.values()), open(out, "w"), ensure_ascii=False)
    print(f"去重后候选仓库 {len(agg)} 个 -> {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
