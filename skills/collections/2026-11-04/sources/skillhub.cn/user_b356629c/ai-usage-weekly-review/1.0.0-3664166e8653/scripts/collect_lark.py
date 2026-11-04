#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
采集飞书侧上周数据，输出 facts_lark.json

用法:
  python collect_lark.py                              # 默认上周区间
  python collect_lark.py --start 2026-09-07 --end 2026-09-14
  python collect_lark.py --watch-apps app_a,app_b      # 指定要查 ERROR 日志的应用

退出码:
  0 成功  2 飞书授权过期，需先授权（见 SKILL.md 第 3 步）
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

TZ = dt.timezone(dt.timedelta(hours=8))
BASH_PREFIX = 'export PATH="/usr/bin:/bin:$PATH"; '


def run(cmd, timeout=90):
    """通过 bash 调 lark-cli；返回 (ok, data/str)"""
    full = BASH_PREFIX + cmd
    try:
        p = subprocess.run(
            ["bash", "-c", full], capture_output=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return False, "TIMEOUT"
    out = p.stdout.decode("utf-8", errors="ignore")
    if not out.strip():
        return False, (p.stderr.decode("utf-8", errors="ignore") or "EMPTY OUTPUT")[:300]
    s = out.strip()
    i = s.find("{")
    if i < 0:
        return False, s[:300]
    try:
        return True, json.loads(s[i:])
    except json.JSONDecodeError:
        # 可能前面有 warn 行，尝试逐行解析最后一个 JSON
        for line in reversed(s.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    return True, json.loads(line)
                except json.JSONDecodeError:
                    continue
        return False, s[:300]


def last_week_range():
    now = dt.datetime.now(TZ)
    this_monday = (now - dt.timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return this_monday - dt.timedelta(days=7), this_monday


def parse_ts(v):
    """妙搭应用 updated_at 可能是秒/毫秒/ISO 字符串"""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        v = v / 1000 if v > 1e11 else v
        return dt.datetime.fromtimestamp(v, TZ)
    if isinstance(v, str):
        for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z",
                    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                d = dt.datetime.strptime(v.replace("Z", "+0000"), fmt)
                return d if d.tzinfo else d.replace(tzinfo=TZ)
            except ValueError:
                continue
        try:
            return dt.datetime.fromtimestamp(int(v) / 1000, TZ)
        except (ValueError, TypeError):
            return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--out", default="facts_lark.json")
    ap.add_argument("--watch-apps", default="", help="逗号分隔的 app_id，强制查其 ERROR 日志")
    a = ap.parse_args()

    if a.start and a.end:
        s = dt.datetime.strptime(a.start, "%Y-%m-%d").replace(tzinfo=TZ)
        e = dt.datetime.strptime(a.end, "%Y-%m-%d").replace(tzinfo=TZ)
    else:
        s, e = last_week_range()

    warnings = []

    # 1. 授权检查
    ok, data = run("lark-cli auth status --json")
    authed = False
    who = None
    if ok and isinstance(data, dict):
        d = data.get("data", data)
        blob = json.dumps(d, ensure_ascii=False)
        if '"valid"' in blob or '"ok"' in blob or "user" in blob.lower():
            if "expired" not in blob.lower():
                authed = True
        for k in ("userName", "name", "user_name", "identity"):
            if isinstance(d.get(k), str):
                who = d[k]
                break
    if not authed:
        print("✗ 飞书 user token 无效或已过期，需重新授权")
        print("  执行: lark-cli auth login --scope \"...\" --no-wait --json")
        print("  拿到 verification_url 后: lark-cli auth qrcode <url> --output lark-qr.png（需先 cd 到工作目录）")
        print("  用户扫码确认后: lark-cli auth login --device-code <device_code> --json")
        json.dump({"period": {"start": s.strftime("%Y-%m-%d"), "end": e.strftime("%Y-%m-%d")},
                   "auth_required": True, "warnings": warnings},
                  open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        sys.exit(2)
    print(f"✓ 飞书授权有效 ({who or 'user'})")

    # 2. 妙搭应用
    apps = []
    ok, data = run("lark-cli apps +list --ownership all --page-size 50 --as user --format json")
    if ok:
        items = (data.get("data") or {}).get("items") or []
        for it in items:
            upd = parse_ts(it.get("updated_at") or it.get("updated") or it.get("update_time"))
            apps.append(dict(
                app_id=it.get("app_id") or it.get("id"),
                name=it.get("name") or "(未命名)",
                app_type=it.get("app_type") or it.get("type") or "",
                status=it.get("status") or "",
                updated_at=upd.strftime("%Y-%m-%d %H:%M") if upd else None,
                in_period=bool(upd and s <= upd < e),
            ))
    else:
        warnings.append(f"apps +list 失败: {data}")
    updated = [x for x in apps if x["in_period"]]
    print(f"妙搭应用 {len(apps)} 个，上周有更新 {len(updated)} 个")

    # 3. ERROR 日志
    watch = [x.strip() for x in a.watch_apps.split(",") if x.strip()]
    targets = {x["app_id"]: x["name"] for x in apps if x["app_id"]}
    for w in watch:
        targets.setdefault(w, w)
    logs = []
    for app_id, nm in targets.items():
        ok, data = run(
            f'lark-cli apps +log-list --app-id {app_id} --level ERROR --as user --format json'
        )
        if not ok:
            warnings.append(f"{nm} log-list 失败: {str(data)[:150]}")
            continue
        items = (data.get("data") or {}).get("items") or []
        by_day = Counter()
        samples = []
        for it in items:
            raw = it.get("timestamp_ns") or it.get("timestamp")
            if raw is None:
                continue
            ts = int(raw) / 1e9 if int(raw) > 1e11 else int(raw)
            d = dt.datetime.fromtimestamp(ts, TZ)
            if s <= d < e:
                by_day[d.strftime("%m-%d")] += 1
            body = (it.get("body") or it.get("message") or "").strip()
            if body and body not in samples:
                samples.append(body[:160])
        total_in = sum(by_day.values())
        logs.append(dict(
            app_id=app_id, name=nm,
            error_total=len(items), error_in_period=total_in,
            by_day=dict(sorted(by_day.items())),
            samples=samples[:3],
        ))
        print(f"  {nm}: ERROR 区间内 {total_in} 条 {dict(sorted(by_day.items()))}")

    # 4. 妙记（两种口径）
    minutes = {"as_owner": [], "as_participant": []}
    for key, flag in (("as_owner", "--owner-ids me"), ("as_participant", "--participant-ids me")):
        ok, data = run(
            f"lark-cli minutes +search --start {s:%Y-%m-%d} --end {e:%Y-%m-%d} "
            f"{flag} --page-size 30 --as user --format json"
        )
        if ok:
            items = (data.get("data") or {}).get("items") or []
            minutes[key] = [
                dict(title=it.get("title") or "(无标题)",
                     create_time=it.get("create_time") or it.get("time") or "")
                for it in items
            ]
        else:
            warnings.append(f"minutes +search({key}) 失败: {str(data)[:150]}")
    print(f"妙记: owner {len(minutes['as_owner'])} 条 / participant {len(minutes['as_participant'])} 条")

    # 5. 云文档（需 search:docs:read，失败不致命）
    docs = []
    ok, data = run(
        f"lark-cli drive +search --edited-since {int(s.timestamp())} "
        f"--edited-until {int(e.timestamp())} --page-size 20 --as user --format json"
    )
    if ok:
        items = (data.get("data") or {}).get("items") or (data.get("data") or {}).get("files") or []
        docs = [dict(name=it.get("name") or it.get("title") or "",
                     type=it.get("type") or "", edited=it.get("edit_time") or "")
                for it in items[:20]]
    else:
        warnings.append(f"drive +search 失败（通常缺 search:docs:read 权限）: {str(data)[:120]}")
    print(f"云文档: {len(docs)} 条")

    result = dict(
        period=dict(start=s.strftime("%Y-%m-%d"), end=e.strftime("%Y-%m-%d"),
                    iso_week=s.date().isocalendar()[1]),
        auth=dict(valid=True, user=who),
        apps=apps,
        apps_updated=updated,
        error_logs=logs,
        minutes=minutes,
        docs=docs,
        warnings=warnings,
    )
    json.dump(result, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"→ 已写入 {a.out}")
    if warnings:
        print("⚠ 告警: " + " | ".join(warnings[:3]))


if __name__ == "__main__":
    main()
