#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ck.py —— 全课件（GitHub 课件/PPT 资源库）检索命令行。

子命令：find / browse / repo / files / link / fetch / tree / stats / selftest
只用标准库，可直接在任意装有 Python 3.8+ 的机器运行。
"""
import argparse
import base64
import gzip
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
CONF = os.path.join(os.path.expanduser("~"), ".all-courseware.json")
UA = "Mozilla/5.0 (compatible; all-courseware-skill/1.0)"
RAW = "https://raw.githubusercontent.com/{repo}/{branch}/{path}"
PROXY = "https://gh-proxy.com/https://raw.githubusercontent.com/{repo}/{branch}/{path}"
API_TREE = "https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1"

PPT_EXT = (".ppt", ".pptx", ".pps", ".ppsx", ".pot", ".potx", ".odp")
PDF_EXT = (".pdf",)
GZIP_MAGIC = "H4sI"


# ---------------------------------------------------------------- 数据层
def load_json_any(path):
    raw = open(path, encoding="utf-8").read()
    s = raw.lstrip()
    if s.startswith("{") and GZIP_MAGIC in s[:64]:
        obj = json.loads(raw)
        if isinstance(obj, dict) and "_gzip" in obj:
            return json.loads(gzip.decompress(base64.b64decode(obj["_gzip"])).decode("utf-8"))
    return json.loads(raw)


_CACHE = {}


def catalog():
    if "cat" not in _CACHE:
        _CACHE["cat"] = load_json_any(os.path.join(DATA, "catalog.json"))
    return _CACHE["cat"]


def tree():
    if "tree" not in _CACHE:
        _CACHE["tree"] = load_json_any(os.path.join(DATA, "tree.json"))
    return _CACHE["tree"]


def meta():
    if "meta" not in _CACHE:
        _CACHE["meta"] = json.load(open(os.path.join(DATA, "meta.json"), encoding="utf-8"))
    return _CACHE["meta"]


# ---------------------------------------------------------------- 显示工具
def w(s):
    """按东亚字符宽度计算显示宽度。"""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(s))


def pad(s, n, align="<"):
    s = str(s)
    gap = max(0, n - w(s))
    return (s + " " * gap) if align == "<" else (" " * gap + s)


def trunc(s, n):
    s = str(s)
    if w(s) <= n:
        return s
    out, acc = "", 0
    for ch in s:
        cw = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
        if acc + cw > n - 1:
            break
        out += ch
        acc += cw
    return out + "…"


def human(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.1f}{u}" if u != "B" else f"{int(n)}B"
        n /= 1024


def die(msg, code=2):
    print(f"错误：{msg}", file=sys.stderr)
    raise SystemExit(code)


def conf():
    if os.path.exists(CONF):
        try:
            return json.load(open(CONF, encoding="utf-8"))
        except Exception:
            return {}
    return {}


def cache_dir():
    d = conf().get("cache") or os.path.join(os.path.expanduser("~"), ".all-courseware", "trees")
    os.makedirs(d, exist_ok=True)
    return d


# ---------------------------------------------------------------- 检索
def find_repo(name):
    name = name.strip().lower()
    for e in catalog():
        if e["name"].lower() == name:
            return e
    # 支持 owner/name 模糊、或纯仓库名
    cands = [e for e in catalog() if e["name"].lower().endswith("/" + name)
             or e["name"].lower().split("/")[-1] == name]
    if len(cands) == 1:
        return cands[0]
    if len(cands) > 1:
        cands.sort(key=lambda e: -e["stars"])
        print(f"提示：{len(cands)} 个仓库匹配「{name}」，使用星数最高的 "
              f"{cands[0]['name']}（完整列表用 repo 前缀搜索）", file=sys.stderr)
        return cands[0]
    return None


def repo_by_id(i):
    for e in catalog():
        if e["id"] == i:
            return e
    return None


def score_entry(e, kws):
    name = e["name"].lower()
    desc = (e.get("desc") or "").lower()
    c1 = e["cat1"].lower()
    c2 = e["cat2"].lower()
    tags = " ".join(e.get("tags") or []).lower()
    alts = " ".join(e.get("alt") or []).lower()
    paths = [p.lower() for p, _ in e.get("ppt", [])]
    total, why = 0, []
    for k in kws:
        s = 0
        if k in name:
            s += 120
            why.append("仓库名")
        if k in c2:
            s += 70
            why.append("分类")
        elif k in c1:
            s += 40
        elif k in alts:
            s += 28          # 次要分类：该仓库里确实有这个学科的文件
            why.append("副分类")
        if k in tags:
            s += 45
            why.append("标签")
        if k in (e.get("stage") or ""):
            s += 30
            why.append("学段")
        if k in desc:
            s += 30
        nfile = sum(1 for p in paths if k in p)
        if nfile:
            s += min(nfile, 12) * 2
            # 纯度：命中文件占该仓全部 PPT 的比例 —— 专业课仓库应压过"顺带有个别文件"的大合集
            s += int(60 * nfile / max(1, e["n_ppt"]))
            why.append(f"文件×{nfile}")
        total += s
    return total, why


def cmd_find(a):
    kws = [k.lower() for k in a.kw]
    rows = []
    for e in catalog():
        s, why = score_entry(e, kws)
        if s > 0:
            rows.append((s, e, why))
    if not rows:
        die(f"未命中「{' '.join(a.kw)}」。试试更短的关键词，或用 browse 看分类、stats 看全库概况。", 3)
    rows.sort(key=lambda t: (-t[0], -t[1]["n_ppt"], -t[1]["stars"]))
    if a.json:
        print(json.dumps([{"score": s, "repo": e["name"], "cat": f"{e['cat1']}/{e['cat2']}",
                           "n_ppt": e["n_ppt"], "stars": e["stars"], "desc": e["desc"]}
                          for s, e, _ in rows[:a.top]], ensure_ascii=False, indent=1))
        return
    print(f"命中 {len(rows)} 个仓库，按相关度排序（前 {min(a.top, len(rows))}）：\n")
    print(pad("#", 4) + pad("仓库", 42) + pad("PPT", 6) + pad("星", 7) + "分类 / 说明")
    print("-" * 108)
    for s, e, why in rows[:a.top]:
        print(pad(e["id"], 4) + pad(trunc(e["name"], 40), 42) + pad(e["n_ppt"], 6)
              + pad(e["stars"], 7) + f"{e['cat1']}/{e['cat2']}")
        if e.get("desc"):
            print(" " * 4 + "  " + trunc(e["desc"], 96))
    print(f"\n查看详情：python3 scripts/ck.py repo <#序号或 owner/name>")
    print(f"看文件清单：python3 scripts/ck.py files <#序号或 owner/name>")


def cmd_browse(a):
    t = tree()
    if not a.cat1:
        print("全课件分类总览\n")
        print(pad("一级分类", 16) + pad("仓库", 7) + pad("PPT", 9) + "二级分类")
        print("-" * 100)
        tot_r = tot_p = 0
        for c in t:
            subs = "、".join(s["cat2"] for s in c["subs"][:5])
            print(pad(c["cat1"], 16) + pad(c["n_repo"], 7) + pad(c["n_ppt"], 9) + trunc(subs, 60))
            tot_r += c["n_repo"]
            tot_p += c["n_ppt"]
        print("-" * 100)
        print(pad("合计", 16) + pad(tot_r, 7) + pad(tot_p, 9))
        print("\n展开某一级：python3 scripts/ck.py browse <一级分类>")
        return

    hit = [c for c in t if a.cat1 in c["cat1"]]
    if not hit:
        die(f"没有分类「{a.cat1}」。可用：{ '、'.join(c['cat1'] for c in t)}", 3)
    c = hit[0]
    if not a.cat2:
        print(f"{c['cat1']} —— {c['n_repo']} 个仓库 / {c['n_ppt']} 个 PPT\n")
        print(pad("二级分类", 30) + pad("仓库", 7) + "PPT")
        print("-" * 56)
        for s in c["subs"]:
            print(pad(s["cat2"], 30) + pad(s["n_repo"], 7) + str(s["n_ppt"]))
        print(f"\n列出仓库：python3 scripts/ck.py repos \"{c['cat1']}\"")
        return

    subs = [s for s in c["subs"] if a.cat2 in s["cat2"]]
    if not subs:
        die(f"「{c['cat1']}」下没有「{a.cat2}」，可用：{ '、'.join(s['cat2'] for s in c['subs'])}", 3)
    print(f"{c['cat1']} / {subs[0]['cat2']} —— {subs[0]['n_repo']} 个仓库 / {subs[0]['n_ppt']} 个 PPT\n")
    for e in sorted([e for e in catalog() if e["cat1"] == c["cat1"] and e["cat2"] == subs[0]["cat2"]],
                    key=lambda e: (-e["n_ppt"], -e["stars"]))[:a.top]:
        print(f"#{e['id']:<4} {pad(trunc(e['name'], 40), 42)} PPT {pad(e['n_ppt'], 5)} ★{pad(e['stars'], 6)} {trunc(e.get('desc') or '', 40)}")


def cmd_repos(a):
    rows = catalog()
    if a.cat:
        rows = [e for e in rows if a.cat in e["cat1"] or a.cat in e["cat2"]]
    if a.stage:
        rows = [e for e in rows if a.stage in e["stage"]]
    if not rows:
        die(f"筛选后没有仓库（--cat {a.cat or '-'}）", 3)
    key = {"ppt": lambda e: -e["n_ppt"], "stars": lambda e: -e["stars"],
           "size": lambda e: -e["size_kb"], "name": lambda e: e["name"]}[a.sort]
    rows = sorted(rows, key=key)
    print(f"{len(rows)} 个仓库（按 {a.sort} 排序）\n")
    print(pad("#", 4) + pad("仓库", 42) + pad("PPT", 6) + pad("PDF", 6) + pad("星", 7) + "分类")
    print("-" * 106)
    for e in rows[:a.top]:
        print(pad(e["id"], 4) + pad(trunc(e["name"], 40), 42) + pad(e["n_ppt"], 6)
              + pad(e["n_pdf"], 6) + pad(e["stars"], 7) + trunc(f"{e['cat1']}/{e['cat2']}", 34))


def cmd_repo(a):
    e = repo_by_id(int(a.key)) if a.key.isdigit() else find_repo(a.key)
    if not e:
        die(f"目录里没有「{a.key}」。用 find 或 repos 先定位。", 4)
    print(f"#{e['id']} {e['name']}")
    print("=" * 78)
    print(f"分类      {e['cat1']} / {e['cat2']}")
    print(f"学段      {e['stage']}")
    print(f"规模      PPT {e['n_ppt']} 个（{human(e['ppt_bytes'])}）｜PDF {e['n_pdf']} 个"
          f"｜全仓文件 {e['n_files']} 个｜仓库 {e['size_kb']/1024:.1f} MB")
    print(f"热度      ★{e['stars']}　最近推送 {e['pushed']}　主语言 {e['lang'] or '-'}"
          + ("　[已归档]" if e["archived"] else ""))
    if e.get("tags"):
        print(f"标签      {'、'.join(e['tags'])}")
    if e.get("desc"):
        print(f"说明      {e['desc']}")
    print(f"地址      https://github.com/{e['name']}")
    if e.get("dirs"):
        print("\n主要目录  " + "　".join(f"{d}({n})" for d, n in e["dirs"]))
    print(f"\nPPT 文件清单（目录内索引 {len(e['ppt'])}/{e['n_ppt']} 条，按大小降序前 15）：")
    for p, s in sorted(e["ppt"], key=lambda x: -x[1])[:15]:
        print(f"  {pad(human(s), 9)}{p}")
    if e["n_ppt"] > len(e["ppt"]):
        print(f"  … 其余 {e['n_ppt'] - len(e['ppt'])} 个未随包索引，用 files --live 联网取全量")
    print(f"\n看全部：python3 scripts/ck.py files #{e['id']}")
    print(f"下载一个：python3 scripts/ck.py fetch #{e['id']} \"<上面的路径>\"")


def cmd_files(a):
    e = repo_by_id(int(a.key)) if a.key.isdigit() else find_repo(a.key)
    if not e:
        die(f"目录里没有「{a.key}」。", 4)
    paths = [(p, s) for p, s in e.get("ppt", [])]
    note = ""
    if a.live:
        live = fetch_tree(e["name"], e.get("branch") or "main", refresh=a.refresh)
        if live:
            paths = live
            note = "（联网实时）"
        else:
            note = "（联网失败，退回包内索引）"
    elif e["n_ppt"] > len(paths):
        note = f"（包内索引 {len(paths)}/{e['n_ppt']}，加 --live 联网取全量）"

    if a.grep:
        g = a.grep.lower()
        paths = [(p, s) for p, s in paths if g in p.lower()]
    if a.ext:
        exts = tuple("." + x.strip().lstrip(".").lower() for x in a.ext.split(","))
        paths = [(p, s) for p, s in paths if p.lower().endswith(exts)]
    if not paths:
        die(f"{e['name']} 里没有匹配的文件（--grep {a.grep or '-'} / --ext {a.ext or '-'}）", 3)
    if a.json:
        print(json.dumps([{"path": p, "size": s} for p, s in paths[:a.limit]],
                         ensure_ascii=False, indent=1))
        return
    print(f"{e['name']} —— {len(paths)} 个文件{note}\n")
    for p, s in sorted(paths, key=lambda x: x[0])[:a.limit]:
        flag = "  ⚠LFS" if 0 < s < 2048 else ""
        print(f"  {pad(human(s), 9)}{p}{flag}")
    if any(0 < s < 2048 for _, s in paths):
        print("\n  提示：标 ⚠LFS 的文件不足 2KB，多为 Git LFS 指针或占位文件；"
              "直接下载会得到指针文本，请用 link 打开仓库页取原件。")
    if len(paths) > a.limit:
        print(f"  … 还有 {len(paths) - a.limit} 个，用 --limit 调整")


def cmd_link(a):
    e = repo_by_id(int(a.repo)) if a.repo.isdigit() else find_repo(a.repo)
    if not e:
        die(f"目录里没有「{a.repo}」。", 4)
    br = e.get("branch") or "main"
    if a.path:
        p = urllib.parse.quote(a.path)
        print(f"网页预览  https://github.com/{e['name']}/blob/{br}/{a.path}")
        print(f"原始下载  " + RAW.format(repo=e["name"], branch=br, path=p))
        print(f"镜像下载  " + PROXY.format(repo=e["name"], branch=br, path=p))
    else:
        print(f"仓库主页  https://github.com/{e['name']}")
        print(f"打包下载  https://codeload.github.com/{e['name']}/tar.gz/refs/heads/{br}")


def cmd_fetch(a):
    e = repo_by_id(int(a.repo)) if a.repo.isdigit() else find_repo(a.repo)
    if not e:
        die(f"目录里没有「{a.repo}」。", 4)
    br = e.get("branch") or "main"
    outdir = a.out or "."
    os.makedirs(outdir, exist_ok=True)
    if a.all:
        paths = [(p, s) for p, s in e.get("ppt", [])]
        if a.match:
            paths = [(p, s) for p, s in paths if a.match.lower() in p.lower()]
        if not paths:
            die(f"{e['name']} 中没有匹配 --match {a.match or ''} 的文件", 3)
        budget = int(a.max_mb * 1024 * 1024)
        picked, acc = [], 0
        for p, s in sorted(paths, key=lambda x: x[1]):
            if acc + s > budget:
                continue
            picked.append(p)
            acc += s
        print(f"批量下载 {len(picked)} 个文件（合计约 {human(acc)}，上限 {a.max_mb}MB）", file=sys.stderr)
        ok = 0
        for p in picked:
            if download(e["name"], br, p, outdir, a.channel):
                ok += 1
        print(f"完成 {ok}/{len(picked)}，目录：{os.path.abspath(outdir)}")
        return
    if not a.path:
        die("需要给出文件路径（见 files 输出）。批量下载请加 --all。", 3)
    ok = download(e["name"], br, a.path, outdir, a.channel)
    if not ok:
        raise SystemExit(5)


def download(repo, branch, path, outdir, channel="auto"):
    dest = os.path.join(outdir, os.path.basename(path))
    base = os.path.basename(dest)
    i = 1
    while os.path.exists(dest):
        stem, ext = os.path.splitext(base)
        dest = os.path.join(outdir, f"{stem}_{i}{ext}")
        i += 1
    urls = []
    if channel in ("auto", "raw"):
        urls.append(("官方源", RAW.format(repo=repo, branch=branch, path=urllib.parse.quote(path))))
    if channel in ("auto", "proxy"):
        urls.append(("镜像", PROXY.format(repo=repo, branch=branch, path=urllib.parse.quote(path))))
    for name, u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=90) as r:
                data = r.read()
            if len(data) < 1024:
                print(f"  跳过（响应过小，疑似错误页）：{name} {path}", file=sys.stderr)
                continue
            with open(dest, "wb") as f:
                f.write(data)
            print(f"  ✓ {human(len(data))}  {os.path.relpath(dest)}  [{name}]")
            return True
        except Exception as ex:
            print(f"  通道失败 {name}：{str(ex)[:80]}", file=sys.stderr)
    print(f"  ✗ {path} 下载失败（两个通道均不可用）", file=sys.stderr)
    return False


def fetch_tree(repo, branch="main", refresh=False):
    """联网取实时文件树，缓存到 ~/.all-courseware/trees。返回 PPT/PDF 路径列表。"""
    cf = os.path.join(cache_dir(), repo.replace("/", "__") + ".json")
    if os.path.exists(cf) and not refresh:
        try:
            d = json.load(open(cf, encoding="utf-8"))
            return [(x[0], x[1]) for x in d]
        except Exception:
            pass
    url = API_TREE.format(repo=repo, branch=branch)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                  "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception as ex:
        print(f"联网取树失败（{str(ex)[:70]}）；GitHub 匿名 API 限 60 次/小时，"
              f"可设置 GITHUB_TOKEN 提升额度", file=sys.stderr)
        return None
    out = []
    for t in d.get("tree") or []:
        if t.get("type") != "blob":
            continue
        low = t["path"].lower()
        if low.endswith(PPT_EXT) or low.endswith(PDF_EXT):
            out.append([t["path"], t.get("size") or 0])
    if not out:
        return None
    try:
        json.dump(out, open(cf, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception:
        pass
    return [(p, s) for p, s in out]


def cmd_tree(a):
    e = repo_by_id(int(a.repo)) if a.repo.isdigit() else find_repo(a.repo)
    if not e:
        die(f"目录里没有「{a.repo}」。", 4)
    got = fetch_tree(e["name"], e.get("branch") or "main", refresh=a.refresh)
    if got is None:
        raise SystemExit(6)
    print(f"{e['name']} 实时文件树：{len(got)} 个 PPT/PDF\n")
    for p, s in sorted(got, key=lambda x: x[0])[:a.limit]:
        print(f"  {pad(human(s), 9)}{p}")


def cmd_stats(a):
    m = meta()
    print("全课件库概况")
    print("=" * 60)
    print(f"数据快照    {m['generated']}")
    print(f"收录仓库    {m['n_repo']} 个（{m['n_cat1']} 个一级分类 / {m['n_cat2']} 个二级分类）")
    print(f"PPT 文件    {m['n_ppt']} 个，合计 {human(m['ppt_bytes'])}")
    print(f"PDF 讲义    {m['n_pdf']} 个")
    gap = m["n_ppt"] - m["n_indexed_paths"]
    print(f"随包索引    {m['n_indexed_paths']} 条文件路径"
          + (f"（另 {gap} 条用 files --live 取）" if gap > 0 else "（全量，离线可查）"))
    print(f"数据来源    {m['source']}")
    print("\n一级分类分布：")
    for c in tree():
        bar = "█" * max(1, int(28 * c["n_ppt"] / max(1, m["n_ppt"])))
        print(f"  {pad(c['cat1'], 14)}{pad(c['n_repo'], 5)} 库 {pad(c['n_ppt'], 7)} PPT  {bar}")
    big = sorted(catalog(), key=lambda e: -e["n_ppt"])[:5]
    print("\nPPT 最多的 5 个仓库：")
    for e in big:
        print(f"  #{e['id']:<4}{pad(trunc(e['name'], 44), 46)}{pad(e['n_ppt'], 6)} {e['cat2']}")


def cmd_selftest(a):
    """自检：数据完整性、容器可读、检索可命中、CLI 冒烟。"""
    import subprocess
    ok = fail = 0

    def chk(name, cond, extra=""):
        nonlocal ok, fail
        if cond:
            ok += 1
            print(f"  PASS  {name}" + (f"  {extra}" if extra else ""))
        else:
            fail += 1
            print(f"  FAIL  {name}" + (f"  {extra}" if extra else ""))

    print("【1】数据层")
    cat, tr, mt = catalog(), tree(), meta()
    chk("catalog 可加载", isinstance(cat, list) and len(cat) > 50, f"{len(cat)} 条")
    chk("tree 可加载", isinstance(tr, list) and len(tr) > 0, f"{len(tr)} 个一级分类")
    chk("meta 字段齐全", all(k in mt for k in
                             ("n_repo", "n_ppt", "n_cat1", "n_cat2", "generated", "source")))
    chk("仓库数一致", mt["n_repo"] == len(cat), f"{mt['n_repo']} vs {len(cat)}")
    chk("PPT 总数一致", mt["n_ppt"] == sum(e["n_ppt"] for e in cat))
    chk("分类树覆盖全部仓库",
        sum(c["n_repo"] for c in tr) == len(cat),
        f"{sum(c['n_repo'] for c in tr)} vs {len(cat)}")
    chk("分类树 PPT 数一致", sum(c["n_ppt"] for c in tr) == mt["n_ppt"])
    chk("每条都有分类与名称",
        all(e.get("cat1") and e.get("cat2") and e.get("name") for e in cat))
    chk("id 唯一递增", [e["id"] for e in cat] == list(range(1, len(cat) + 1)))
    chk("无空仓库（n_ppt≥1）", all(e["n_ppt"] >= 1 for e in cat))

    print("【2】体积预算")
    total = 0
    for fn in ("catalog.json", "tree.json", "meta.json"):
        p = os.path.join(DATA, fn)
        sz = os.path.getsize(p)
        total += sz
        load_json_any(p) if fn != "meta.json" else json.load(open(p, encoding="utf-8"))
        print(f"        {fn:<14}{human(sz):>9}")
    chk("数据层 < 10MB 发布红线", total < 10_000_000, f"{human(total)}")

    print("【3】检索能力")
    for kw, want in (("操作系统", 1), ("线性代数", 1), ("课件", 1), ("英语", 1)):
        n = sum(1 for e in cat if score_entry(e, [kw])[0] > 0)
        chk(f"关键词「{kw}」有命中", n >= want, f"{n} 个仓库")
    e0 = cat[0]
    chk("仓库可按名定位", find_repo(e0["name"]) is not None, e0["name"])
    chk("仓库可按序号定位", repo_by_id(e0["id"]) is not None)
    chk("文件索引非空", sum(len(e["ppt"]) for e in cat) > 1000,
        f"{sum(len(e['ppt']) for e in cat)} 条")
    chk("索引路径都是 PPT 类",
        all(p.lower().endswith(PPT_EXT) for e in cat for p, _ in e["ppt"]))
    chk("文件大小为正",
        all(s > 0 for e in cat for _, s in e["ppt"]))

    print("【4】CLI 冒烟（子进程真跑）")
    py = sys.executable
    cli = os.path.join(HERE, "ck.py")
    cases = [
        (["stats"], True),
        (["browse"], True),
        (["browse", tr[0]["cat1"]], True),
        (["find", "操作系统", "--top", "3"], True),
        (["repos", "--top", "3"], True),
        (["files", str(cat[0]["id"]), "--limit", "2"], True),
        (["repo", "不存在的仓库xyz"], False),
        (["find", "zzzz不存在zzzz"], False),
    ]
    for argv, should_ok in cases:
        p = subprocess.run([py, cli, *argv], capture_output=True, text=True)
        bad = "Traceback" in (p.stderr or "")
        chk("ck.py " + " ".join(argv), (p.returncode == 0) == should_ok and not bad,
            "" if not bad else "出现 Traceback")

    print(f"\n{'全部通过' if fail == 0 else '存在失败'}：{ok} 通过 / {fail} 失败")
    raise SystemExit(0 if fail == 0 else 1)


# ---------------------------------------------------------------- 入口
def main():
    ap = argparse.ArgumentParser(
        prog="ck.py", description="全课件 —— GitHub 课件/PPT 资源检索")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("find", help="关键词检索仓库（多词 AND 相关度排序）")
    p.add_argument("kw", nargs="+")
    p.add_argument("--top", type=int, default=15)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_find)

    p = sub.add_parser("browse", help="分类浏览")
    p.add_argument("cat1", nargs="?", default="")
    p.add_argument("cat2", nargs="?", default="")
    p.add_argument("--top", type=int, default=30)
    p.set_defaults(fn=cmd_browse)

    p = sub.add_parser("repos", help="按分类/排序列出仓库")
    p.add_argument("--cat", default="")
    p.add_argument("--stage", default="")
    p.add_argument("--sort", default="ppt", choices=["ppt", "stars", "size", "name"])
    p.add_argument("--top", type=int, default=40)
    p.set_defaults(fn=cmd_repos)

    p = sub.add_parser("repo", help="仓库详情")
    p.add_argument("key")
    p.set_defaults(fn=cmd_repo)

    p = sub.add_parser("files", help="列仓库内 PPT/PDF 文件")
    p.add_argument("key")
    p.add_argument("--grep", default="")
    p.add_argument("--ext", default="")
    p.add_argument("--limit", type=int, default=60)
    p.add_argument("--live", action="store_true", help="联网取全量（GitHub 匿名限额 60 次/小时）")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_files)

    p = sub.add_parser("link", help="生成网页/下载链接")
    p.add_argument("repo")
    p.add_argument("path", nargs="?", default="")
    p.set_defaults(fn=cmd_link)

    p = sub.add_parser("fetch", help="下载文件")
    p.add_argument("repo")
    p.add_argument("path", nargs="?", default="")
    p.add_argument("-o", "--out", default="")
    p.add_argument("--all", action="store_true", help="批量下载该仓库 PPT")
    p.add_argument("--match", default="", help="批量时按路径关键词过滤")
    p.add_argument("--max-mb", type=float, default=100.0)
    p.add_argument("--channel", default="auto", choices=["auto", "raw", "proxy"])
    p.set_defaults(fn=cmd_fetch)

    p = sub.add_parser("tree", help="联网取实时文件树")
    p.add_argument("repo")
    p.add_argument("--limit", type=int, default=80)
    p.add_argument("--refresh", action="store_true")
    p.set_defaults(fn=cmd_tree)

    p = sub.add_parser("stats", help="全库统计")
    p.set_defaults(fn=cmd_stats)

    p = sub.add_parser("selftest", help="自检")
    p.set_defaults(fn=cmd_selftest)

    a = ap.parse_args()
    if not getattr(a, "fn", None):
        ap.print_help()
        return
    a.fn(a)


if __name__ == "__main__":
    main()
