# -*- coding: utf-8 -*-
"""report.py — 生成单页 HTML 星盘报告

形态与手相/面相技能一致：单文件、无外部依赖、离线可开、可直接发送。
视觉按豆包式：封面页 + 色块卡 + 斑马纹表格 + 合计行高亮 + 大字号。

字号按钮用 `<div class="fontctrl">`（注意是 class 不是 id）——
这正好与 html-to-image-1to1 技能的截图脚本配合：
截图时长图会自动隐藏这个悬浮控件，正常阅读时它照常显示。

用法：
    # 由已排好的 JSON 生成
    python report.py --chart chart.json --out 星盘报告.html

    # 一步到位（内部自动排盘）
    python report.py --date 1990-07-15 --time 14:30 --city 北京 --out 星盘报告.html
"""
from __future__ import annotations

import argparse
import html
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import natal  # noqa: E402
import interpret  # noqa: E402
import forecast  # noqa: E402

FILE_VERSION = "1.1.0"

CSS = """
:root{
  --brand:#4338ca; --brand2:#6366f1; --brand3:#a5b4fc;
  --ink:#1f2937; --muted:#6b7280; --line:#e5e7eb; --bg:#f8fafc;
  --warn:#b45309; --warnbg:#fffbeb; --danger:#b91c1c; --dangerbg:#fef2f2;
  --ok:#047857; --okbg:#ecfdf5;
}
*{box-sizing:border-box;}
html{font-size:16px;}
body{margin:0;background:var(--bg);color:var(--ink);
  font-family:"Microsoft YaHei","PingFang SC","Hiragino Sans GB",sans-serif;
  font-size:1rem;line-height:1.85;}
.wrap{max-width:56rem;margin:0 auto;padding:0 1.5rem 5rem;}
h1{font-size:1.7rem;line-height:1.4;margin:0 0 .6rem;}
h2{font-size:1.42rem;color:var(--brand);margin:2.6rem 0 .9rem;
  padding-left:.7rem;border-left:.35rem solid var(--brand);}
h3{font-size:1.12rem;margin:1.5rem 0 .5rem;color:#312e81;}
p{margin:.6rem 0;font-size:1rem;}
b,strong{color:#111827;}

/* 封面 */
.cover{background:linear-gradient(150deg,#312e81 0%,#4338ca 55%,#6366f1 100%);
  color:#fff;border-radius:0 0 1.4rem 1.4rem;padding:3.2rem 2.4rem 2.6rem;
  margin:0 -1.5rem 2.2rem;}
.cover h1{font-size:2rem;color:#fff;letter-spacing:.04em;}
.cover .sub{color:#c7d2fe;font-size:1.05rem;margin-top:.3rem;}
.cover .kv{margin-top:1.6rem;display:flex;flex-wrap:wrap;gap:.6rem;}
.cover .kv span{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.28);
  border-radius:2rem;padding:.28rem .95rem;font-size:.98rem;}
.cover .headline{margin-top:1.8rem;padding:1.1rem 1.2rem;background:rgba(255,255,255,.13);
  border-left:.3rem solid #c7d2fe;border-radius:.4rem;font-size:1.06rem;line-height:1.8;}

/* 卡片 */
.cards{display:grid;gap:1rem;}
@media(min-width:44rem){.cards.c3{grid-template-columns:repeat(3,1fr);}
  .cards.c2{grid-template-columns:repeat(2,1fr);}}
.card{background:#fff;border:1px solid var(--line);border-radius:.9rem;padding:1.1rem 1.2rem;
  box-shadow:0 1px 3px rgba(15,23,42,.05);}
.card .lab{font-size:.86rem;color:var(--muted);letter-spacing:.08em;}
.card .big{font-size:1.45rem;font-weight:700;color:var(--brand);margin:.25rem 0 .35rem;}
.card .txt{font-size:.98rem;color:#374151;}

/* 色块条 */
.bar-row{display:flex;align-items:center;gap:.7rem;margin:.42rem 0;}
.bar-lab{width:5.2rem;font-size:.96rem;color:#374151;flex:none;}
.bar-track{flex:1;background:#f1f5f9;border-radius:.4rem;height:1.2rem;overflow:hidden;}
.bar-fill{height:100%;background:linear-gradient(90deg,var(--brand),var(--brand2));}
.bar-val{width:2.6rem;text-align:right;font-size:.94rem;color:var(--muted);flex:none;}

/* 表格：斑马纹 */
table{width:100%;border-collapse:collapse;margin:.9rem 0 1.2rem;font-size:.97rem;
  background:#fff;border-radius:.6rem;overflow:hidden;
  box-shadow:0 1px 3px rgba(15,23,42,.05);}
th{background:var(--brand);color:#fff;text-align:left;padding:.62rem .8rem;
  font-weight:600;font-size:.95rem;}
td{padding:.55rem .8rem;border-top:1px solid var(--line);vertical-align:top;}
tbody tr:nth-child(even){background:#f8fafc;}
tbody tr:hover{background:#eef2ff;}
tr.total td{background:#eef2ff;font-weight:700;border-top:2px solid var(--brand3);}

/* 运势：星级 / 窗口卡 / 时间轴 */
.stars{color:#d97706;font-weight:700;letter-spacing:.05em;white-space:nowrap;}
.win{background:#fff;border:1px solid var(--line);border-left:.3rem solid var(--brand2);
  border-radius:.5rem;padding:.75rem .95rem;margin:.55rem 0;font-size:.97rem;}
.win .hd{font-weight:700;color:#312e81;}
.win .meta{color:var(--muted);font-size:.9rem;margin-top:.22rem;}
.meta{color:var(--muted);font-size:.9rem;}
.win.now{border-left-color:#d97706;background:#fffdf6;}
.tl{border-left:.22rem solid var(--brand3);margin:1rem 0 1.2rem;padding-left:1.05rem;}
.tl .ev{margin:.8rem 0;font-size:.98rem;line-height:1.7;}
.tl .ev .dt{display:inline-block;background:#eef2ff;color:var(--brand);font-weight:700;
  border-radius:.35rem;padding:.06rem .5rem;margin-right:.5rem;font-variant-numeric:tabular-nums;}
.tl .ev .meta{color:var(--muted);font-size:.9rem;}

/* 提示框 */
.box{border-radius:.6rem;padding:.95rem 1.1rem;margin:1rem 0;font-size:.98rem;}
.box.warn{background:var(--warnbg);border-left:.3rem solid #f59e0b;color:#78350f;}
.box.danger{background:var(--dangerbg);border-left:.3rem solid var(--danger);color:#7f1d1d;}
.box.ok{background:var(--okbg);border-left:.3rem solid var(--ok);color:#064e3b;}
.box.info{background:#eef2ff;border-left:.3rem solid var(--brand3);color:#312e81;}
.box .t{font-weight:700;display:block;margin-bottom:.25rem;}

ul.bul{margin:.5rem 0 .5rem 0;padding-left:0;list-style:none;}
ul.bul li{padding:.5rem 0 .5rem 1.1rem;border-left:.2rem solid var(--brand3);
  margin:.35rem 0;background:#fff;border-radius:0 .35rem .35rem 0;}
ul.bul li .k{font-weight:700;color:#312e81;}

.note{font-size:.93rem;color:var(--muted);border-left:.2rem solid var(--line);
  padding-left:.8rem;margin:.7rem 0;}
.kw{display:inline-block;background:#eef2ff;color:#3730a3;border-radius:.3rem;
  padding:.06rem .5rem;margin:.12rem .18rem;font-size:.92rem;}
footer{margin-top:3rem;padding-top:1.2rem;border-top:1px solid var(--line);
  font-size:.9rem;color:var(--muted);}


/* ---- 三部分大标题（沿用面相报告的口径）---- */
h2.part{margin:3.2rem 0 1.3rem;padding:1.05rem 1.3rem;border-left:none;border-radius:.9rem;
  background:linear-gradient(100deg,#312e81,#4338ca 60%,#6366f1);color:#fff;
  font-size:1.32rem;line-height:1.5;box-shadow:0 3px 12px rgba(48,58,150,.22);}
h2.part small{display:block;color:#e0e7ff;font-size:.92rem;font-weight:400;margin-top:.3rem;}
h3{font-size:1.1rem;color:#312e81;margin:1.7rem 0 .55rem;
  padding-left:.55rem;border-left:.25rem solid var(--brand3);}
h4{font-size:1.02rem;color:#374151;margin:1.25rem 0 .4rem;}
h5{font-size:.97rem;color:var(--muted);margin:.9rem 0 .3rem;font-weight:600;}

/* ---- 目录 ---- */
.toc{display:flex;flex-wrap:wrap;gap:.55rem;margin:1.5rem 0 .5rem;}
.toc a{display:inline-block;background:#eef2ff;color:#3730a3;text-decoration:none;
  border-radius:2rem;padding:.35rem 1rem;font-size:.95rem;font-weight:600;
  border:1px solid #c7d2fe;}
.toc a:hover{background:#e0e7ff;}

/* ---- 第三部分：跨技能引导卡 ---- */
.nxlist{margin:1.1rem 0;}
.nxt{background:#fff;border:1px solid var(--line);border-left:.3rem solid var(--brand2);
  border-radius:.7rem;padding:1rem 1.15rem;margin:.95rem 0;
  box-shadow:0 1px 4px rgba(15,23,42,.06);}
.nxt .hd{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap;}
.nxt .no{display:inline-flex;align-items:center;justify-content:center;
  width:1.7rem;height:1.7rem;border-radius:50%;background:var(--brand);color:#fff;
  font-size:.95rem;font-weight:700;flex:none;}
.nxt .nm{font-size:1.18rem;font-weight:700;color:#312e81;}
.nxt .tg{background:#eef2ff;color:#3730a3;border-radius:.3rem;padding:.1rem .55rem;
  font-size:.88rem;}
.nxt .nd{font-size:1rem;color:#374151;margin:.55rem 0 .3rem;}
.nxt .wy{font-size:.97rem;color:#4b5563;line-height:1.75;}
.nxt .asklab{font-size:.92rem;color:var(--muted);margin:.7rem 0 .25rem;}
.nxt .ask{background:#f0fdf4;border-left:.22rem solid #10b981;border-radius:.45rem;
  padding:.6rem .85rem;font-size:1rem;color:#065f46;line-height:1.7;}
.nxt .pp{font-size:.92rem;color:var(--muted);margin-top:.6rem;line-height:1.7;}
.nxt .cn{font-size:.9rem;color:var(--muted);margin-top:.2rem;}
a.go{display:inline-block;margin-top:.7rem;background:var(--brand2);color:#fff;
  text-decoration:none;border-radius:.55rem;padding:.5rem 1.1rem;
  font-size:.97rem;font-weight:600;box-shadow:0 2px 6px rgba(99,102,241,.3);}
a.go:hover{background:var(--brand);}
.gogtip{background:#eef4ff;border-left:.3rem solid #3b6ecc;border-radius:.55rem;
  padding:.8rem 1.05rem;margin:1.1rem 0 .8rem;font-size:1rem;color:#1f2937;line-height:1.8;}
.gofb{margin-top:1rem;font-size:.93rem;color:var(--muted);line-height:1.75;}
.cross{background:#fffbeb;border-left:.25rem solid #f59e0b;border-radius:.5rem;
  padding:.75rem 1rem;font-size:1rem;color:#78350f;line-height:1.75;margin:.5rem 0;}

/* ---- 打印 ---- */
@media print{h2.part,h3,a.go{-webkit-print-color-adjust:exact;print-color-adjust:exact;}}

/* 悬浮字号控件 —— 类名必须是 fontctrl（截图脚本按此字面串隐藏） */
.fontctrl{position:fixed;right:1.1rem;top:1.1rem;z-index:99;display:flex;gap:.4rem;}
.fontctrl button{width:2.5rem;height:2.5rem;border-radius:50%;border:1px solid #c7d2fe;
  background:#fff;color:var(--brand);font-size:1.05rem;font-weight:700;cursor:pointer;
  box-shadow:0 2px 8px rgba(49,46,129,.18);}
.fontctrl button:hover{background:#eef2ff;}
@media print{.fontctrl{display:none;}}
"""

