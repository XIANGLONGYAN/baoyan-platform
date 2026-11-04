#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
knowledge_report.py —— 阿拉丁·个人知识库工作台 · 交付报告层
把 build.json（aladin.kb-build/v1）渲染为可交付三件套：
  - kb_dashboard.html  ：知识图谱驾驶舱（健康评分环SVG + 域分布 + 反向链接图 + 笔记卡片 + MOC + 复习卡 + 一键复制）
  - kb_handbook.md     ：知识库手册（MOC导航 + 逐笔记 Zettelkasten 原子卡 + 双向链接 + 渐进式总结 + 间隔复习卡）
  - kb_matrix.csv      ：全量矩阵（utf-8-sig，Excel 直开，含域/评分/门禁/链接数/实体数/原子数）
纯标准库、零依赖、离线可跑。
"""
import argparse
import csv
import json
import os
import sys
import datetime
import html

ESC = html.escape


def score_color(score):
    if score >= 75:
        return "#2e7d32"
    if score >= 50:
        return "#f9a825"
    return "#c62828"


def ring_svg(score, size=120, label="健康分"):
    c = score_color(score)
    r = size / 2 - 10
    circ = 2 * 3.14159 * r
    off = circ * (1 - score / 100)
    return f'''<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}">
<circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" stroke="#e0e0e0" stroke-width="10"/>
<circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" stroke="{c}" stroke-width="10"
  stroke-linecap="round" stroke-dasharray="{circ:.1f}" stroke-dashoffset="{off:.1f}"
  transform="rotate(-90 {size/2} {size/2})"/>
<text x="{size/2}" y="{size/2-4}" text-anchor="middle" font-size="22" fill="{c}" font-weight="bold">{score:.0f}</text>
<text x="{size/2}" y="{size/2+16}" text-anchor="middle" font-size="11" fill="#666">{label}</text>
</svg>'''


def build_html(build):
    notes = build["notes"]
    health = build["health"]
    moc = build["moc"]
    by_id = {n["id"]: n for n in notes}
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    cards = []
    for n in notes:
        ents = "、".join(ESC(d["term"]) for d in n["entities"]["chinese"][:6])
        links_out = ",".join(by_id.get(i, {}).get("title", i) for i in
                              (n["links_out_explicit"] + n["links_out_implicit"])[:8])
        links_in = ",".join(by_id.get(i, {}).get("title", i) for i in n["links_in"][:8])
        atoms = "".join(f"<li>{ESC(a['text'])}</li>" for a in n["atomic_notes"][:4])
        highlight = "".join(f"<li>{ESC(s)}</li>" for s in n["summary"]["layer2_highlights"][:4])
        cards.append(f'''
<div class="note">
  <div class="nhead"><span class="dom dom-{ESC(n['domain'])}">{ESC(n['domain'])}</span>
    <b>{ESC(n['title'])}</b> <span class="meta">{n['id']} · {n['word_count']}字 · {n['atom_count']}原子</span>
    <span class="badge" style="background:{score_color(n['quality_score'])}">{n['quality_score']:.0f} {n['quality_gate']}</span></div>
  <div class="sec"><b>一句话：</b>{ESC(n['summary']['layer4_oneliner'])}</div>
  <div class="sec"><b>关键句：</b><ul>{highlight}</ul></div>
  <div class="sec"><b>Zettelkasten 原子卡：</b><ul>{atoms}</ul></div>
  <div class="sec"><b>实体/关键词：</b>{ents}</div>
  <div class="sec"><b>出链 ▸</b> {ESC(links_out) or '—'} &nbsp; <b>入链 ◂</b> {ESC(links_in) or '—'}</div>
</div>''')

    # 域分布条
    dom_counts = {}
    for n in notes:
        dom_counts[n["domain"]] = dom_counts.get(n["domain"], 0) + 1
    dom_bar = "".join(
        f'<div class="dbar"><span class="dl">{ESC(k)}</span><span class="dv" style="width:{v/max(1,max(dom_counts.values()))*200:.0f}px">{v}</span></div>'
        for k, v in sorted(dom_counts.items(), key=lambda x: -x[1]))

    # MOC by domain
    moc_dom = "".join(
        f'<div class="moc"><h4>{ESC(d)}（{len(ids)}）</h4><ul>' +
        "".join(f"<li><a onclick=\"scrollToTitle('{ESC(by_id[i]['title'])}')\">{ESC(by_id[i]['title'])}</a></li>"
                for i in ids[:15]) + "</ul></div>"
        for d, ids in moc["by_domain"].items())

    # MOC by theme
    moc_theme = "".join(
        f'<div class="moc"><h4>#{ESC(t)}（{len(ids)}篇）</h4><ul>' +
        "".join(f"<li>{ESC(by_id[i]['title'])}</li>" for i in ids[:10]) + "</ul></div>"
        for t, ids in list(moc["by_theme"].items())[:15])

    # review cards
    rcards = "".join(
        f'<div class="rc"><b>[{ESC(c["type"])}] {ESC(c["note_title"])}</b><br><span class="front">{ESC(c["front"])}</span><br><span class="back">{ESC(c["back"])}</span></div>'
        for c in build["review_cards"][:25])

    orphan = "、".join(by_id.get(i, {}).get("title", i) for i in health["orphan_notes"][:10]) or "无"

    return f'''<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>阿拉丁·个人知识库驾驶舱</title>
<style>
*{{box-sizing:border-box}} body{{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:#f5f6f8;color:#1f2329;margin:0}}
.wrap{{max-width:1180px;margin:0 auto;padding:20px}}
header{{background:linear-gradient(135deg,#5b3df5,#8a5cf6);color:#fff;padding:22px 26px;border-radius:14px}}
header h1{{margin:0;font-size:22px}} header p{{margin:6px 0 0;opacity:.9;font-size:13px}}
.kpis{{display:flex;gap:16px;flex-wrap:wrap;margin:18px 0}}
.kpi{{background:#fff;border-radius:12px;padding:14px 18px;flex:1;min-width:150px;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
.kpi .n{{font-size:26px;font-weight:700;color:#5b3df5}} .kpi .l{{font-size:12px;color:#666;margin-top:4px}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.card{{background:#fff;border-radius:12px;padding:16px;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
.card h3{{margin:0 0 12px;font-size:15px;border-left:4px solid #5b3df5;padding-left:8px}}
.dbar{{display:flex;align-items:center;gap:8px;margin:5px 0;font-size:13px}} .dl{{width:80px;color:#444}} .dv{{background:#8a5cf6;height:18px;border-radius:4px;color:#fff;font-size:11px;line-height:18px;padding:0 6px}}
.moc{{background:#faf7ff;border-radius:8px;padding:8px 12px;margin-bottom:8px}} .moc h4{{margin:0 0 6px;font-size:13px;color:#5b3df5}} .moc ul{{margin:0;padding-left:18px;font-size:12px}}
.note{{background:#fff;border-radius:10px;padding:14px 16px;margin-bottom:12px;box-shadow:0 1px 4px rgba(0,0,0,.06);border:1px solid #eee}}
.nhead{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}}
.nhead b{{font-size:15px}} .meta{{font-size:11px;color:#999}} .badge{{color:#fff;font-size:11px;padding:2px 8px;border-radius:10px;margin-left:auto}}
.dom{{font-size:11px;padding:2px 8px;border-radius:10px;background:#eee;color:#555}}
.dom-Project{{background:#e3f2fd;color:#1565c0}} .dom-Area{{background:#e8f5e9;color:#2e7d32}} .dom-Resource{{background:#fff3e0;color:#ef6c00}} .dom-Archive{{background:#f3e5f5;color:#6a1b9a}} .dom-未分类{{background:#eceff1;color:#455a64}}
.sec{{font-size:13px;margin:6px 0;color:#333}} .sec ul{{margin:4px 0 4px 18px;padding:0}} .sec li{{margin:2px 0}}
.rc{{background:#f0f4ff;border-radius:8px;padding:8px 10px;margin-bottom:8px;font-size:12px}} .rc .front{{color:#555}} .rc .back{{color:#1a237e;font-weight:600}}
.copytip{{font-size:12px;color:#2e7d32;margin-top:4px;height:14px}}
footer{{text-align:center;color:#999;font-size:12px;margin:20px 0}}
a{{cursor:pointer;color:#5b3df5}}
</style></head><body><div class="wrap">
<header><h1>🧠 阿拉丁·个人知识库工作台 · 知识图谱驾驶舱</h1>
<p>纯本地离线生成 · 生成时间 {now} · 笔记 {health['note_count']} 篇 · 公司：阿拉丁</p></header>

<div class="kpis">
<div class="kpi"><div class="n">{health['note_count']}</div><div class="l">笔记总数</div></div>
<div class="kpi"><div class="n">{len(health['domain_coverage'])}</div><div class="l">PARA 域覆盖</div></div>
<div class="kpi"><div class="n">{health['avg_outlinks']}</div><div class="l">平均出链/篇</div></div>
<div class="kpi"><div class="n">{health['orphan_count']}</div><div class="l">孤立笔记</div></div>
<div class="kpi"><div class="n">{health['connectivity_score']}</div><div class="l">连通度评分</div></div>
</div>

<div class="grid">
<div class="card"><h3>📊 知识库健康度</h3>{ring_svg(health['connectivity_score'])}<p style="font-size:12px;color:#666">孤立笔记：{ESC(orphan)}</p>
<h3 style="margin-top:14px">🗂 域分布</h3>{dom_bar}</div>
<div class="card"><h3>🗺 MOC 内容地图 · 按域</h3>{moc_dom}</div>
<div class="card"><h3>🏷 MOC 内容地图 · 高频主题</h3>{moc_theme}</div>
<div class="card"><h3>🔁 间隔复习卡（前 25）</h3>{rcards}</div>
</div>

<h3 style="margin:18px 0 10px;font-size:16px">📓 全部笔记（Zettelkasten + 双向链接）</h3>
{"".join(cards)}

<footer>阿拉丁·个人知识库工作台自动生成 · 数据不出本机 · 纯标准库离线运行</footer>
</div>
<script>
function scrollToTitle(t){{var cards=document.querySelectorAll('.note');for(var i=0;i<cards.length;i++){{if(cards[i].innerText.indexOf(t)>=0){{cards[i].scrollIntoView({{behavior:'smooth'}});break;}}}}}}
</script></body></html>'''


def build_md(build, outdir):
    notes = build["notes"]
    moc = build["moc"]
    health = build["health"]
    by_id = {n["id"]: n for n in notes}
    L = []
    L.append("# 阿拉丁·个人知识库手册\n")
    L.append(f"> 生成时间 {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')} · 笔记 {health['note_count']} 篇 · 公司：阿拉丁\n")
    L.append("## 一、MOC 内容地图（按域）")
    for d, ids in moc["by_domain"].items():
        L.append(f"\n### {d}（{len(ids)}）")
        for i in ids:
            L.append(f"- [[{by_id[i]['title']}]] — {by_id[i]['summary']['layer4_oneliner']}")
    L.append("\n## 二、MOC 内容地图（高频主题）")
    for t, ids in list(moc["by_theme"].items())[:20]:
        L.append(f"\n### #{t}（{len(ids)}篇）")
        for i in ids:
            L.append(f"- {by_id[i]['title']}")
    L.append("\n## 三、逐笔记 · Zettelkasten 原子卡 + 双向链接")
    for n in notes:
        L.append(f"\n### [[{n['title']}]] · {n['id']}")
        L.append(f"- **域**：{n['domain']} · **字数**：{n['word_count']} · **评分**：{n['quality_score']:.0f}（{n['quality_gate']}）")
        L.append(f"- **一句话**：{n['summary']['layer4_oneliner']}")
        ents = "、".join(d["term"] for d in n["entities"]["chinese"][:8])
        L.append(f"- **实体/关键词**：{ents}")
        links_out = "、".join(by_id.get(i, {}).get("title", i) for i in (n["links_out_explicit"] + n["links_out_implicit"])[:10]) or "—"
        links_in = "、".join(by_id.get(i, {}).get("title", i) for i in n["links_in"][:10]) or "—"
        L.append(f"- **出链 ▸**：{links_out}")
        L.append(f"- **入链 ◂**：{links_in}")
        L.append(f"- **原子笔记（{n['atom_count']}）**：")
        for a in n["atomic_notes"]:
            L.append(f"  - `{a['id']}` {a['text']}")
    L.append("\n## 四、间隔复习卡")
    for c in build["review_cards"]:
        L.append(f"- **Q**：{c['front']}（{c['note_title']}）\n  - **A**：{c['back']}")
    L.append("\n## 五、知识库健康度")
    L.append(f"- 笔记总数：{health['note_count']} · 域覆盖：{health['domain_coverage']}")
    L.append(f"- 平均出链：{health['avg_outlinks']} · 孤立笔记：{health['orphan_count']} · 连通度：{health['connectivity_score']}")
    return "\n".join(L) + "\n"


def build_csv(build, outdir):
    path = os.path.join(outdir, "kb_matrix.csv")
    by_id = {n["id"]: n for n in build["notes"]}
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["笔记ID", "标题", "PARA域", "字数", "评分", "门禁", "原子数",
                    "出链数", "入链数", "实体数", "一句话摘要"])
        for n in build["notes"]:
            w.writerow([
                n["id"], n["title"], n["domain"], n["word_count"], n["quality_score"],
                n["quality_gate"], n["atom_count"],
                len(n["links_out_explicit"]) + len(n["links_out_implicit"]),
                len(n["links_in"]),
                len(n["entities"]["chinese"]) + len(n["entities"]["english"]),
                n["summary"]["layer4_oneliner"],
            ])
    return path


def main():
    ap = argparse.ArgumentParser(description="knowledge report -> 三件套")
    ap.add_argument("build_path", help="build.json 路径")
    ap.add_argument("--outdir", default="out", help="输出目录")
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)
    build = json.load(open(args.build_path, encoding="utf-8"))

    html_path = os.path.join(args.outdir, "kb_dashboard.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(build_html(build))
    md_path = os.path.join(args.outdir, "kb_handbook.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(build_md(build, args.outdir))
    csv_path = build_csv(build, args.outdir)
    sys.stderr.write(f"[ok] 三件套写出：{html_path} / {md_path} / {csv_path}\n")


if __name__ == "__main__":
    main()
