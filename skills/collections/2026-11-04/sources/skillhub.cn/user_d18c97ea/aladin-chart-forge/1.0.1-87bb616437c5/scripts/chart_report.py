#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
aladin-chart-forge :: chart_report.py
第 3 步 · 报告：读取 build.json，产出四件套
  - chart_dashboard.html  自包含 HTML 看板（评分环 + 全部图表 + 数据表 + 体检 + 选型建议）
  - chart_N_<type>.svg     每张图独立可嵌入 PPT/文档 的矢量文件
  - chart_data.csv         UTF-8-SIG 数据矩阵（Excel 直开）
  - chart_profile.csv      列级体检表（UTF-8-SIG）

纯标准库，离线可跑；确定性（同输入同输出，不含时间戳）。

退出码：0 = 成功；2 = 缺 build / 解析失败。
"""
import argparse
import csv
import json
import os
import sys

GRADE_COLOR = {"A": "#009E73", "B": "#56B4E9", "C": "#E69F00", "D": "#D55E00"}


def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        if v == int(v):
            return str(int(v))
        return ("%.2f" % v).rstrip("0").rstrip(".")
    return str(v)


def score_ring(value, grade):
    color = GRADE_COLOR.get(grade, "#999999")
    r = 52
    circ = 2 * 3.1415926 * r
    dash = circ * value / 100
    return (
        '<svg width="140" height="140" viewBox="0 0 140 140">'
        '<circle cx="70" cy="70" r="%d" fill="none" stroke="#eee" stroke-width="12"/>' % r +
        '<circle cx="70" cy="70" r="%d" fill="none" stroke="%s" stroke-width="12" '
        'stroke-linecap="round" stroke-dasharray="%.1f %.1f" transform="rotate(-90 70 70)"/>'
        % (r, color, dash, circ - dash) +
        '<text x="70" y="64" text-anchor="middle" font-size="30" font-weight="700" fill="%s">%d</text>'
        % (color, value) +
        '<text x="70" y="88" text-anchor="middle" font-size="14" fill="#666">等级 %s</text>'
        '</svg>')


def build_html(build, title):
    sc = build["score"]
    charts = build["charts"]
    prof = build["profile"]
    recs = build["recommendations"]
    irs = build["ir_summary"]

    # 图表卡片
    cards = []
    for c in charts:
        cards.append(
            '<div class="card"><div class="ctitle">%s <span class="ctag">%s</span></div>'
            '<div class="reason">%s</div><div class="chart">%s</div></div>'
            % (esc(c["title"]), esc(c["type"]), esc(c["reason"]), c["svg"]))
    cards_html = "\n".join(cards)

    # 选型建议
    rec_rows = "".join(
        '<tr><td>%d</td><td><b>%s</b></td><td>%s</td><td>%s</td></tr>'
        % (i + 1, esc(r["type"]), esc(r["title"]), esc(r["reason"]))
        for i, r in enumerate(recs))

    # 体检表
    prof_rows = []
    for p in prof:
        if p["dtype"] == "num":
            prof_rows.append(
                '<tr><td>%s</td><td>数值</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>'
                '<td>%s</td><td>%s</td><td>%d</td></tr>'
                % (esc(p["name"]), p["missing"], p["missing_pct"], fmt(p.get("min")),
                   fmt(p.get("max")), fmt(round(p.get("mean", 0), 2)), fmt(round(p.get("std", 0), 2)),
                   len(p.get("outliers", []))))
        else:
            top = "、".join("%s×%d" % (esc(k), v) for k, v in p.get("top", [])[:3])
            prof_rows.append(
                '<tr><td>%s</td><td>文本</td><td>%s</td><td>%s</td><td>%s</td>'
                '<td colspan="3">%s</td></tr>'
                % (esc(p["name"]), p["missing"], p["missing_pct"], p["distinct"], esc(top)))
    prof_html = "\n".join(prof_rows)

    # 问题清单
    issues = sc.get("issues", [])
    if issues:
        issue_html = "".join('<li class="%s">[%s] %s</li>' % (esc(i["level"]), esc(i["level"]), esc(i["msg"])) for i in issues)
    else:
        issue_html = '<li class="ok">未发现明显数据质量问题</li>'

    # 数据表
    dm = build["data_matrix"]
    cols = dm["columns"]
    thead = "".join("<th>%s</th>" % esc(c) for c in cols)
    tbody = []
    for row in dm["rows"]:
        tbody.append("<tr>" + "".join("<td>%s</td>" % esc(fmt(v) if isinstance(v, float) else v) for v in row) + "</tr>")
    table_html = "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (thead, "\n".join(tbody))

    html = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<style>
*{{box-sizing:border-box}}
body{{font-family:Segoe UI,'Microsoft YaHei',sans-serif;margin:0;background:#f5f6f8;color:#222}}
.wrap{{max-width:1100px;margin:0 auto;padding:24px}}
header{{background:linear-gradient(135deg,#0072B2,#009E73);color:#fff;padding:22px 26px;border-radius:12px}}
header h1{{margin:0 0 6px;font-size:22px}}
header .sub{{opacity:.92;font-size:13px}}
.kpis{{display:flex;gap:16px;margin:18px 0;flex-wrap:wrap}}
.kpi{{background:#fff;border-radius:10px;padding:14px 18px;flex:1;min-width:140px;box-shadow:0 1px 3px rgba(0,0,0,.08)}}
.kpi .n{{font-size:24px;font-weight:700;color:#0072B2}}
.kpi .l{{font-size:12px;color:#777;margin-top:4px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:16px;margin-top:8px}}
.card{{background:#fff;border-radius:10px;padding:14px;box-shadow:0 1px 3px rgba(0,0,0,.08)}}
.ctitle{{font-weight:600;font-size:14px;margin-bottom:2px}}
.ctag{{font-size:11px;background:#eef4fb;color:#0072B2;padding:1px 7px;border-radius:8px;margin-left:6px}}
.reason{{font-size:12px;color:#888;margin-bottom:8px}}
.chart svg{{width:100%%;height:auto}}
section{{background:#fff;border-radius:10px;padding:18px 20px;margin:16px 0;box-shadow:0 1px 3px rgba(0,0,0,.08)}}
section h2{{font-size:16px;margin:0 0 12px;color:#0072B2}}
table{{border-collapse:collapse;width:100%%;font-size:12px}}
th,td{{border:1px solid #e3e6ea;padding:6px 8px;text-align:left}}
th{{background:#f0f4f8}}
table td{{max-width:160px;overflow:hidden;text-overflow:ellipsis}}
.data-tbl{{max-height:320px;overflow:auto}}
ul.issues{{margin:0;padding-left:18px}}
li.P0{{color:#D55E00;font-weight:600}}
li.P1{{color:#E69F00;font-weight:600}}
li.P2{{color:#777}}
li.ok{{color:#009E73;list-style:none;margin-left:-18px}}
footer{{text-align:center;color:#999;font-size:12px;margin:20px 0}}
</style></head>
<body><div class="wrap">
<header><h1>%s</h1><div class="sub">阿拉丁·智能图表数据可视化工坊 · 纯本地零依赖 · 数据不出本机</div></header>
<div class="kpis">
  <div class="kpi"><div class="n">%d</div><div class="l">生成图表</div></div>
  <div class="kpi"><div class="n">%d×%d</div><div class="l">数据规模(行×列)</div></div>
  <div class="kpi"><div class="n">%s</div><div class="l">数据形态</div></div>
  <div class="kpi" style="display:flex;align-items:center;gap:10px"><div>%s</div><div><div style="font-size:12px;color:#777">数据质量</div></div></div>
</div>
<section><h2>📊 图表看板</h2><div class="grid">%s</div></section>
<section><h2>🧭 智能图表选型建议</h2>
<table><thead><tr><th>优先级</th><th>图表类型</th><th>标题</th><th>推荐理由</th></tr></thead><tbody>%s</tbody></table></section>
<section><h2>🔍 数据体检</h2>
<table><thead><tr><th>列</th><th>类型</th><th>缺失数</th><th>缺失率%%</th><th>最小</th><th>最大</th><th>均值</th><th>标准差</th><th>异常值</th></tr></thead><tbody>%s</tbody></table>
<div style="margin-top:10px"><b>问题清单：</b><ul class="issues">%s</ul></div></section>
<section><h2>📋 原始数据</h2><div class="data-tbl">%s</div></section>
<footer>由阿拉丁(aladin)出品 · 阿拉丁·智能图表数据可视化工坊 生成 · 报告纯本地生成，数据未上传</footer>
</div></body></html>""" % (
        esc(title), esc(title), len(charts), irs["row_count"], irs["col_count"],
        esc(build["shape"]), score_ring(sc["value"], sc["grade"]),
        cards_html, rec_rows, prof_html, issue_html, table_html)
    return html