JS = """
var scale = 1;
function fs(d){
  scale = Math.min(1.7, Math.max(0.75, scale + d * 0.08));
  document.documentElement.style.fontSize = (16 * scale).toFixed(2) + 'px';
}
"""


def _e(x):
    return html.escape(str(x if x is not None else ""))


def _cover(chart):
    inp = chart.get("input", {})
    kv = []
    if inp.get("date"):
        kv.append("出生日期 " + inp["date"])
    if inp.get("time"):
        kv.append("时刻 " + inp["time"])
    if inp.get("city"):
        kv.append(inp["city"])
    if inp.get("lon") is not None:
        kv.append("经度 %.2f° 纬度 %.2f°" % (inp.get("lon", 0), inp.get("lat", 0)))
    if inp.get("tz") and inp["tz"].get("tz_offset") is not None:
        kv.append("时区 UTC%+.1f" % inp["tz"]["tz_offset"])
    if inp.get("house_system"):
        kv.append("分宫制 " + {"whole": "整宫制", "equal": "等宫制"}.get(
            inp["house_system"], inp["house_system"]))

    # 封面导语：不再复用第一章（会重复），改成一句说明三部分怎么读
    headline = ("分三部分：<b>分类分析</b> → <b>总论与近期运势</b> → <b>延伸推算</b>。"
                "第一部分把盘拆开逐项说；第二部分先回答「你是谁」，"
                "再回答「接下来会怎样」；第三部分讲清这门术数到哪里为止、"
                "接下来该用什么补。")
    spans = "".join("<span>%s</span>" % _e(k) for k in kv)
    return """<div class="cover">
  <h1>你的星盘解读</h1>
  <div class="sub">传统占星符号体系 · 回归黄道 · 天文位置实算（37 项公开天象锚点校验）</div>
  <div class="kv">%s</div>
  <div class="headline">%s</div>
</div>""" % (spans, headline)


