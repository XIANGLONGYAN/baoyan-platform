# -*- coding: utf-8 -*-
"""record.py — 反馈记录（为以后的统计研究留下素材）

为什么要这个东西：
    用户对星座是否准确**明确不予评判**，要求「留待以后积累数据库后再深入研究」。
    那就得有人把数据攒下来。这个脚本就是那个抽屉。

三条原则：
    1. **只在用户本机**。写到用户目录，不上传、不联网、不收集身份信息。
    2. **不现在就下结论**。本脚本只做记录与极简统计，
       并会在统计输出里硬性提示样本量是否够用——
       几十条记录不足以判定任何事，这一点必须写在输出里，
       免得日后自己骗自己。
    3. **记的是反馈，不是「应验」**。用户说「准」也只是主观判断，
       记录时必须如实标注这一点，否则将来统计的口径就歪了。

用法：
    # 记一条反馈
    python record.py --add --chart chart.json --verdict 部分 --score 3 --note "性格描述像，但事业那段不像"

    # 看统计
    python record.py --stats

    # 导出
    python record.py --export my_records.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

FILE_VERSION = "1.1.0"

# 记录只存本机用户目录，跟随用户而非技能目录——重装/升级技能不会丢
STORE_DIR = os.path.join(os.path.expanduser("~"), ".workbuddy", "astro-reading")
STORE = os.path.join(STORE_DIR, "records.jsonl")

VERDICTS = ["准", "部分", "不准", "存疑"]

# 样本量门槛：低于这个数就不输出比例结论
MIN_SAMPLE = 200


def _load():
    if not os.path.exists(STORE):
        return []
    rows = []
    with open(STORE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue          # 跳过损坏行，不让一条坏数据毁掉整个库
    return rows


def _append(rec):
    os.makedirs(STORE_DIR, exist_ok=True)
    with open(STORE, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _extract(chart):
    """从排盘结果里抽出将来做统计需要的字段（不存原始大文件）。"""
    p = chart.get("points", {})
    a = chart.get("angles", {}) or {}
    st = chart.get("stats", {}) or {}
    out = {"input": chart.get("input", {})}
    for key in ("太阳", "月亮"):
        if key in p and "sign" in p[key]:
            out[key] = {"sign": p[key]["sign"], "deg": p[key]["deg_in_sign"]}
    for key in ("水星", "金星", "火星", "木星", "土星"):
        if key in p and "sign" in p[key]:
            out[key] = p[key]["sign"]
    if "ASC" in a:
        out["上升"] = a["ASC"]["sign"]
    if "MC" in a:
        out["中天"] = a["MC"]["sign"]
    out["element"] = st.get("element")
    out["mode"] = st.get("mode")
    return out


def cmd_add(args):
    chart = {}
    if args.chart:
        with open(args.chart, "r", encoding="utf-8") as f:
            chart = json.load(f)
    rec = {
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "chart": _extract(chart) if chart else None,
        "verdict": args.verdict,
        "score": args.score,
        "item": args.item,
        "note": args.note,
        "source": "user_subjective",
        "caveat": "verdict 为主观判断，非客观验证结果；统计时不得当作准确率证据",
    }
    _append(rec)
    print("已记录。库文件：%s" % STORE)
    print("当前总记录数：%d" % len(_load()))


def cmd_stats(args):
    rows = _load()
    print("=" * 70)
    print("记录库：%s" % STORE)
    print("总条数：%d" % len(rows))
    print("=" * 70)
    if not rows:
        print("暂无记录。用 --add 添加。")
        return
    cnt = {}
    for r in rows:
        cnt[r.get("verdict")] = cnt.get(r.get("verdict"), 0) + 1
    print("反馈分布（主观判断）：")
    for k in VERDICTS:
        if k in cnt:
            print("  %-4s %4d 条" % (k, cnt[k]))
    # 按太阳星座分组
    by_sign = {}
    for r in rows:
        c = r.get("chart") or {}
        s = (c.get("太阳") or {}).get("sign")
        if s:
            by_sign.setdefault(s, []).append(r.get("verdict"))
    if by_sign:
        print("\n按太阳星座分组：")
        for s, vs in sorted(by_sign.items(), key=lambda x: -len(x[1])):
            print("  %-4s %3d 条   %s" % (s, len(vs), " ".join(vs)))

    print()
    if len(rows) < MIN_SAMPLE:
        print("⚠️  样本量 %d < %d，**远不足以支撑任何结论**。" % (len(rows), MIN_SAMPLE))
        print("    此处的分布只反映「使用者的主观印象」，不是准确率。")
        print("    要判定可用性，至少还需要：随机基线对照组、盲法判读、")
        print("    事前约定的检验方案、以及可独立重复。详见 references/06。")
    else:
        print("样本量已达 %d。注意：即便样本足够，" % len(rows))
        print("    主观反馈仍不能替代盲法对照实验，见 references/06。")


def cmd_export(args):
    rows = _load()
    with open(args.export, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("已导出 %d 条到 %s" % (len(rows), args.export))


def main():
    ap = argparse.ArgumentParser(description="星座技能反馈记录")
    ap.add_argument("--add", action="store_true", help="追加一条记录")
    ap.add_argument("--stats", action="store_true", help="查看统计")
    ap.add_argument("--export", help="导出为指定 jsonl 文件")
    ap.add_argument("--chart", help="排盘输出的 JSON（natal.py --out 的产物）")
    ap.add_argument("--verdict", choices=VERDICTS, help="用户判断：准/部分/不准/存疑")
    ap.add_argument("--score", type=float, help="可选评分 0–5")
    ap.add_argument("--item", help="针对哪一部分（如：性格/事业/情感/整体）")
    ap.add_argument("--note", help="备注")
    args = ap.parse_args()

    if args.add:
        if not args.verdict:
            ap.error("--add 需要 --verdict")
        cmd_add(args)
    elif args.stats:
        cmd_stats(args)
    elif args.export:
        cmd_export(args)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
