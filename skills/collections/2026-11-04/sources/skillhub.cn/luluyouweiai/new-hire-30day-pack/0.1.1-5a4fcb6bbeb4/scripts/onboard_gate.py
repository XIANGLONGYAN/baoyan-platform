#!/usr/bin/env python3
"""入职三十天门禁：按「新人 × 阶段」矩阵判断每个阶段能不能放行、每位新人带教走到哪一步。

为什么要脚本：入职带教最常见的错是“没考的人被记成 0 分或者干脆算通过”“考试代替了实操”
“本人或借来的账号给自己开权限”“一个人的材料混进另一个人的档案”。这些在两三个人时
还看得住，人一多就靠记忆了；第几天该完成什么、逾期几天，也不该心算。

只用 Python 3 标准库。用法：
  python onboard_gate.py --matrix 带教矩阵.csv --roster 新人名单.csv --as-of 2026-10-21 \
      [--ledger 督办台账.csv] [--answers 作答.csv --scores 成绩.csv --detail 逐题得分.csv] \
      [--drill-check 检查报告.json] [--pass-pct 80] [--nodes 阶段.json] --output 新输出目录
  python onboard_gate.py --selftest
退出码：0 跑完（放不放行看报告）；3 输入错误。
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from decimal import Decimal, InvalidOperation

# 默认阶段：编号、名称、前置、第几天前完成（相对到岗日）、谁来确认。
# confirm：any=非本人即可；mentor=必须是名单里的导师；manager=必须是名单里的主管。
DEFAULT_NODES = [
    {"id": "P0", "name": "到岗前材料", "after": [], "day": 0, "confirm": "any"},
    {"id": "P1", "name": "首日制度与权限", "after": [], "day": 1, "confirm": "any"},
    {"id": "P2", "name": "首周跟岗", "after": ["P1"], "day": 7, "confirm": "mentor"},
    {"id": "P3", "name": "第二周实操", "after": ["P2"], "day": 14, "confirm": "mentor"},
    {"id": "P4", "name": "岗位测评", "after": ["P2"], "day": 14, "confirm": "any", "exam": True},
    {"id": "P5", "name": "三十天复盘", "after": ["P0", "P1", "P2", "P3", "P4"], "day": 30, "confirm": "manager"},
]
STATES = {"未开始", "进行中", "已完成", "不适用"}
LEDGER_CLOSED = {"已销号", "已取消"}
SPLIT = re.compile(r"[；;、,，\s]+")


class InputError(Exception):
    pass


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in rows]


def need_cols(rows, cols, name):
    if not rows:
        raise InputError(f"{name} 没有数据行")
    miss = [c for c in cols if c not in rows[0]]
    if miss:
        raise InputError(f"{name} 缺列：{'、'.join(miss)}（现有列：{'、'.join(rows[0].keys())}）")


def parse_date(s, where):
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        raise InputError(f"{where} 日期「{s}」请写成 YYYY-MM-DD")


def load_nodes(path):
    nodes = DEFAULT_NODES if not path else json.load(open(path, encoding="utf-8"))
    ids = [n["id"] for n in nodes]
    if len(set(ids)) != len(ids):
        raise InputError("阶段编号重复")
    for i, n in enumerate(nodes):
        if n.get("confirm", "any") not in ("any", "mentor", "manager"):
            raise InputError(f"阶段 {n['id']} 的 confirm 只能是 any / mentor / manager")
        for a in n.get("after", []):
            if a not in ids or ids.index(a) >= i:
                raise InputError(f"阶段 {n['id']} 的前置 {a} 不存在或排在它后面，请按干活顺序排列")
    if nodes[-1].get("confirm") != "manager":
        raise InputError("最后一个阶段必须由主管确认（confirm: manager）")
    return nodes


def match_node(text, nodes):
    t = text.strip()
    for n in nodes:
        if t == n["id"] or t == n["name"] or t.startswith(n["id"] + " ") or t.startswith(n["id"] + "-"):
            return n["id"]
    return None


def load_exam(answers, scores, detail):
    """返回 {代号: 考试情况}。没交任何作答的人记“未考”，不管成绩表里写的是不是 0。"""
    took = {}
    if answers:
        rows = read_csv(answers)
        need_cols(rows, ["student", "qid", "answer"], "作答表（sop-drill-trainer 的 作答.csv）")
        for r in rows:
            if r["answer"]:
                took[r["student"]] = took.get(r["student"], 0) + 1
    sc = {}
    if scores:
        rows = read_csv(scores)
        need_cols(rows, ["student", "earned", "max", "pending_max", "score_pct"], "成绩表（sop-drill-trainer 的 成绩.csv）")
        for r in rows:
            sc[r["student"]] = r
    sums = {}
    if detail:
        rows = read_csv(detail)
        need_cols(rows, ["student", "qid", "earned"], "逐题得分表")
        for r in rows:
            try:
                sums[r["student"]] = sums.get(r["student"], Decimal(0)) + Decimal(r["earned"] or "0")
            except InvalidOperation:
                raise InputError(f"逐题得分表里 {r['student']} {r['qid']} 的得分「{r['earned']}」不是数字")
    return took, sc, sums


def evaluate(matrix, roster, nodes, as_of, ctx):
    need_cols(matrix, ["代号", "阶段", "状态", "证据"], "带教矩阵")
    errors, cells = [], {}
    names = list(roster)
    for i, r in enumerate(matrix, start=2):
        where = f"带教矩阵第{i}行"
        if r["代号"] not in roster:
            errors.append(f"{where} 代号「{r['代号']}」不在新人名单里，未参与判断")
            continue
        nid = match_node(r["阶段"], nodes)
        if not nid:
            raise InputError(f"{where} 阶段「{r['阶段']}」认不出，请写阶段编号（如 P3）或名称")
        if r["状态"] not in STATES:
            raise InputError(f"{where} 状态只能是 {'/'.join(sorted(STATES))}，现在是「{r['状态']}」")
        if (r["代号"], nid) in cells:
            raise InputError(f"{where} 与第{cells[(r['代号'], nid)]['_row']}行重复（同一人同一阶段只能一行）")
        r["_row"] = i
        cells[(r["代号"], nid)] = r
    ledger, (took, sc, sums) = ctx.get("ledger"), ctx.get("exam", ({}, {}, {}))
    drill = ctx.get("drill")
    result = {}
    final = nodes[-1]["id"]
    for p in names:
        info = roster[p]
        start = info["到岗日"]
        day_now = (as_of - start).days
        passed, out, exam_note = {}, [], ""
        for n in nodes:
            r = cells.get((p, n["id"]))
            reasons = []
            filled = r["状态"] if r else "（缺行）"
            if not r:
                reasons.append("矩阵里没有这一行，按未开始处理")
            elif r["状态"] in ("未开始", "进行中"):
                reasons.append(f"阶段状态为{r['状态']}")
            elif r["状态"] == "不适用":
                if not r.get("备注") or not r.get("确认人"):
                    reasons.append("标了不适用，但缺理由（备注）或确认人")
                if n["id"] == final:
                    reasons.append("最后的主管复盘不能标不适用，须实际确认完成")
            elif not r["证据"]:
                reasons.append("标了已完成，但没有挂证据")
            if r and r["状态"] in ("已完成", "不适用"):
                blocked = [a for a in n.get("after", []) if not passed.get(a)]
                if blocked:
                    reasons.append("跳关：前置 " + "、".join(blocked) + " 还没放行")
                who = r.get("确认人", "")
                role = n.get("confirm", "any")
                if r["状态"] in ("已完成", "不适用"):
                    if not who:
                        reasons.append("缺确认人")
                    elif who == p:
                        reasons.append("确认人是新人本人，本人不能给自己确认")
                    elif role == "mentor" and who != info["导师"]:
                        reasons.append(f"本阶段须由导师 {info['导师']} 确认，现在是「{who}」")
                    elif role == "manager" and who != info["主管"]:
                        reasons.append(f"本阶段须由主管 {info['主管']} 确认，现在是「{who}」")
                    if role in ("mentor", "manager") or n["id"] == final or r.get("确认日期"):
                        try:
                            confirmed_on = dt.date.fromisoformat(r.get("确认日期", ""))
                            if confirmed_on > as_of:
                                reasons.append("确认日期晚于统计日，不能提前放行")
                        except ValueError:
                            reasons.append("缺有效的确认日期（YYYY-MM-DD）")
                if ledger is not None and r.get("关联事项ID"):
                    for tid in [t for t in SPLIT.split(r["关联事项ID"]) if t]:
                        st = ledger.get(tid)
                        if st is None:
                            reasons.append(f"关联事项 {tid} 在督办台账里找不到")
                        elif st not in LEDGER_CLOSED:
                            reasons.append(f"关联事项 {tid} 状态为「{st}」，未销号")
            # 个人材料隔离：证据或备注里出现别人的代号，说明档案可能串了
            if r:
                text = (r.get("证据", "") + " " + r.get("备注", ""))
                others = [o for o in names if o != p and o in text]
                if others:
                    reasons.append("证据里出现了其他新人的代号（" + "、".join(others) + "），疑似串档，请按人分开存放")
            if n.get("exam"):
                if drill is not None and (not drill.get("ok") or float(drill.get("coverage_pct", 0)) < 100):
                    reasons.append("题库检查没通过或必考覆盖率不足 100%（考题没有全部回到 SOP 原文）")
                if ctx.get("has_exam"):
                    if took.get(p, 0) == 0:
                        extra = ""
                        if p in sc and sc[p]["earned"] in ("0", "0.0"):
                            extra = "（成绩表里的 0 分是考练脚本把漏答计零，不能当成绩用）"
                        reasons.append("未考：作答表里没有本人任何作答，不算 0 分，也不算通过" + extra)
                        exam_note = "未考"
                    elif p not in sc:
                        reasons.append("作答表有本人作答，但成绩表里没有，先跑评分")
                    else:
                        s = sc[p]
                        if s["pending_max"] not in ("", "0", "0.0"):
                            reasons.append(f"有情景题待评（待评满分 {s['pending_max']}），成绩未定")
                            exam_note = "待评"
                        else:
                            exam_note = f"{s['earned']}/{s['max']}（{s['score_pct']}%）"
                            if p in sums and sums[p] != Decimal(s["earned"]):
                                reasons.append(f"成绩表 {s['earned']} 分 ≠ 逐题得分合计 {sums[p]}，分数复算不上")
                            if ctx.get("pass_pct") is not None and Decimal(s["score_pct"]) < ctx["pass_pct"]:
                                reasons.append(f"得分率 {s['score_pct']}% 低于用户给定的合格线 {ctx['pass_pct']}%，按薄弱点复练后再测")
            due = start + dt.timedelta(days=int(n.get("day", 0)))
            ok = not reasons
            passed[n["id"]] = ok
            late = (as_of - due).days if (not ok and as_of > due) else 0
            out.append({"阶段": n["id"], "名称": n["name"], "应完成日": str(due), "填报状态": filled,
                        "放行": "放行" if ok else "不放行", "逾期天数": late,
                        "原因": "；".join(dict.fromkeys(reasons))})
        if passed[final]:
            r = cells[(p, final)]
            status = f"三十天带教完成（主管确认：{r['确认人']}，{r['确认日期']}）"
        elif all(passed[n["id"]] for n in nodes[:-1]):
            status = "待主管复盘确认（各阶段已放行，未见有效的主管确认）"
        else:
            late = [o["阶段"] + o["名称"] for o in out if o["逾期天数"] > 0]
            status = f"带教进行中（到岗第 {day_now} 天）" + ("；逾期：" + "、".join(late) if late else "")
        result[p] = {"岗位": info["岗位"], "到岗日": str(start), "测评": exam_note, "结论": status, "阶段": out}
    return result, errors


def write_outputs(outdir, as_of, result, errors, inputs):
    if os.path.exists(outdir):
        raise InputError(f"输出目录已存在：{outdir}。请换一个新目录，避免覆盖上次结果")
    os.makedirs(outdir)
    with open(os.path.join(outdir, "带教检查.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["代号", "阶段", "名称", "应完成日", "填报状态", "放行判定", "逾期天数", "原因"])
        for p, v in result.items():
            for n in v["阶段"]:
                w.writerow([p, n["阶段"], n["名称"], n["应完成日"], n["填报状态"], n["放行"], n["逾期天数"], n["原因"]])
    lines = [f"# 入职三十天带教检查（统计日 {as_of}）", "",
             "本表只判断各阶段的证据、顺序、确认人和测评记录是否齐；“带教完成”只表示矩阵里有主管的确认记录，"
             "不是转正、录用或辞退结论，也不替代劳动法律意见。", "",
             "## 新人结论", "", "| 代号 | 岗位 | 到岗日 | 测评 | 结论 |", "|---|---|---|---|---|"]
    for p, v in result.items():
        lines.append(f"| {p} | {v['岗位']} | {v['到岗日']} | {v['测评'] or '—'} | {v['结论']} |")
    lines += ["", "## 新人 × 阶段", ""]
    for p, v in result.items():
        lines += [f"### {p}", "", "| 阶段 | 应完成日 | 填报状态 | 判定 | 逾期天数 | 原因 |", "|---|---|---|---|---|---|"]
        for n in v["阶段"]:
            lines.append(f"| {n['阶段']} {n['名称']} | {n['应完成日']} | {n['填报状态']} | {n['放行']} | "
                         f"{n['逾期天数'] or '—'} | {n['原因'] or '—'} |")
        lines.append("")
    if errors:
        lines += ["## 未参与判断的行（请处理后重跑）", ""] + [f"- {x}" for x in errors] + [""]
    lines += ["## 输入文件校验值", ""] + [f"- {k}：`{v}`" for k, v in inputs.items()]
    with open(os.path.join(outdir, "带教检查.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(outdir, "结果.json"), "w", encoding="utf-8") as f:
        json.dump({"统计日": str(as_of), "新人": result, "未参与判断": errors, "输入": inputs},
                  f, ensure_ascii=False, indent=2)


def run(a):
    as_of = parse_date(a.as_of, "--as-of")
    nodes = load_nodes(a.nodes)
    rr = read_csv(a.roster)
    need_cols(rr, ["代号", "岗位", "到岗日", "导师", "主管"], "新人名单")
    roster = {}
    for i, r in enumerate(rr, start=2):
        if r["代号"] in roster:
            raise InputError(f"新人名单第{i}行 代号「{r['代号']}」重复")
        r["到岗日"] = parse_date(r["到岗日"], f"新人名单第{i}行")
        roster[r["代号"]] = r
    files = [a.matrix, a.roster] + [x for x in (a.ledger, a.answers, a.scores, a.detail, a.drill_check) if x]
    inputs = {os.path.basename(p): sha256(p) for p in files}
    ctx = {}
    if a.ledger:
        lr = read_csv(a.ledger)
        need_cols(lr, ["事项ID", "状态"], "督办台账")
        ctx["ledger"] = {r["事项ID"]: r["状态"] for r in lr}
    if a.answers or a.scores:
        if not (a.answers and a.scores):
            raise InputError("--answers 和 --scores 要一起给：没有作答表就分不清“0 分”和“没考”")
        ctx["exam"] = load_exam(a.answers, a.scores, a.detail)
        ctx["has_exam"] = True
    if a.drill_check:
        ctx["drill"] = json.load(open(a.drill_check, encoding="utf-8"))
    if a.pass_pct is not None:
        try:
            ctx["pass_pct"] = Decimal(a.pass_pct)
        except InvalidOperation:
            raise InputError("--pass-pct 要写数字，如 80")
    result, errors = evaluate(read_csv(a.matrix), roster, nodes, as_of, ctx)
    write_outputs(a.output, as_of, result, errors, inputs)
    for p, v in result.items():
        print(f"{p}：{v['结论']}")
    print(f"已生成 {a.output}（未参与判断的行 {len(errors)} 条）")


def selftest():
    d = tempfile.mkdtemp()
    j = lambda *p: os.path.join(d, *p)

    def wcsv(name, header, rows):
        with open(j(name), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)

    wcsv("r.csv", ["代号", "岗位", "到岗日", "导师", "主管"],
         [["甲", "售后", "2026-09-01", "王导", "赵主管"], ["乙", "售后", "2026-09-01", "陈导", "赵主管"]])
    H = ["代号", "阶段", "状态", "证据", "关联事项ID", "确认人", "确认日期", "备注"]

    def full(p, mentor):
        return [[p, "P0", "已完成", f"{p}-材料.csv", "", "人事", "2026-09-01", ""],
                [p, "P1", "已完成", f"{p}-权限单", "", "IT", "2026-09-02", ""],
                [p, "P2", "已完成", f"{p}-跟岗记录", "", mentor, "2026-09-08", ""],
                [p, "P3", "已完成", f"{p}-实操评价", "", mentor, "2026-09-15", ""],
                [p, "P4", "已完成", "成绩包", "", "人事", "2026-09-15", ""],
                [p, "P5", "已完成", f"{p}-复盘记录", "", "赵主管", "2026-10-01", ""]]
    m = full("甲", "王导") + full("乙", "陈导")
    m[7][5] = "乙"                      # 乙 P1 本人确认
    m[3][3] = "甲-实操评价；乙-照片"      # 甲 P3 证据串档
    m[0][4] = "T-1"
    m.append(["丙", "P0", "已完成", "x", "", "人事", "2026-09-01", ""])
    wcsv("m.csv", H, m)
    wcsv("l.csv", ["事项ID", "状态"], [["T-1", "进行中"]])
    wcsv("a.csv", ["student", "qid", "answer"], [["甲", "Q1", "A"], ["甲", "Q2", "B"]])
    wcsv("s.csv", ["student", "earned", "max", "pending_max", "status", "score_pct"],
         [["甲", "70", "100", "0", "完成", "70.0"], ["乙", "0", "100", "0", "完成", "0.0"]])
    wcsv("dd.csv", ["student", "qid", "earned"], [["甲", "Q1", "50"], ["甲", "Q2", "15"]])
    json.dump({"ok": True, "coverage_pct": 100.0}, open(j("chk.json"), "w"))
    ns = argparse.Namespace(matrix=j("m.csv"), roster=j("r.csv"), as_of="2026-10-05", ledger=j("l.csv"),
                            answers=j("a.csv"), scores=j("s.csv"), detail=j("dd.csv"), drill_check=j("chk.json"),
                            pass_pct="80", nodes=None, output=j("out"))
    run(ns)
    r = json.load(open(j("out", "结果.json"), encoding="utf-8"))
    A = {n["阶段"]: n for n in r["新人"]["甲"]["阶段"]}
    B = {n["阶段"]: n for n in r["新人"]["乙"]["阶段"]}
    assert "T-1" in A["P0"]["原因"] and A["P0"]["逾期天数"] == 34, A["P0"]
    assert "串档" in A["P3"]["原因"]
    assert "复算不上" in A["P4"]["原因"] and "低于用户给定的合格线" in A["P4"]["原因"], A["P4"]
    assert "本人不能给自己确认" in B["P1"]["原因"]
    assert "未考" in B["P4"]["原因"] and "漏答计零" in B["P4"]["原因"], B["P4"]
    assert r["新人"]["乙"]["测评"] == "未考"
    assert "跳关" in B["P2"]["原因"]
    assert any("丙" in x for x in r["未参与判断"])
    # 干净的一人：全部放行才“带教完成”；主管换人、缺确认日期都不放行
    wcsv("r2.csv", ["代号", "岗位", "到岗日", "导师", "主管"], [["甲", "售后", "2026-09-01", "王导", "赵主管"]])
    wcsv("m2.csv", H, full("甲", "王导"))
    wcsv("s2.csv", ["student", "earned", "max", "pending_max", "status", "score_pct"], [["甲", "90", "100", "0", "完成", "90.0"]])
    base = {**vars(ns), "roster": j("r2.csv"), "matrix": j("m2.csv"), "scores": j("s2.csv"), "detail": None, "ledger": None}
    run(argparse.Namespace(**{**base, "output": j("out2")}))
    r2 = json.load(open(j("out2", "结果.json"), encoding="utf-8"))
    assert r2["新人"]["甲"]["结论"].startswith("三十天带教完成（主管确认：赵主管"), r2["新人"]["甲"]["结论"]
    m3 = full("甲", "王导")
    m3[5][5] = "王导"
    m3[2][5] = "李同事"
    wcsv("m3.csv", H, m3)
    run(argparse.Namespace(**{**base, "matrix": j("m3.csv"), "output": j("out3")}))
    r3 = json.load(open(j("out3", "结果.json"), encoding="utf-8"))["新人"]["甲"]
    assert "须由导师 王导 确认" in r3["阶段"][2]["原因"] and "须由主管 赵主管 确认" in r3["阶段"][5]["原因"]
    wcsv("s4.csv", ["student", "earned", "max", "pending_max", "status", "score_pct"], [["甲", "60", "100", "20", "待评", "60.0"]])
    run(argparse.Namespace(**{**base, "scores": j("s4.csv"), "output": j("out4")}))
    r4 = json.load(open(j("out4", "结果.json"), encoding="utf-8"))["新人"]["甲"]
    assert "待评" in r4["阶段"][4]["原因"] and r4["结论"].startswith("带教进行中")
    try:
        run(argparse.Namespace(**{**base, "answers": None, "output": j("out5")}))
        raise AssertionError("只给成绩不给作答应拒绝")
    except InputError:
        pass
    try:
        run(argparse.Namespace(**{**base, "output": j("out")}))
        raise AssertionError("应拒绝覆盖")
    except InputError:
        pass
    # 不适用也须遵守身份和日期规则，最后复盘不得跳过。
    roster = {"甲": {"岗位": "售后", "到岗日": dt.date(2026, 9, 1), "导师": "王导", "主管": "赵主管"}}
    def check_rows(rows):
        matrix = [dict(zip(H, row)) for row in rows]
        return evaluate(matrix, roster, DEFAULT_NODES, dt.date(2026, 10, 5), {})[0]["甲"]
    for nid, who, message in (("P1", "甲", "本人不能给自己确认"),
                              ("P3", "李同事", "须由导师"), ("P5", "王导", "须由主管")):
        rows = full("甲", "王导")
        idx = int(nid[1:])
        rows[idx][2], rows[idx][5], rows[idx][7] = "不适用", who, "示例理由"
        checked = check_rows(rows)
        assert message in checked["阶段"][idx]["原因"], checked
        assert not checked["结论"].startswith("三十天带教完成"), checked
    rows = full("甲", "王导")
    rows[-1][2], rows[-1][7] = "不适用", "示例理由"
    assert "不能标不适用" in check_rows(rows)["阶段"][-1]["原因"]
    for idx in (1, 3, 5):
        rows = full("甲", "王导")
        rows[idx][6] = "2026-10-06"
        checked = check_rows(rows)
        assert "晚于统计日" in checked["阶段"][idx]["原因"], checked
        assert not checked["结论"].startswith("三十天带教完成"), checked
    shutil.rmtree(d, ignore_errors=True)
    print("SELFTEST OK")


def main():
    if "--selftest" in sys.argv:
        selftest()
        return
    ap = argparse.ArgumentParser(description="入职三十天门禁：新人 × 阶段放行判断")
    ap.add_argument("--matrix", required=True, help="带教矩阵.csv：代号,阶段,状态,证据[,关联事项ID,确认人,确认日期,备注]")
    ap.add_argument("--roster", required=True, help="新人名单.csv：代号,岗位,到岗日,导师,主管（只用代号，不放证件号和联系方式）")
    ap.add_argument("--as-of", required=True, help="统计日 YYYY-MM-DD")
    ap.add_argument("--ledger", help="task-followup-ledger 输出的 督办台账.csv")
    ap.add_argument("--answers", help="sop-drill-trainer 的 作答.csv，用来分清“没考”和“0 分”")
    ap.add_argument("--scores", help="sop-drill-trainer 输出的 成绩.csv")
    ap.add_argument("--detail", help="sop-drill-trainer 输出的 逐题得分.csv，用来复算总分")
    ap.add_argument("--drill-check", help="sop-drill-trainer 输出的 检查报告.json（题目是否全部回到 SOP）")
    ap.add_argument("--pass-pct", help="用户给定的测评合格线（得分率，如 80）；不给就不比")
    ap.add_argument("--nodes", help="自定义阶段 JSON（按干活顺序，最后一个由主管确认）")
    ap.add_argument("--output", required=True, help="新输出目录")
    try:
        run(ap.parse_args())
    except InputError as e:
        print(f"输入错误：{e}", file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()