def _pillars(chart):
    p, a = chart.get("points", {}), chart.get("angles", {}) or {}
    items = []
    for name, lab in (("太阳", "太阳 · 核心自我"),
                      ("月亮", "月亮 · 情感需求")):
        b = p.get(name)
        if not b:
            continue
        if b.get("unknown_time"):
            items.append((lab, "不确定",
                          "可能落座：" + "、".join(b["possible_signs"])))
            continue
        if "sign" not in b:
            continue
        extra = []
        if b.get("house"):
            extra.append("第%d宫" % b["house"])
        if b.get("dignity"):
            extra.append(b["dignity"])
        if b.get("retrograde"):
            extra.append("逆行")
        items.append((lab, "%s %s" % (b["sign"], b["dms"]),
                      interpret.SIGN_ESSENCE[b["sign"]] + "　" + " ".join(extra)))
    if "ASC" in a:
        items.append(("上升 · 人格面具", "%s %s" % (a["ASC"]["sign"], a["ASC"]["dms"]),
                      interpret.SIGN_ESSENCE[a["ASC"]["sign"]]))
    if "MC" in a:
        items.append(("中天 · 事业方向", "%s %s" % (a["MC"]["sign"], a["MC"]["dms"]),
                      interpret.SIGN_ESSENCE[a["MC"]["sign"]]))
    if not items:
        return ""
    # 3 张用三列（正好「三根支柱」）；4 张用两列两行，避免出现 3+1 的孤行
    cls = "c3" if len(items) == 3 else "c2"
    # 标题跟着**实际张数**走。写死「三根支柱」而只渲染出两张，就是把标题变成谎话
    # （降级模式下缺出生时间 → 没有上升/中天，只剩太阳月亮两张）。
    title = "你的三根支柱" if len(items) == 3 else "你的盘上支柱（%d 项）" % len(items)
    cards = "".join(
        '<div class="card"><div class="lab">%s</div><div class="big">%s</div>'
        '<div class="txt">%s</div></div>' % (_e(a1), _e(b1), _e(c1))
        for a1, b1, c1 in items)
    return ('<h3>%s</h3><div class="cards %s">%s</div>'
            % (_e(title), cls, cards))


