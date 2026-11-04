#!/usr/bin/env python3
"""生成 references/catalog.md —— 分类总览 + 各分类代表仓库清单（供人直接 grep）。"""
import base64, gzip, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")


def load(p):
    s = open(p, encoding="utf-8").read()
    if s.lstrip().startswith("{") and "H4sI" in s[:64]:
        o = json.loads(s)
        if isinstance(o, dict) and "_gzip" in o:
            return json.loads(gzip.decompress(base64.b64decode(o["_gzip"])).decode())
    return json.loads(s)


def main():
    cat = load(os.path.join(DATA, "catalog.json"))
    tr = load(os.path.join(DATA, "tree.json"))
    mt = json.load(open(os.path.join(DATA, "meta.json"), encoding="utf-8"))

    L = []
    L.append("# 全课件 · 分类总览\n")
    L.append(f"> 数据快照 {mt['generated']}｜{mt['n_repo']} 个仓库 / {mt['n_ppt']} 个 PPT 文件"
             f" / PDF 讲义 {mt['n_pdf']} 个｜来源：{mt['source']}\n")
    L.append("\n本文件是 `catalog.json` 的人读版本，按分类分组列出仓库，可直接用 grep 检索。\n")

    L.append("\n## 一级分类分布\n")
    L.append("| 一级分类 | 仓库数 | PPT 数 | 二级分类 |")
    L.append("|---|---:|---:|---|")
    for c in tr:
        subs = "、".join(s["cat2"] for s in c["subs"])
        L.append(f"| {c['cat1']} | {c['n_repo']} | {c['n_ppt']} | {subs} |")

    for c in tr:
        L.append(f"\n## {c['cat1']}（{c['n_repo']} 个仓库 / {c['n_ppt']} 个 PPT）\n")
        for s in c["subs"]:
            rows = [e for e in cat if e["cat1"] == c["cat1"] and e["cat2"] == s["cat2"]]
            rows.sort(key=lambda e: (-e["n_ppt"], -e["stars"]))
            L.append(f"\n### {s['cat2']}（{s['n_repo']} 个仓库 / {s['n_ppt']} 个 PPT）\n")
            L.append("| # | 仓库 | PPT | PDF | ★ | 最近推送 | 说明 |")
            L.append("|---:|---|---:|---:|---:|---|---|")
            for e in rows:
                desc = (e.get("desc") or "").replace("|", "/").replace("\n", " ")[:70]
                L.append(f"| {e['id']} | `{e['name']}` | {e['n_ppt']} | {e['n_pdf']} | "
                         f"{e['stars']} | {e['pushed']} | {desc} |")

    out = os.path.join(ROOT, "references", "catalog.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print(f"{out}  {os.path.getsize(out)/1024:.0f} KB")


if __name__ == "__main__":
    main()
