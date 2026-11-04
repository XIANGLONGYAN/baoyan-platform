#!/usr/bin/env python3
"""把 verified.json 蒸馏成 skill 数据层：catalog.json（仓库+PPT 文件索引）+ meta.json。
用法：python3 build_catalog.py [--src verified.json] [--out ../data]
"""
import argparse, base64, gzip, json, os, re, unicodedata

GZIP_THRESHOLD = 80_000
PUBLISH_LIMIT = 10_000_000

from classify import classify, BLACKLIST as BLACKLIST_WORDS  # 分类器（证据加权）

PPT_EXT = (".ppt", ".pptx", ".pps", ".ppsx", ".pot", ".potx", ".odp")
# 这些目录里的 .pot/.odp 多为 gettext 翻译模板或第三方依赖，不是课件
BAD_PATH = ("node_modules/", "/locale/", "site-packages/", "openofficeportable",
            "/dist/", "/vendor/", ".git/", "/__pycache__/")


def clean_paths(paths):
    out, dropped = [], 0
    for p, s in paths:
        low = p.lower()
        if not low.endswith(PPT_EXT) or any(b in low for b in BAD_PATH) or s <= 0:
            dropped += 1
            continue
        out.append([p, s])
    return out, dropped


CAT1_ORDER = ["基础教育", "高等教育", "综合课件库", "职业教育", "思政与通识",
              "教师发展", "模板与工具", "其他"]


def jdump(obj, path):
    body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > GZIP_THRESHOLD:
        blob = base64.b64encode(gzip.compress(body, 9)).decode("ascii")
        wrapped = json.dumps({"_gzip": blob}, ensure_ascii=False,
                             separators=(",", ":")).encode("utf-8")
        if len(wrapped) < len(body):
            open(path, "wb").write(wrapped)
            return len(wrapped), "gzip"
    open(path, "wb").write(body)
    return len(body), "plain"


def main():
    ap = argparse.ArgumentParser()
    here = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument("--src", default=os.path.join(here, "verified.json"))
    ap.add_argument("--out", default=os.path.join(here, "data"))
    ap.add_argument("--min-ppt", type=int, default=1)
    ap.add_argument("--cap-paths", type=int, default=600)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    recs = json.load(open(a.src))
    entries = []
    for r in recs:
        if r.get("n_ppt", 0) < a.min_ppt:
            continue
        nm = r["full_name"]
        if any(w in nm.lower() for w in BLACKLIST_WORDS) and r.get("n_ppt", 0) < 5:
            continue
        cat1, cat2, stage, tags, alt = classify(r)
        paths, dropped = clean_paths(sorted(r.get("ppt_paths") or [], key=lambda x: x[0]))
        n_ppt = r.get("n_ppt", 0) - (dropped if r.get("n_ppt", 0) == len(r.get("ppt_paths") or []) else 0)
        if n_ppt <= 0:
            continue
        kept = paths[:a.cap_paths]
        entries.append({
            "name": nm,
            "cat1": cat1,
            "cat2": cat2,
            "stage": stage,
            "stars": r.get("stars", 0),
            "size_kb": r.get("size", 0),
            "pushed": (r.get("pushed") or "")[:10],
            "archived": bool(r.get("archived")),
            "lang": r.get("lang") or "",
            "desc": (r.get("desc") or "").strip()[:220],
            "branch": r.get("branch") or "main",
            "n_ppt": n_ppt,
            "n_pdf": r.get("n_pdf", 0),
            "ppt_bytes": sum(s for _, s in paths) if n_ppt == len(paths) else r.get("ppt_bytes", 0),
            "n_files": r.get("n_files", 0),
            "dirs": [[k, v] for k, v in (r.get("top_dirs") or {}).items()][:10],
            "tags": tags,
            "alt": alt,
            "ppt": [[p, s] for p, s in kept],
        })

    # 排序：分类 → 星数
    entries.sort(key=lambda e: (CAT1_ORDER.index(e["cat1"]) if e["cat1"] in CAT1_ORDER else 99,
                                e["cat2"], -e["stars"]))
    for i, e in enumerate(entries):
        e["id"] = i + 1

    # 分类树
    tree = {}
    for e in entries:
        tree.setdefault(e["cat1"], {}).setdefault(e["cat2"], []).append(e["id"])
    tree_out = [
        {"cat1": c1,
         "n_repo": sum(len(v) for v in subs.values()),
         "n_ppt": sum(sum(entries[i - 1]["n_ppt"] for i in ids) for ids in subs.values()),
         "subs": [{"cat2": k, "n_repo": len(ids),
                   "n_ppt": sum(entries[i - 1]["n_ppt"] for i in ids)}
                  for k, ids in sorted(subs.items(), key=lambda kv: -len(kv[1]))]}
        for c1, subs in sorted(tree.items(),
                               key=lambda kv: CAT1_ORDER.index(kv[0]) if kv[0] in CAT1_ORDER else 99)
    ]

    size1, kind1 = jdump(entries, os.path.join(a.out, "catalog.json"))
    size2, kind2 = jdump(tree_out, os.path.join(a.out, "tree.json"))

    tot_ppt = sum(e["n_ppt"] for e in entries)
    meta = {
        "generated": __import__("datetime").date.today().isoformat(),
        "source": "GitHub Search API + Git Trees API 全站扫取",
        "n_repo": len(entries),
        "n_ppt": tot_ppt,
        "n_pdf": sum(e["n_pdf"] for e in entries),
        "ppt_bytes": sum(e["ppt_bytes"] for e in entries),
        "n_cat1": len(tree_out),
        "n_cat2": sum(len(t["subs"]) for t in tree_out),
        "n_indexed_paths": sum(len(e["ppt"]) for e in entries),
        "bytes": {"catalog.json": size1, "tree.json": size2},
        "container": {"catalog.json": kind1, "tree.json": kind2},
        "publish_limit": PUBLISH_LIMIT,
    }
    open(os.path.join(a.out, "meta.json"), "w").write(
        json.dumps(meta, ensure_ascii=False, indent=2))

    print(json.dumps(meta, ensure_ascii=False, indent=2))
    total = size1 + size2 + len(json.dumps(meta, ensure_ascii=False).encode())
    print(f"\n数据层合计 {total/1e6:.2f} MB （上限 {PUBLISH_LIMIT/1e6:.1f} MB，"
          f"占用 {total/PUBLISH_LIMIT*100:.1f}%）")
    if total > PUBLISH_LIMIT:
        raise SystemExit("超出发布预算，请降低 --cap-paths 或提高压缩率")


if __name__ == "__main__":
    main()