def _planets_table(chart):
    p = chart.get("points", {})
    rows = []
    for name in natal.CHART_POINTS:
        b = p.get(name)
        if not b:
            continue
        if b.get("unknown_time"):
            rows.append("<tr><td>%s</td><td>%s → %s</td><td colspan=5>时间未知，"
                        "只能给范围（可能落座：%s）</td></tr>"
                        % (_e(name), _e(b["day_from"]), _e(b["day_to"]),
                           _e("、".join(b["possible_signs"]))))
            continue
        if "sign" not in b:
            continue
        flags = []
        if b.get("retrograde"):
            flags.append("逆行")
        rows.append(
            "<tr><td><b>%s</b></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
            "<td>%s</td><td>%s</td></tr>"
            % (_e(name), _e(b["text"]), _e(b["element"] + "象"), _e(b["mode"]),
               _e("第%d宫" % b["house"] if b.get("house") else "—"),
               _e(b.get("dignity") or "—"), _e("、".join(flags) or "—")))
    if not rows:
        return ""
    el = chart.get("stats", {}).get("element") or {}
    total = "<tr class='total'><td>合计</td><td colspan=6>元素分布：%s</td></tr>" % _e(
        "、".join("%s象 %d" % (k, el[k]) for k in ("火", "土", "风", "水") if k in el))
    return ("""<h4>天体位置</h4>
<table><thead><tr><th>天体</th><th>位置</th><th>元素</th><th>模式</th>
<th>落宫</th><th>尊贵</th><th>状态</th></tr></thead>
<tbody>%s%s</tbody></table>
<div class="note">表中「元素/模式」指该天体所在星座的属性。尊贵一行见
references/04 的必然尊贵表；空白表示该位置既非庙旺也非陷落。</div>"""
            % ("".join(rows), total))


def _houses_table(chart):
    h = chart.get("houses")
    if not h:
        return ""

    def ruler_txt(x):
        """传统与现代守护星相同时不重复标注（如月亮/太阳/水星/金星/火星、木星）。"""
        if x["ruler"] == x["ruler_modern"]:
            return x["ruler"]
        return "%s（现代 %s）" % (x["ruler"], x["ruler_modern"])

    rows = "".join(
        "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
        % (_e(x["name"]), _e(x["key"]), _e(x["cusp"]["text"]),
           _e(ruler_txt(x)), _e(x["kind"]))
        for x in h["list"])
    return ("""<h4>十二宫位</h4>
<table><thead><tr><th>宫位</th><th>主题</th><th>宫头</th><th>宫主星</th>
<th>宫位性质</th></tr></thead><tbody>%s</tbody></table>
<div class="note">分宫制：<b>%s</b>。整宫制下宫头恒落在星座 0°，
上升点所在星座整个算第一宫。换一种分宫制，行星落宫可能整片改变。</div>"""
            % (rows, _e(h["system"])))


def _aspects_table(chart):
    asp = chart.get("aspects") or []
    if not asp:
        return ""
    rows = ""
    for x in asp[:20]:
        nat, desc = interpret.ASPECT_NATURE[x["aspect"]]
        rows += ("<tr><td>%s</td><td>%s</td><td>%s</td><td>%.2f°</td><td>%.2f°</td>"
                 "<td>%s</td></tr>"
                 % (_e(x["a"]), _e(x["aspect"]), _e(x["b"]), x["angle"],
                    x["orb"], _e(nat)))
    return ("""<h4>相位表</h4>
<table><thead><tr><th>天体</th><th>相位</th><th>天体</th><th>实际角距</th>
<th>容许度</th><th>性质</th></tr></thead><tbody>%s</tbody></table>
<div class="note">按容许度从小到大排序（越小越紧密）。容许度是约定不是事实——
本引擎取太阳月亮 8°、水金火木土 6°、天王海王 5°，比古典（Lilly）保守。</div>"""
            % rows)


def _stats_bars(chart):
    st = chart.get("stats", {})
    if not st.get("element"):
        return ""
    def bar(rows, order, colors):
        out = ""
        for k in order:
            if k not in rows:
                continue
            v = rows[k]
            pct = v / max(1, sum(rows.values())) * 100
            out += ('<div class="bar-row"><div class="bar-lab">%s</div>'
                    '<div class="bar-track"><div class="bar-fill" style="width:%.1f%%"></div>'
                    '</div><div class="bar-val">%d</div></div>' % (_e(k), pct, v))
        return out
    missing = [k for k in ("火", "土", "风", "水") if k not in st["element"]]
    tail = ("<b>缺 %s 象不是缺陷，而是结构</b>——"
            "它意味着这一路的品质需要靠别的方式补上（环境、刻意练习、关系里的人）。"
            % "、".join(missing)) if missing else \
           "四种元素齐备，说明各类质地都有天然入口，代价是主调不突出。"
    return ("""<h4>元素与模式分布</h4>
<h5>元素分布</h5>%s
<h5>模式分布</h5>%s
<div class="note">%s %s</div>"""
            % (bar(st["element"], ["火", "土", "风", "水"], None),
               bar(st["mode"], ["基本", "固定", "变通"], None),
               _e(st.get("note", "")), tail))


