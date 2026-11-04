#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
解析 collect_lark.sh 采集到的原始 JSON，输出 facts_lark.json

三种模式:
  --check-auth --raw <auth.json>            检查授权是否有效（无效 exit 2）
  --app-ids --raw <apps.json>               输出空格分隔的 app_id
  --raw-dir <dir> --start --end --out       汇总为 facts_lark.json
"""
import argparse
import datetime as dt
import glob
import json
import os
import sys
from collections import Counter

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

TZ = dt.timezone(dt.timedelta(hours=8))


def load_json(path):
    """lark-cli 输出前常有 warn 行，逐行回退解析"""
    try:
        raw = open(path, encoding="utf-8", errors="ignore").read()
    except OSError:
        return None
    raw = raw.strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    for line in reversed(raw.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return None


def parse_ts(v):
    """统一返回 Asia/Shanghai 时区的 datetime。
    ⚠ 妙搭 updated_at 是 UTC ISO 字符串（...Z），必须转 +8，否则日期会差 8 小时导致归属错周。
    """
    if v is None:
        return None
    d = None
    if isinstance(v, (int, float)):
        n = v / 1000 if v > 1e11 else v
        d = dt.datetime.fromtimestamp(n, dt.timezone.utc)
    elif isinstance(v, str):
        v = v.strip()
        if v.isdigit():
            n = int(v)
            d = dt.datetime.fromtimestamp(n / 1000 if n > 1e11 else n, dt.timezone.utc)
        else:
            for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z",
                        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    d = dt.datetime.strptime(v.replace("Z", "+0000"), fmt)
                    break
                except ValueError:
                    continue
            else:
                return None
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(TZ) if d else None


def check_auth(path):
    d = load_json(path)
    if not d:
        print("无法读取 auth 输出")
        return 2
    blob = json.dumps(d, ensure_ascii=False).lower()
    who = None
    dd = d.get("data", d)
    if isinstance(dd, dict):
        for k in ("userName", "name", "user_name"):
            if isinstance(dd.get(k), str):
                who = dd[k]
                break
    if "expired" in blob or "invalid" in blob or '"valid":false' in blob.replace(" ", ""):
        print(f"✗ 飞书授权无效/已过期，需重新授权")
        return 2
    if "user" in blob or "valid" in blob:
        print(f"✓ 飞书授权有效 ({who or 'user'})")
        return 0
    print("? 授权状态未知，按有效继续（若后续命令失败请重新授权）")
    return 0


def dump_app_ids(path):
    d = load_json(path) or {}
    items = (d.get("data") or {}).get("items") or []
    ids = [it.get("app_id") or it.get("id") for it in items]
    ids = [i for i in ids if i]
    print(" ".join(ids))
    return 0


def summarize(raw_dir, start, end, out):
    s = dt.datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=TZ)
    e = dt.datetime.strptime(end, "%Y-%m-%d").replace(tzinfo=TZ)
    warnings = []

    apps = []
    d = load_json(os.path.join(raw_dir, "apps.json"))
    if d:
        for it in (d.get("data") or {}).get("items") or []:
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
        warnings.append("apps.json 读取失败")

    id2name = {x["app_id"]: x["name"] for x in apps if x["app_id"]}

    logs = []
    for p in sorted(glob.glob(os.path.join(raw_dir, "log_*.json"))):
        base = os.path.basename(p)
        app_id = base[len("log_"):-len(".json")]
        d = load_json(p)
        if not d:
            warnings.append(f"{app_id} 日志读取失败")
            continue
        items = (d.get("data") or {}).get("items") or []
        by_day = Counter()
        samples = []
        for it in items:
            raw = it.get("timestamp_ns")
            if raw is None:
                raw = it.get("timestamp")
            if raw is None:
                continue
            try:
                n = int(raw)
            except (ValueError, TypeError):
                continue
            ts = n / 1e9 if n > 1e11 else n
            dd = dt.datetime.fromtimestamp(ts, TZ)
            if s <= dd < e:
                by_day[dd.strftime("%m-%d")] += 1
            body = (it.get("body") or it.get("message") or "").strip()
            if body and body not in samples:
                samples.append(body[:160])
        in_p = sum(by_day.values())
        logs.append(dict(
            app_id=app_id,
            name=id2name.get(app_id, app_id),
            error_total=len(items),          # log-list 返回条数（上限 50）
            error_in_period=in_p,            # 落在统计区间内
            error_outside_period=len(items) - in_p,  # 多为区间之后（今天）
            capped=(len(items) >= 50),       # 触顶说明看不全，只能看最近 50 条
            by_day=dict(sorted(by_day.items())),
            samples=samples[:3],
        ))

    minutes = {}
    for key, fn in (("as_owner", "minutes_owner.json"),
                    ("as_participant", "minutes_participant.json")):
        d = load_json(os.path.join(raw_dir, fn))
        if d:
            items = (d.get("data") or {}).get("items") or []
            minutes[key] = [dict(title=it.get("title") or "(无标题)",
                                 create_time=it.get("create_time") or it.get("time") or "")
                            for it in items]
        else:
            minutes[key] = []
            warnings.append(f"{fn} 读取失败")

    docs = []
    d = load_json(os.path.join(raw_dir, "docs.json"))
    if d:
        data = d.get("data") or {}
        items = data.get("items") or data.get("files") or []
        docs = [dict(name=it.get("name") or it.get("title") or "",
                     type=it.get("type") or "",
                     edited=it.get("edit_time") or "") for it in items[:20]]
    else:
        warnings.append("docs.json 读取失败（通常缺 search:docs:read 权限）")

    result = dict(
        period=dict(start=start, end=end, iso_week=s.date().isocalendar()[1]),
        apps=apps,
        apps_updated=[x for x in apps if x["in_period"]],
        error_logs=logs,
        minutes=minutes,
        docs=docs,
        warnings=warnings,
    )
    json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    print(f"应用 {len(apps)} 个（上周更新 {len(result['apps_updated'])}）")
    for x in result["apps_updated"]:
        print(f"  · {x['name']} 更新于 {x['updated_at']}")
    for x in logs:
        cap = " (触顶50条，看不全)" if x["capped"] else ""
        print(
            f"  ERROR {x['name']}: 区间内 {x['error_in_period']} 条 {x['by_day']}；"
            f"区间外(多为今天) {x['error_outside_period']} 条{cap}"
        )
    if any(x["capped"] for x in logs):
        warnings.append("log-list 仅返回最近 50 条，上周完整报错分布不可回溯，报告须注明此数据缺口")
    print(f"妙记: owner {len(minutes.get('as_owner', []))} / participant {len(minutes.get('as_participant', []))}")
    print(f"云文档: {len(docs)} 条")
    if warnings:
        print("⚠ " + " | ".join(warnings[:4]))
    print(f"→ 已写入 {out}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-auth", action="store_true")
    ap.add_argument("--app-ids", action="store_true")
    ap.add_argument("--raw")
    ap.add_argument("--raw-dir")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--out")
    a = ap.parse_args()

    if a.check_auth:
        sys.exit(check_auth(a.raw))
    if a.app_ids:
        sys.exit(dump_app_ids(a.raw))
    if a.raw_dir and a.start and a.end and a.out:
        sys.exit(summarize(a.raw_dir, a.start, a.end, a.out))
    ap.error("参数不足")
    return 1


if __name__ == "__main__":
    main()
