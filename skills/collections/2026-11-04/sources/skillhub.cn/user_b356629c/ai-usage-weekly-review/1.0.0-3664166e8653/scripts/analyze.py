#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
汇总双端 facts，计算固定口径指标，并累积到历史文件供趋势对比。

用法:
  python analyze.py --wb facts_workbuddy.json --lark facts_lark.json \
                    [--history $OUTPUT_BASE/AI使用周报/history.jsonl]

输出: 控制台摘要 + 把本周指标追加写入 --history（append-only）
口径见 references/analysis-playbook.md
"""
import argparse
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DEFAULT_HISTORY = os.path.join(os.path.expanduser("~"), "AI使用周报", "history.jsonl")


def load(p):
    if not p or not os.path.exists(p):
        return {}
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wb", required=True)
    ap.add_argument("--lark", default="")
    ap.add_argument("--history", default=DEFAULT_HISTORY)
    a = ap.parse_args()

    wb = load(a.wb)
    lk = load(a.lark)
    t = wb.get("totals", {})
    per = wb.get("period", {})
    autos = wb.get("automations", []) or []
    errs = (lk.get("error_logs") or [])

    sess = t.get("sessions", 0)
    calls = t.get("tool_calls", 0)
    depth = round(calls / sess, 1) if sess else 0
    paused = [x for x in autos if isinstance(x, dict)
              and str(x.get("status", "")).upper() == "PAUSED"]
    never = [x for x in autos if isinstance(x, dict) and not x.get("last_run")]
    err_in = sum(x.get("error_in_period", 0) for x in errs)
    err_out = sum(x.get("error_outside_period", 0) for x in errs)

    row = dict(
        iso_week=per.get("iso_week"),
        period=f"{per.get('start')}~{per.get('end')}",
        sessions=sess,
        tool_calls=calls,
        user_turns=t.get("user_turns", 0),
        tokens=t.get("tokens", 0),
        depth=depth,
        auto_runs=t.get("auto_runs", 0),
        automations=len(autos),
        automations_paused=len(paused),
        automations_never_run=len(never),
        apps_updated=len(lk.get("apps_updated") or []),
        minutes=len((lk.get("minutes") or {}).get("as_owner", [])) if lk else None,
        err_in_period=err_in,
        err_outside=err_out,
    )

    print("=" * 62)
    print(f"第 {row['iso_week']} 周  {row['period']}")
    print("=" * 62)
    print(f"会话 {row['sessions']} | 提问 {row['user_turns']} | 工具调用 {row['tool_calls']} "
          f"| 深度 {row['depth']} 次/会话 | Token {row['tokens']:,}")
    print(f"自动化: 共 {row['automations']} 条，PAUSED {row['automations_paused']} 条，"
          f"从未运行 {row['automations_never_run']} 条，上周执行 {row['auto_runs']} 次")
    for x in autos:
        if isinstance(x, dict) and "name" in x:
            flag = "🔴" if str(x.get("status", "")).upper() == "PAUSED" else "🟢"
            print(f"   {flag} {x['name']} | 末次 {x.get('last_run') or '从未'} | 上周 {x.get('runs_in_period', 0)} 次")
    if lk:
        print(f"飞书: 更新应用 {row['apps_updated']} 个 | 妙记(owner) {row['minutes']} 条")
        print(f"看板 ERROR: 区间内 {err_in} 条 / 区间外(多为今天) {err_out} 条")
        for x in errs:
            cap = " [50条上限]" if x.get("capped") else ""
            print(f"   · {x['name']}: 区间内 {x.get('error_in_period')} {x.get('by_day')}"
                  f" / 今天 {x.get('error_outside_period')}{cap}")

    # 趋势
    hist = []
    if os.path.exists(a.history):
        for line in open(a.history, encoding="utf-8"):
            line = line.strip()
            if line:
                try:
                    hist.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    prev = None
    for h in reversed(hist):
        if h.get("iso_week") != row["iso_week"]:
            prev = h
            break
    if prev:
        print("-" * 62)
        print(f"对比第 {prev.get('iso_week')} 周:")
        for k, label in (("sessions", "会话"), ("tool_calls", "调用"),
                         ("tokens", "Token"), ("auto_runs", "自动运行"),
                         ("depth", "深度")):
            o, n = prev.get(k, 0), row.get(k, 0)
            if isinstance(o, (int, float)) and isinstance(n, (int, float)) and o:
                pct = (n - o) / o * 100
                arrow = "↑" if pct > 0 else ("↓" if pct < 0 else "→")
                print(f"   {label}: {o:,} → {n:,}  {arrow}{abs(pct):.0f}%")
            else:
                print(f"   {label}: {o:,} → {n:,}")

    os.makedirs(os.path.dirname(os.path.abspath(a.history)), exist_ok=True)
    with open(a.history, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("-" * 62)
    print(f"→ 已追加到 {a.history}（累计 {len(hist) + 1} 周）")


if __name__ == "__main__":
    main()