def _md(s):
    """转义 HTML 后把 **加粗** 变成 <b>。先转义再插标签，顺序不能反。"""
    t = _e(s)
    while "**" in t:
        t = t.replace("**", "<b>", 1)
        if "**" in t:
            t = t.replace("**", "</b>", 1)
        else:
            t += "</b>"
    return t


def _forecast_html(fc, words):
    """第二部分的后半：近期运势。

    结构是「先判断、后明细」——每一小节先用**人话**回答「所以接下来会怎样」，
    再跟一张表让人对账。早先只有表：读者看完知道「有一条土星相位」，
    却不知道「所以这段时间该注意什么」，报告的价值就差在这一步。

    旧版还有一张按**容许度**排序的裸相位表，排在整段最前面 ——
    于是月亮三分天王（当天就散）排第一、土星合中天（几年一遇）排第 19，
    最要紧的信息沉在最少人看的位置。现在按影响量级排，并且只作为「依据」出现。
    """
    if not fc:
        return ""
    W = words or {}

    def para(key):
        return "".join("<p>%s</p>" % _md(t) for t in (W.get(key) or []))

    H = []

    # ---------------- 零、读这一节之前（必须先于任何日期出现）
    # 2026-09-28 外部审查指出：原来那些自我限定写在时间表**之后**，
    # 而用户读到「2026-08-30 至 2027-03-06」时已经先入为主了。
    # 免责放在读者已经误解之后，等于没写 —— 所以把它提到所有日期之前。
    H.append(
        '<div class="box warn"><b>读这一节之前先看这一句</b>：'
        '下面会出现具体的起止日期，那是<b>行运相位在这套体系里的生效区间</b> ——'
        '说明「这一段时间里，相关领域的议题容易被翻上来」。'
        '它<b>不是事件时间表</b>：日期由天文位置精确算出，可复核；'
        '而「某个日期会发生某件事」这一步，占星给的是诠释，不是测量。'
        '读的时候把日期当<b>议题的窗口</b>，别当<b>日程</b>。</div>')

    # ---------------- 一、今年（年运小限）
    H.append("<h3>近期运势 · 今年（到你下次生日）</h3>")
    H.append(para("overview"))

    pf = fc.get("profection")
    if pf:
        dg = pf.get("ruler_dignity") or ""
        H.append(
            '<div class="cards c3">'
            '<div class="card"><div class="lab">年龄</div><div class="big">%d 岁</div>'
            '<div class="txt">小限按整岁推进，每逢生日换一宫</div></div>'
            '<div class="card"><div class="lab">今年的舞台</div>'
            '<div class="big">第 %d 宫</div><div class="txt">%s</div></div>'
            '<div class="card"><div class="lab">今年的主角</div>'
            '<div class="big">%s</div><div class="txt">本命第 %s 宫　%s%s</div></div>'
            '</div>'
            % (pf["age"], pf["house"], _e(pf.get("house_key") or ""),
               _e(pf["ruler"]), _e(str(pf.get("ruler_house"))),
               _e(pf.get("ruler_pos") or ""), ("｜" + _e(dg)) if dg else ""))
    H.append(para("profection"))

    # ---------------- 二、当下正在发生什么
    act = [w for w in (fc.get("windows") or []) if w.get("active")]
    H.append("<h3>近期运势 · 当下横跨今天的窗口</h3>")
    H.append(para("windows"))
    for w in act[:10]:
        H.append(
            '<div class="win now"><div class="hd">'
            '<span class="stars">%s</span> 行运 %s %s 你的 %s</div>'
            '<div class="meta">%s 至 %s　共约 %d 天　｜　精确点 %s%s</div></div>'
            % (_e(forecast.grade(w["score"])), _e(w["transit"]), _e(w["aspect"]),
               _e(w["natal"]), _e(w["start"]), _e(w["end"]), w["days"],
               _e("、".join(w["exact"])),
               _e("；逆行致 %d 次经过" % w["passes"]) if w["passes"] > 1 else ""))

    asp = fc.get("aspects") or []
    if asp:
        rows = "".join(
            '<tr><td><span class="stars">%s</span></td><td>%s%s</td><td>%s</td>'
            '<td>%s</td><td>%.2f°</td><td>%s</td></tr>'
            % (_e(forecast.grade(a["score"])), _e(a["transit"]),
               _e("（逆）" if a["transit_retro"] else ""), _e(a["aspect"]),
               _e(a["natal"]), a["orb"], _e(a["duration"]))
            for a in asp[:12])
        H.append('<h4>依据 · 当下全部行运相位（按影响量级排序）</h4>')
        H.append('<table><thead><tr><th>量级</th><th>行运天体</th><th>相位</th>'
                 '<th>你的受点</th><th>容许度</th><th>作用时长</th></tr></thead>'
                 '<tbody>%s</tbody></table>' % rows)
        H.append('<div class="note">共 %d 条，此处列量级最高的 12 条。'
                 '排序依据是<b>影响的量级</b>而不是吉凶 —— '
                 '量级 = 行星快慢 × 相位强度 × 受点重要性 × 紧密程度。'
                 '所以月亮的三分相（几小时就散）不会排到土星合中天（几年一遇）的前面。'
                 '</div>' % len(asp))

    # ---------------- 三、未来节点
    tl = fc.get("timeline") or []
    H.append("<h3>近期运势 · 未来 %d 个月的关键节点</h3>" % fc["months"])
    H.append(para("timeline"))
    if tl:
        evs = []
        for e in tl[:20]:
            st = ('<span class="stars">%s</span> ' % _e(e["grade"])) if e.get("grade") else ""
            evs.append('<div class="ev"><span class="dt">%s</span>%s<b>%s</b>'
                       '<span class="meta">　%s</span></div>'
                       % (_e(e["date"]), st, _e(e["text"]), _e(e["detail"])))
        H.append('<div class="tl">%s</div>' % "".join(evs))

    # ---------------- 四、按领域看
    doms = fc.get("domains") or []
    if doms and fc.get("has_houses"):
        H.append("<h3>近期运势 · 按领域看</h3>")
        H.append(para("domains"))
        rows = ""
        for d in doms:
            n_bit = "、".join(d["sitting"]) or "—"
            a_bit = "、".join("%s（第%d宫）" % (s1["name"], s1["house"])
                             for s1 in d["active"]) or "—"
            h_bit = "—"
            if d["hits"]:
                t = d["hits"][0]
                h_bit = "行运 %s %s 你的%s（%.2f°）" % (
                    t["transit"], t["aspect"], t["natal"], t["orb"])
            e_bit = "—"
            ne = d.get("next_event")
            if ne:
                e_bit = "%s（行运%s %s）" % (ne["date"], ne["transit"], ne["aspect"])
            rows += ('<tr><td>%s<br><span class="meta">第 %s 宫</span></td>'
                     '<td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                     % (_e(d["label"]), _e("、".join(str(h) for h in d["houses"])),
                        _e(n_bit), _e(a_bit), _e(h_bit), _e(e_bit)))
        H.append('<table><thead><tr><th>领域</th><th>本命就有的</th>'
                 '<th>当下正在过境的</th><th>最重的一笔</th><th>未来最近节点</th>'
                 '</tr></thead><tbody>%s</tbody></table>' % rows)
    elif doms:
        # 没有宫位时不要写「按领域看」—— 那一栏根本给不出，标题就成了谎话。
        H.append("<h3>近期运势 · 分领域（本次未计算）</h3>")
        H.append(para("domains"))

    H.append('<div class="note">%s</div>' % _md(W.get("note") or ""))
    return "".join(H)