def main():
    ap = argparse.ArgumentParser(description="aladin-chart-forge 报告")
    ap.add_argument("--build", required=True, help="build JSON 路径")
    ap.add_argument("--outdir", required=True, help="输出目录")
    ap.add_argument("--title", default="数据可视化报告", help="报告标题")
    args = ap.parse_args()

    try:
        build = json.load(open(args.build, encoding="utf-8"))
    except Exception as e:
        sys.stderr.write("错误：读取 build 失败 - %s\n" % e)
        return 2

    os.makedirs(args.outdir, exist_ok=True)
    html = build_html(build, args.title)
    html_path = os.path.join(args.outdir, "chart_dashboard.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)

    # 独立 SVG
    for c in build["charts"]:
        svg_path = os.path.join(args.outdir, "%s.svg" % c["id"])
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(c["svg"])

    # 数据矩阵 CSV (utf-8-sig)
    dm = build["data_matrix"]
    csv_path = os.path.join(args.outdir, "chart_data.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(dm["columns"])
        for row in dm["rows"]:
            w.writerow([fmt(v) if isinstance(v, float) else v for v in row])

    # 体检 CSV
    prof = build["profile"]
    prof_path = os.path.join(args.outdir, "chart_profile.csv")
    with open(prof_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["列", "类型", "缺失数", "缺失率%", "最小", "最大", "均值", "标准差", "异常值数", "去重数"])
        for p in prof:
            if p["dtype"] == "num":
                w.writerow([p["name"], "num", p["missing"], p["missing_pct"],
                            fmt(p.get("min")), fmt(p.get("max")),
                            fmt(round(p.get("mean", 0), 2)), fmt(round(p.get("std", 0), 2)),
                            len(p.get("outliers", [])), ""])
            else:
                w.writerow([p["name"], "str", p["missing"], p["missing_pct"],
                            "", "", "", "", "", p.get("distinct", "")])

    print("报告已生成：")
    print("  " + html_path)
    print("  SVG 图 %d 张，数据矩阵 %s，体检表 %s" % (len(build["charts"]), csv_path, prof_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
