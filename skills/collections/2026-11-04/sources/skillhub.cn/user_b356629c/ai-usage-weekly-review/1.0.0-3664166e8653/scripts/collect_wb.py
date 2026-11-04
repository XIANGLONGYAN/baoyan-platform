#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
采集 WorkBuddy 侧上周 AI 使用数据，输出 facts_workbuddy.json

用法:
  python collect_wb.py                          # 默认: 上周一 00:00 ~ 本周一 00:00 (Asia/Shanghai)
  python collect_wb.py --start 2026-09-07 --end 2026-09-14
  python collect_wb.py --out /path/to/out.json

输出 JSON 结构见 README 或 SKILL.md 第 2 步。
禁止改动统计口径：时间字段为毫秒；token 取 session_usage.size。
"""
import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DB = os.path.join(os.path.expanduser("~"), ".workbuddy", "workbuddy.db")
PROJECTS = os.path.join(os.path.expanduser("~"), ".workbuddy", "projects")
TZ = dt.timezone(dt.timedelta(hours=8))


def last_week_range():
    """上周一 00:00 至 本周一 00:00（Asia/Shanghai）"""
    now = dt.datetime.now(TZ)
    this_monday = (now - dt.timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    last_monday = this_monday - dt.timedelta(days=7)
    return last_monday, this_monday


def clean_text(t):
    t = re.sub(r"<system-reminder[\s\S]*?</system-reminder>", "", t)
    t = re.sub(r"<[a-z_\-]+[^>]*>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # 剥离系统注入的路径提示前缀
    t = re.sub(r"^.*?Note: Prefer using absolute paths.*?\.", "", t)
    return t.strip()


def _session_sql(cur, extra_where="", params=()):
    cur.execute("PRAGMA table_info(sessions)")
    cols = [r[1] for r in cur.fetchall()]

    def has(c):
        return c if c in cols else "NULL AS " + c

    sql = f"""
    SELECT s.id, s.{has('title')}, s.{has('custom_title')}, s.created_at, s.last_activity_at,
           s.{has('cwd')}, s.{has('mode')}, s.{has('model')}, s.{has('expert_id')},
           s.{has('is_background_automation')},
           COALESCE(u.used,0), COALESCE(u.size,0)
    FROM sessions s LEFT JOIN session_usage u ON u.session_id = s.id
    {extra_where}
    """
    out = {}
    for r in cur.execute(sql, params).fetchall():
        out[r[0]] = dict(
            id=r[0],
            title=r[1] or r[2] or "(无标题)",
            created_at=r[3],
            last_activity_at=r[4],
            cwd=r[5] or "",
            mode=r[6] or "",
            model=r[7] or "",
            expert=r[8] or "",
            is_auto=bool(r[9]),
            used=r[10],
            size=r[11],
        )
    return out


def scan_sessions(start_ms, end_ms):
    """按 last_activity_at 取上周活跃会话（会漏掉跨周长命会话，仅作补充源）"""
    if not os.path.exists(DB):
        return {}, {"error": f"DB not found: {DB}"}
    con = sqlite3.connect("file:" + DB + "?mode=ro", uri=True)
    try:
        return (
            _session_sql(
                con.cursor(),
                "WHERE s.last_activity_at >= ? AND s.last_activity_at < ?",
                (start_ms, end_ms),
            ),
            None,
        )
    finally:
        con.close()


def fetch_meta_by_ids(ids):
    """按 id 列表反查元数据（不限时间），用于补齐跨周长命会话"""
    if not os.path.exists(DB) or not ids:
        return {}
    con = sqlite3.connect("file:" + DB + "?mode=ro", uri=True)
    cur = con.cursor()
    out = {}
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        ph = ",".join("?" * len(chunk))
        out.update(_session_sql(cur, f"WHERE s.id IN ({ph})", tuple(chunk)))
    con.close()
    return out


def scan_jsonl(start_ms, end_ms):
    """按「行内 timestamp」落在区间统计，绝不用文件 mtime。

    ⚠ 关键坑：会话文件会被持续追加（甚至几周后仍在写），文件 mtime 会漂到今天，
    用 mtime 过滤会把仍在活跃的旧会话整个漏掉。必须以每行自带的 timestamp 为准。

    返回 {session_id: {tool_calls, tools:Counter, user_turns, questions:[], highlights:[]}}
    """
    per = defaultdict(lambda: {"tool_calls": 0, "tools": Counter(),
                               "user_turns": 0, "questions": [], "highlights": [],
                               "first_ts": None, "last_ts": None})
    if not os.path.isdir(PROJECTS):
        return per
    for dp, _dn, fn in os.walk(PROJECTS):
        for f in fn:
            if not f.endswith(".jsonl"):
                continue
            p = os.path.join(dp, f)
            try:
                fh = open(p, encoding="utf-8", errors="ignore")
            except OSError:
                continue
            with fh:
                for line in fh:
                    try:
                        o = json.loads(line)
                    except Exception:
                        continue
                    ts = o.get("timestamp")
                    if not isinstance(ts, (int, float)):
                        continue
                    if not (start_ms <= ts < end_ms):
                        continue
                    typ = o.get("type")
                    sid = o.get("sessionId") or o.get("session_id")
                    if not sid:
                        continue
                    d = per[sid]
                    if d["first_ts"] is None or ts < d["first_ts"]:
                        d["first_ts"] = ts
                    if d["last_ts"] is None or ts > d["last_ts"]:
                        d["last_ts"] = ts
                    if typ == "function_call":
                        d["tool_calls"] += 1
                        d["tools"][o.get("name") or "unknown"] += 1
                    elif typ == "message":
                        role = o.get("role")
                        for b in o.get("content") or []:
                            if not isinstance(b, dict):
                                continue
                            bt = b.get("type")
                            txt = clean_text(b.get("text", "") or "")
                            if role == "user" and bt in ("input_text", "text"):
                                if len(txt) > 2 and "Summary of the conversation" not in txt:
                                    per[sid]["user_turns"] += 1
                                    if len(per[sid]["questions"]) < 5:
                                        per[sid]["questions"].append(txt[:200])
                            elif role == "assistant" and bt == "output_text" and txt:
                                if len(per[sid]["highlights"]) < 4:
                                    per[sid]["highlights"].append(txt[:200])
    return per


def scan_automations(start_ms, end_ms):
    if not os.path.exists(DB):
        return []
    con = sqlite3.connect("file:" + DB + "?mode=ro", uri=True)
    cur = con.cursor()
    out = []
    try:
        cur.execute("PRAGMA table_info(automations)")
        acols = [r[1] for r in cur.fetchall()]
        cur.execute("PRAGMA table_info(automation_runs)")
        rcols = [r[1] for r in cur.fetchall()]
        if not acols:
            return out
        name_c = "name" if "name" in acols else acols[1]
        cur.execute(
            f"SELECT id, {name_c}, status, "
            f"{'rrule' if 'rrule' in acols else 'NULL'}, "
            f"{'scheduled_at' if 'scheduled_at' in acols else 'NULL'} "
            f"FROM automations"
        )
        defs = cur.fetchall()
        runs = defaultdict(list)
        if rcols:
            try:
                for r in cur.execute("SELECT * FROM automation_runs").fetchall():
                    d = dict(zip(rcols, r))
                    key = d.get("automation_id") or d.get("automationId") or d.get("id")
                    ts = None
                    for k in ("started_at", "created_at", "run_at", "timestamp", "updated_at"):
                        if k in d and isinstance(d[k], (int, float)):
                            ts = d[k]
                            break
                    if key and ts:
                        runs[key].append(ts)
            except sqlite3.Error:
                pass
        for aid, nm, status, rrule, sched in defs:
            allts = sorted(runs.get(aid, []))
            in_period = [t for t in allts if start_ms <= t < end_ms]
            last = (
                dt.datetime.fromtimestamp(allts[-1] / 1000, TZ).strftime("%Y-%m-%d %H:%M")
                if allts
                else None
            )
            out.append(
                dict(
                    id=aid,
                    name=nm,
                    status=status,
                    rrule=rrule,
                    scheduled_at=sched,
                    last_run=last,
                    runs_in_period=len(in_period),
                    total_runs=len(allts),
                )
            )
    except sqlite3.Error as e:
        out.append({"error": str(e)})
    finally:
        con.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", help="起始日期 YYYY-MM-DD（含）")
    ap.add_argument("--end", help="结束日期 YYYY-MM-DD（不含）")
    ap.add_argument("--out", default="facts_workbuddy.json")
    a = ap.parse_args()

    if a.start and a.end:
        s = dt.datetime.strptime(a.start, "%Y-%m-%d").replace(tzinfo=TZ)
        e = dt.datetime.strptime(a.end, "%Y-%m-%d").replace(tzinfo=TZ)
        from datetime import date as _d

        iso = _d.fromisoformat(a.start).isocalendar()
    else:
        s, e = last_week_range()
        iso = s.date().isocalendar()

    start_ms = int(s.timestamp() * 1000)
    end_ms = int(e.timestamp() * 1000)

    # 主源 = jsonl 内容时间；补充源 = DB last_activity_at（补齐无工具调用的纯问答会话）
    per = scan_jsonl(start_ms, end_ms)
    db_active, err = scan_sessions(start_ms, end_ms)
    autos = scan_automations(start_ms, end_ms)

    active_ids = set(per.keys()) | set(db_active.keys())
    meta = fetch_meta_by_ids(list(active_ids))
    for k, v in db_active.items():
        meta.setdefault(k, v)

    tool_tot = Counter()
    total_calls = 0
    total_turns = 0
    sessions = []
    for sid in active_ids:
        d = per.get(sid) or {}
        m = meta.get(sid) or {}
        tools = d.get("tools") or Counter()
        calls = d.get("tool_calls", 0)
        turns = d.get("user_turns", 0)
        first_ts = d.get("first_ts") or m.get("created_at")
        last_ts = d.get("last_ts") or m.get("last_activity_at")
        sessions.append(
            dict(
                id=sid,
                title=m.get("title") or "(未登记会话/子代理)",
                expert=m.get("expert") or "",
                cwd=m.get("cwd") or "",
                mode=m.get("mode") or "",
                is_auto=bool(m.get("is_auto")),
                orphan=(not m),  # DB 无记录，通常是子代理会话
                tokens=m.get("used", 0),  # used = 实际消耗 token；size 是配额上限
                tool_calls=calls,
                user_turns=turns,
                tools=dict(tools.most_common(8)),
                questions=d.get("questions", []),
                highlights=d.get("highlights", []),
                first_at=(
                    dt.datetime.fromtimestamp(first_ts / 1000, TZ).strftime("%m-%d %H:%M")
                    if first_ts else ""
                ),
                last_at=(
                    dt.datetime.fromtimestamp(last_ts / 1000, TZ).strftime("%m-%d %H:%M")
                    if last_ts else ""
                ),
            )
        )
        total_calls += calls
        total_turns += turns
        tool_tot.update(tools)

    sessions.sort(key=lambda x: (x["last_at"] or "99-99"))
    file_level_calls = total_calls
    file_level_turns = total_turns
    unmatched = sum(1 for x in sessions if x["orphan"])

    result = dict(
        period=dict(
            start=s.strftime("%Y-%m-%d"),
            end=e.strftime("%Y-%m-%d"),
            iso_year=iso[0],
            iso_week=iso[1],
        ),
        totals=dict(
            sessions=len(sessions),
            tool_calls=total_calls,
            user_turns=total_turns,
            tokens=sum(x["tokens"] for x in sessions),
            auto_runs=sum(x["runs_in_period"] for x in autos if "runs_in_period" in x),
            # 文件级口径：按 jsonl 文件 mtime 汇总，不受 session_id 对齐影响，总量以此为准
            tool_calls_file_level=file_level_calls,
            user_turns_file_level=file_level_turns,
        ),
        tool_distribution=dict(tool_tot.most_common(12)),
        sessions=sessions,
        automations=autos,
        data_quality=dict(
            db_error=err,
            orphan_sessions=unmatched,
            note=(
                "token = session_usage.used（实际消耗）；size 是配额上限，不得当 token 用。"
                "会话集合以 jsonl 内容时间为准（跨周长命会话也能捕获），orphan=true 为 DB 无记录的子代理会话"
            ),
        ),
    )
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    t = result["totals"]
    print(f"区间 {s:%Y-%m-%d} ~ {e:%Y-%m-%d} (第{iso[1]}周)")
    print(
        f"会话 {t['sessions']} | 提问 {t['user_turns_file_level']} | "
        f"工具调用 {t['tool_calls_file_level']} | Token {t['tokens']:,}"
    )
    print("自动化: " + "; ".join(
        f"{x.get('name','?')}[{x.get('status','?')}]上周{x.get('runs_in_period','?')}次/末次{x.get('last_run') or '从未'}"
        for x in autos if "name" in x))
    print(f"工具分布: {dict(tool_tot.most_common(6))}")
    if unmatched:
        print(f"ℹ 其中 {unmatched} 个会话在 DB 无元数据（多为子代理会话）")
    print("会话明细（按最后活动）:")
    for x in sessions:
        flag = " [子代理]" if x["orphan"] else ""
        print(
            f"  {x['last_at']} | {x['expert'] or '-':<22} | 调用{x['tool_calls']:>4} "
            f"提问{x['user_turns']:>3} | {x['title'][:38]}{flag}"
        )
    print(f"→ 已写入 {a.out}")


if __name__ == "__main__":
    main()