def _part(no, title, sub, pid=None):
    """三部分的统一大标题。"""
    idattr = (' id="%s"' % pid) if pid else ""
    return ('<h2 class="part"%s>第%s部分 · %s<small>%s</small></h2>'
            % (idattr, no, _e(title), _e(sub)))


def _toc():
    return ('<div class="toc">'
            '<a href="#p1">第一部分 · 星座分类分析</a>'
            '<a href="#p2">第二部分 · 总论与近期运势</a>'
            '<a href="#p3">第三部分 · 延伸推算</a>'
            '</div>')


def _safe_quote(v):
    """深链参数：技能名常含中文，裸写会破坏 URL。"""
    return urllib.parse.quote(str(v), safe="")


def _deeplink(card):
    """一条 workbuddy:// 任务深链。

    `skills=` 取 SKILL.md frontmatter 的 `name`（不是目录名、不是 displayName）——
    客户端 `getSkillName` 的口径就是它。三个名字经常互不相同，写错了芯片挂不上。
    """
    return ("workbuddy://task?action=start&prompt=%s&skills=%s"
            % (_safe_quote(card["ask"]), _safe_quote(card["skill"])))


def _extension_html(chart):
    """第三部分 · 延伸推算。

    顺序不能反：先讲清「这门术数到哪里为止」，再给出口。
    反过来先摆技能卡就成了推销 —— 合法性来自一个可证的事实，不是推荐位的安排。
    """
    L = interpret.EXT_LIMIT
    H = ["<h3>%s</h3>" % _e(L["title"])]
    H.append('<p>%s</p>' % _md(L["summary"]))
    H.append('<ul class="bul">' + "".join(
        '<li>%s</li>' % _md(t) for t in L["points"]) + '</ul>')
    H.append('<div class="gogtip">%s</div>' % _md(L["bridge"]))

    cb = interpret.cross_brief(chart)
    if cb:
        H.append("<h3>%s</h3>" % _e(cb["title"]))
        H.append('<p>%s</p>' % _md(cb["why"]))
        H.append('<div class="cross">%s</div>' % _md(cb["text"]))
        H.append('<div class="note">%s</div>' % _md(cb["note"]))

    cards = interpret.next_steps()
    H.append("<h3>接下来可以换、或叠加哪一门术数</h3>")
    H.append('<div class="gogtip">%s</div>' % _md(interpret.EXT_LINK["note"]))
    H.append('<div class="nxlist">')
    for i, c in enumerate(cards, 1):
        H.append(
            '<div class="nxt">'
            '<div class="hd"><span class="no">%d</span>'
            '<span class="nm">%s</span><span class="tg">%s</span></div>'
            '<div class="nd">%s</div>'
            '<div class="wy">%s</div>'
            '<div class="asklab">照着这句问就行：</div>'
            '<div class="ask">「%s」</div>'
            '<a class="go" href="%s">%s</a>'
            '<div class="pp">需要先准备：%s</div>'
            '<div class="cn">%s</div>'
            '</div>'
            % (i, _e(c["name"]), _e(c["kind"]), _e(c["need"]), _md(c["why"]),
               _e(c["ask"]),
               # href 里的 & 必须写成 &amp;（否则属性值不合法）。参数已经过
               # percent-encode、全是 ASCII，所以这里不能再过 _e —— 会被二次转义成
               # &amp;amp;，链接就废了。这个坑踩过一次。
               _deeplink(c).replace("&", "&amp;"),
               _e(interpret.EXT_LINK["btn"].format(name=c["name"])),
               _e(c["prepare"]),
               _e(interpret.EXT_HINT["tpl"].format(name=c["name"]))))
    H.append("</div>")
    H.append('<div class="gofb">%s</div>' % _e(interpret.EXT_LINK["fallback"]))
    return "".join(H)


