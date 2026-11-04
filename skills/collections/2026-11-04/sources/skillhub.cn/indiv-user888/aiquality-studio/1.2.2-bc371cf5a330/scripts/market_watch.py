# -*- coding: utf-8 -*-
"""market_watch.py —— 同类技能市场巡检（技能自升级机制）

做什么：
    1. 按 watch_keywords 在 SkillHub 市场搜索同类技能（GET /api/v1/search?q=...）
    2. 逐个取详情下载量（GET /api/v1/skills/<publicSlug>）
    3. 与 data/baseline.json（上次快照）对比，产出三张清单：
       - 新上榜：baseline 里没有、现在有（重点看转化打法）
       - 增长快：下载量环比涨幅 ≥ 50%（研究它为什么涨）
       - 我的位置：aiquality-studio 当前排名与差距
    4. 输出 MARKET_WATCH.md 报告 + 升级建议（按 references/self-upgrade.md 规则）

用法：
    python market_watch.py                     # 巡检并出报告
    python market_watch.py --update-baseline   # 巡检后把本次快照存为新基线
    python market_watch.py --json out.json     # 同时输出机器可读结果

无第三方依赖（纯标准库）。接口失败自动重试 2 次。
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

SEARCH_URL = "https://api.skillhub.cn/api/v1/search"
DETAIL_URL = "https://api.skillhub.cn/api/v1/skills/"
HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.normpath(os.path.join(HERE, ".."))
BASELINE = os.path.join(PKG, "data", "baseline.json")
REPORT = os.path.join(PKG, "local-extras", "MARKET_WATCH.md")
ME = "aiquality-studio"

KEYWORDS = ["check", "verify", "qa", "quality check", "audit", "review", "校验", "自检", "质检",
            "reviewer", "validator", "交付", "引用核查", "参考文献", "拼写", "校对",
            "投标", "招标", "财务报表", "pre-delivery", "lint"]
# 相关度过滤：搜索接口对部分关键词会混入热榜结果，必须按文本二次过滤
RELEVANT = re.compile(r"verif|check|校验|自检|质检|质量|audit|review|lint|validat|核对|审查|把关", re.I)


def fetch(url, timeout=10, retries=2):
    last = None
    for _ in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                       "User-Agent": "aiquality-studio-market-watch/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5)
    raise RuntimeError(f"请求失败 {url}: {last}")


def search_keyword(kw, limit=30):
    q = urllib.parse.quote(kw)
    d = fetch(f"{SEARCH_URL}?q={q}&limit={limit}")
    out = {}
    for item in d.get("results", []) or []:
        slug = (item.get("slug") or "").strip()
        if not slug:
            continue
        name = item.get("displayName") or item.get("name") or ""
        # 相关度判断只看 slug 与名称：描述里"提到"word 的泛技能不算同类
        if RELEVANT.search(f"{slug} {name}"):
            out[slug] = {"name": name or slug,
                         "summary": (item.get("summary") or item.get("description") or "")[:200]}
    return out


def detail_downloads(public_slug):
    d = fetch(DETAIL_URL + urllib.parse.quote(public_slug))
    sk = d.get("skill", {}) or {}
    st = sk.get("stats", {}) or {}
    return {"downloads": st.get("downloads", 0) or 0,
            "name": sk.get("displayName") or public_slug,
            "summary": (sk.get("summary") or "")[:200],
            "version": (d.get("latestVersion") or {}).get("version", "")}


def scan():
    pool = {}
    for kw in KEYWORDS:
        try:
            for slug, meta in search_keyword(kw).items():
                if slug not in pool:
                    pool[slug] = meta
        except Exception as e:  # noqa: BLE001
            print(f"WARN 关键词 {kw!r} 搜索失败: {e}", file=sys.stderr)
    rows = []
    for i, (slug, meta) in enumerate(sorted(pool.items())):
        parts = slug.replace("@", "").split("/", 1)
        pub = parts[1] if len(parts) == 2 else parts[0]
        try:
            d = detail_downloads(pub)
            d["slug"] = slug
            rows.append(d)
        except Exception as e:  # noqa: BLE001
            print(f"WARN 详情失败 {slug}: {e}", file=sys.stderr)
        if i % 20 == 19:
            time.sleep(0.4)
    rows.sort(key=lambda x: -x["downloads"])
    return rows


def diff(baseline, current):
    base_map = {b["slug"]: b for b in baseline}
    new_entries, grown = [], []
    for c in current:
        b = base_map.get(c["slug"])
        if not b:
            new_entries.append(c)
        else:
            old = b.get("downloads", 0) or 0
            if old > 0 and (c["downloads"] - old) / old >= 0.5:
                c = dict(c, old_downloads=old,
                         growth=(c["downloads"] - old) / old)
                grown.append(c)
    my = next((c for c in current if ME in c["slug"]), None)
    better = [c for c in current
              if c["downloads"] > (my["downloads"] if my else 0)]
    return new_entries, grown, my, better


def write_report(rows, new_entries, grown, my, better, out_path):
    lines = ["# 质检/校验类技能市场巡检报告", "",
             f"生成时间：{time.strftime('%Y-%m-%d %H:%M')}（本地自动巡检）", "",
             f"## 市场总量：扫描到 {len(rows)} 个相关技能", "",
             "## 下载量 Top15", "",
             "| # | 下载量 | 技能 | slug |", "|---|---|---|---|"]
    for i, r in enumerate(rows[:15], 1):
        lines.append(f"| {i} | {r['downloads']:,} | {r['name']} | {r['slug']} |")
    lines += ["", f"## 新上榜（{len(new_entries)} 个，重点研究其打法）", ""]
    for r in new_entries[:10]:
        lines.append(f"- **{r['name']}**（{r['slug']}）{r['downloads']:,} 下载 — {(r['summary'] or '')[:80]}")
    if not new_entries:
        lines.append("- 无")
    lines += ["", f"## 增长 ≥50%（{len(grown)} 个，拆解增长原因）", ""]
    for r in grown[:10]:
        lines.append(f"- **{r['name']}**（{r['slug']}）{r.get('old_downloads', 0):,} → "
                     f"{r['downloads']:,}（+{r['growth']:.0%}）")
    if not grown:
        lines.append("- 无")
    if my:
        lines += ["", "## 我的位置", "",
                  f"- aiquality-studio：{my['downloads']:,} 下载，"
                  f"排第 {len(better) + 1} 名（前面还有 {len(better)} 个）", "",
                  "### 赶超目标（前 3 名差距）", ""]
        for b in better[:3]:
            lines.append(f"- {b['name']}：{b['downloads']:,}（差距 {b['downloads'] - my['downloads']:,}）")
    lines += ["", "## 升级建议（按 references/self-upgrade.md 规则执行）", ""]
    if new_entries:
        lines.append("1. 逐个阅读「新上榜」技能的 SKILL.md：吸收新触发词、新场景说法，补进 description")
    if grown:
        lines.append("2. 拆解「增长快」技能的功能点：若具备我们没有的转换能力（如 OCR、加密支持、批量命名），评估引入")
    lines += ["3. 下载量是硬指标：若本次 Top10 里有我们没覆盖的触发词/场景，改 SKILL.md 的 description 并 bump version 重新发布",
              "4. 功能升级后跑一遍测试闸门（make_demo.py → gate 坏样本/好样本 → 类型识别）再发布"]
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_path


def main(argv=None):
    ap = argparse.ArgumentParser(description="同类技能市场巡检")
    ap.add_argument("--update-baseline", action="store_true",
                    help="把本次扫描结果存为新基线")
    ap.add_argument("--json", dest="json_out", help="机器可读结果输出路径")
    ap.add_argument("--report", default=REPORT)
    args = ap.parse_args(argv)

    print("扫描市场关键词：", KEYWORDS)
    rows = scan()
    print(f"共 {len(rows)} 个相关技能")
    baseline = []
    if os.path.isfile(BASELINE):
        with open(BASELINE, encoding="utf-8") as f:
            baseline = json.load(f)
    new_entries, grown, my, better = diff(baseline, rows)
    rp = write_report(rows, new_entries, grown, my, better, args.report)
    print("报告已写入:", rp)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"rows": rows, "new": new_entries, "grown": grown,
                       "me": my}, f, ensure_ascii=False, indent=2)
    if args.update_baseline:
        with open(BASELINE, "w", encoding="utf-8") as f:
            json.dump([{"slug": r["slug"], "downloads": r["downloads"],
                        "name": r["name"]} for r in rows],
                      f, ensure_ascii=False, indent=2)
        print("基线已更新:", BASELINE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