def _evidence_html(chart):
    """第一部分的依据区：盘面数据。标题统一带「盘面数据 ·」前缀，
    与解读章节区分开 —— 免得读者以为同一件事说了两遍。"""
    blocks = [_planets_table(chart), _stats_bars(chart),
              _houses_table(chart), _aspects_table(chart)]
    blocks = [b for b in blocks if b]
    if not blocks:
        return ""
    out = ['<h3>盘面数据 · 依据</h3>',
           '<div class="note">下面四张表是上面全部判读的原始依据，'
           '供对照与复核。不追细节的读者可以跳过。</div>']
    out.extend(blocks)
    return "".join(out)


def _chapters_html(chapters):
    # 遍历**全部**章节。这里曾经是 chapters[1:] —— 那时候封面复用第一章当导语，
    # 必须跳过以免重复。现在封面改成固定导语了，再跳一章就变成静默吞掉
    # 「你的盘面速览」和整段总论（总论只有一章，`[1:]` 之后直接是空）。
    out = []
    for ch in chapters:
        # 简易加粗：**...** 转 <b>（先转义再插入标签，顺序不能反）
        paras = ""
        for t in ch["paras"]:
            t2 = _e(t)
            while "**" in t2:
                t2 = t2.replace("**", "<b>", 1)
                if "**" in t2:
                    t2 = t2.replace("**", "</b>", 1)
                else:
                    t2 += "</b>"
            paras += "<p>%s</p>" % t2
        bul = ""
        if ch.get("bullets"):
            bul = "<ul class='bul'>" + "".join(
                "<li><span class='k'>%s</span>：%s</li>" % (_e(k), _e(v))
                for k, v in ch["bullets"]) + "</ul>"
        note = ('<div class="note">%s</div>' % _e(ch["note"])) if ch.get("note") else ""
        out.append("<h3>%s</h3>%s%s%s" % (_e(ch["title"]), paras, bul, note))
    return "".join(out)


def _alerts(chart):
    out = []
    warns = chart.get("warnings") or []
    if warns:
        items = "".join('<div class="box %s"><span class="t">[%s] %s</span>%s</div>'
                        % ("danger" if w["level"] == "高" else "warn",
                           _e(w["level"]), _e(w["item"]), _md(w["text"]))
                        for w in warns)
        out.append("<h3>边界与精度提示</h3>" + items)
    degraded = chart.get("degraded") or []
    if degraded:
        items = "".join(
            '<div class="box info"><span class="t">未给出：%s</span>原因：%s<br>%s</div>'
            % (_e(d["item"]), _md(d["reason"]), _md(d["note"])) for d in degraded)
        out.append("<h3>读不到的部分与原因</h3>" + items)
    return "".join(out)


DISCLAIMER = """<footer>
<b>口径与免责</b><br>
一、本报告全部内容属<b>传统占星象征体系</b>的解读，是文化传统的一部分，
<b>不宣称具有预测效力</b>，不构成任何医疗、心理、婚恋、投资、职业建议。<br>
二、本报告采用<b>回归黄道</b>，即春分点为白羊座 0°。由于岁差
（地轴进动，周期约 25772 年），占星所称的星座与天文上星座天区
<b>目前相差约 24°</b>，两者不是同一件事。<br>
三、天体位置由本技能内置天文算法实算（太阳、月亮依 Meeus《Astronomical
Algorithms》，行星依 Schlyter 公开轨道要素），并经公开天文事件锚点校验；
<b>冥王星不在计算范围内</b>（不适用标准开普勒轨道，本引擎宁可不算也不填近似值）。<br>
四、关于占星是否有效：<b>本技能不作判断</b>。文献综述（含学界检验与不同意见）
见 references/06，请自行参看。<br>
五、如需为将来的统计研究留下反馈，可运行 <code>python scripts/record.py --add</code>，
数据<b>只保存在本机</b>，不上传。
</footer>"""


TPL = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>@@TITLE@@</title><style>@@CSS@@</style></head>
<body>
<div class="fontctrl">
  <button onclick="fs(-1)" title="缩小字号">A−</button>
  <button onclick="fs(1)" title="放大字号">A+</button>
</div>
<div class="wrap">
@@COVER@@
@@TOC@@
@@PART1@@
@@PILLARS@@
@@CHAP_ANALYSIS@@
@@EVIDENCE@@
@@ALERTS@@
@@PART2@@
@@CHAP_SUMMARY@@
@@FORECAST@@
@@PART3@@
@@EXTENSION@@
@@DISCLAIMER@@
</div>
<script>@@JS@@</script>
</body></html>"""


def build_html(chart, analysis=None, summary=None,
               forecast_data=None, forecast_words=None):
    """组装 HTML —— 固定三部分。

    注意这里用 @@占位符@@ 逐个替换，**不能用 % 或 .format()**：
    CSS 里有大量 `100%` 这样的百分号，会被 % 格式化当成占位符；
    `.format()` 则会被 CSS 的 `{}` 大括号干扰。这个坑踩过一次。
    """
    analysis = analysis if analysis is not None else interpret.build_analysis(chart)
    summary = summary if summary is not None else interpret.build_summary(chart)
    out = TPL
    for key, val in (
        ("@@TITLE@@", _e("你的星盘解读")),
        ("@@CSS@@", CSS),
        ("@@COVER@@", _cover(chart)),
        ("@@TOC@@", _toc()),
        ("@@PART1@@", _part("一", "星座分类分析",
                            "先把这张盘读完：逐项说清楚你盘上的每一层", "p1")),
        ("@@PART2@@", _part("二", "星座总论与近期运势",
                            "先回答「你是谁」，再回答「接下来会怎样」", "p2")),
        ("@@PART3@@", _part("三", "延伸推算",
                            "占星到哪里为止，以及该换什么工具来补", "p3")),
        ("@@PILLARS@@", _pillars(chart)),
        ("@@CHAP_ANALYSIS@@", _chapters_html(analysis)),
        ("@@EVIDENCE@@", _evidence_html(chart)),
        ("@@ALERTS@@", _alerts(chart)),
        ("@@CHAP_SUMMARY@@", _chapters_html(summary)),
        ("@@FORECAST@@", _forecast_html(forecast_data, forecast_words)),
        ("@@EXTENSION@@", _extension_html(chart)),
        ("@@DISCLAIMER@@", DISCLAIMER),
        ("@@JS@@", JS),
    ):
        out = out.replace(key, val)
    return out


def main():
    ap = argparse.ArgumentParser(description="生成星盘 HTML 报告")
    ap.add_argument("--chart", help="natal.py --out 产出的 json")
    ap.add_argument("--date", help="出生日期 YYYY-MM-DD（不使用 --chart 时）")
    ap.add_argument("--time", help="出生时刻 HH:MM")
    ap.add_argument("--tz", default="Asia/Shanghai")
    ap.add_argument("--tz-offset", type=float, default=None)
    ap.add_argument("--city", help="城市名")
    ap.add_argument("--lon", type=float)
    ap.add_argument("--lat", type=float)
    ap.add_argument("--house-system", default="whole", choices=["whole", "equal"])
    ap.add_argument("--transit", nargs="?", const="today", default="today",
                    help="运势推算的基准日，默认今天；可给 YYYY-MM-DD")
    ap.add_argument("--months", type=int, default=12,
                    help="运势向前推算的月数（默认 12）")
    ap.add_argument("--no-forecast", action="store_true",
                    help="只出本命盘，不算运势")
    ap.add_argument("--out", default="星盘报告.html")
    args = ap.parse_args()

    tbase = args.transit
    if tbase == "today":
        tbase = None                    # forecast 内部默认取今天

    if args.chart:
        import json
        with open(args.chart, "r", encoding="utf-8") as f:
            chart = json.load(f)
    else:
        if not args.date:
            ap.error("需要 --chart 或 --date")
        y, m, d = [int(v) for v in args.date.split("-")]
        hh = mm = None
        if args.time:
            pp = args.time.split(":")
            hh, mm = int(pp[0]), int(pp[1]) if len(pp) > 1 else 0
        chart, _ = natal.compute_chart(y, m, d, hh, mm, tz_name=args.tz,
                                       tz_offset=args.tz_offset, lon=args.lon,
                                       lat=args.lat, city=args.city,
                                       house_system=args.house_system)

    analysis = interpret.build_analysis(chart)      # 第一部分
    summary = interpret.build_summary(chart)        # 第二部分 · 总论

    # 运势**默认就算**。这是报告里最实用的一层（「当下与接下来」），
    # 不该因为用户没多传一个参数就整块缺席。
    # 注意：运势的文字**不进 chapters** —— 它与数据表同属一个区域，
    # 由 _forecast_html 交错排布。曾经把它做成四个独立章节与表格并列，
    # 结果同一件事叙述一遍、表格再列一遍，读起来像复读。
    fc = fw = None
    if not args.no_forecast:
        fc = forecast.build_forecast(chart, tbase, args.months)
        fw = interpret.forecast_prose(fc)

    html_text = build_html(chart, analysis, summary, fc, fw)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html_text)
    print("已生成：%s（%.1f KB）%s"
          % (args.out, len(html_text.encode("utf-8")) / 1024.0,
             "" if fc else "（未含运势）"))


if __name__ == "__main__":
    main()
