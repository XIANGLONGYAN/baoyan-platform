#!/usr/bin/env python3
"""把端到端示例整条链从头跑一遍，并核对每一步的关键结论。

为什么要它：验收时要在干净机器上复现示例。手工逐条敲命令容易漏拷宿主写好的文件、
或者把输出写进已有目录被子技能拒绝；这个脚本只按 README 的顺序调用各子技能自己的脚本，
不替它们算任何东西。

用法（子技能和本包放在同一个技能目录下）：
  python3 run_chain.py --out <新输出目录> [--skills <技能根目录>]
不写 --skills 时，默认本文件往上三层就是技能根目录（<根>/new-hire-30day-pack/examples/端到端/）。
退出码：0 全部步骤符合期望；1 有步骤不符合；3 缺子技能或输出目录已存在。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
M = os.path.join(HERE, "材料")
PREP = os.path.join(HERE, "实跑")  # 宿主（AI）写好的中间文件从这里拷：检查项清单、比对、判定、文件信息、问答草稿、知识点、题库、本期更新、评分规则
NEED = ["rule-evidence-checker", "cited-faq-builder", "sop-drill-trainer", "task-followup-ledger", "rule-score-calculator", "new-hire-30day-pack"]


def main():
    try:  # Windows 中文控制台默认 GBK，打不出对勾
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--skills", default=os.path.abspath(os.path.join(HERE, "..", "..", "..")))
    a = ap.parse_args()
    root, out = os.path.abspath(a.skills), os.path.abspath(a.out)
    miss = [s for s in NEED if not os.path.isfile(os.path.join(root, s, "SKILL.md"))]
    if miss:
        print("缺子技能：" + "、".join(miss) + f"（应放在 {root} 下）。可在 SkillHub 搜索 @luluyouweiai 安装。")
        sys.exit(3)
    if os.path.exists(out):
        print(f"输出目录已存在：{out}，请换一个新目录")
        sys.exit(3)
    os.makedirs(out)
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    S = lambda skill, script: os.path.join(root, skill, "scripts", script)
    O = lambda *p: os.path.join(out, *p)
    fails = []

    def run(step, args, codes=(0,)):
        print(f"\n== {step}\n$ python {' '.join(os.path.relpath(x, root) if os.path.isabs(x) else x for x in args)}")
        p = subprocess.run([sys.executable, "-B"] + args, env=env, capture_output=True, text=True, encoding="utf-8")
        print((p.stdout or "").strip()[-1500:])
        if p.returncode not in codes:
            print((p.stderr or "").strip()[-1500:])
            fails.append(f"{step}：退出码 {p.returncode}")
        return p.stdout or ""

    def expect(step, path, needle):
        try:
            text = open(path, encoding="utf-8-sig").read()
        except OSError:
            fails.append(f"{step}：缺文件 {path}")
            return
        ok = needle in text
        print(f"  {'对' if ok else '错'} {os.path.basename(path)} 含「{needle}」")
        if not ok:
            fails.append(f"{step}：{os.path.basename(path)} 里没有「{needle}」")

    # 第 1 步 P0 到岗前材料
    step = "第1步 P0 到岗前材料（rule-evidence-checker）"
    W = O("01-材料工作目录")
    run(step, [S("rule-evidence-checker", "rules_to_items.py"), W, os.path.join(M, "入职规则", "入职材料清单.md")])
    run(step, [S("rule-evidence-checker", "evidence_index.py"), "build", W, os.path.join(M, "新人甲-入职材料")])
    for f in ("检查项清单.csv", "比对.json", "判定.json"):
        shutil.copyfile(os.path.join(PREP, "01-材料工作目录", f), os.path.join(W, f))
    run(step, [S("rule-evidence-checker", "cross_check.py"), W])
    run(step, [S("rule-evidence-checker", "matrix_export.py"), "export", W, O("01-材料核对结果")])
    expect(step, O("01-材料核对结果", "审查意见.md"), "不符合 1 项、缺证据 1 项")

    # 第 2 步 P1 首日制度问答
    step = "第2步 P1 首日制度问答（cited-faq-builder）"
    F, Q = S("cited-faq-builder", "faqkit.py"), O("02-首日问答")
    run(step, [F, "chunk", os.path.join(M, "首日制度"), "-o", Q, "--meta", os.path.join(PREP, "02-文件信息.csv")])
    run(step, [F, "check", os.path.join(Q, "知识条.csv"), "-o", Q])
    expect(step, os.path.join(Q, "冲突与过期清单.md"), "用户标注：废止（涉及 2 条）")
    kb = os.path.join(Q, "知识条-已标注.csv")
    so = run(step + "·第1轮引用核查（应报 2 处错误）", [F, "cite", os.path.join(PREP, "02-FAQ草稿-第1轮.md"), "--kb", kb,
                                               "-o", os.path.join(Q, "引用核查-第1轮")], codes=(1,))
    if "错误 2" not in so:
        fails.append(step + "：第 1 轮引用核查期望错误 2")
    so = run(step + "·第2轮引用核查", [F, "cite", os.path.join(PREP, "02-FAQ草稿.md"), "--kb", kb,
                                    "-o", os.path.join(Q, "引用核查")])
    if "错误 0" not in so:
        fails.append(step + "：第 2 轮引用核查期望错误 0")
    run(step, [F, "export", os.path.join(PREP, "02-FAQ草稿.md"), "--kb", kb, "-o", os.path.join(Q, "FAQ.md"),
               "--docx", os.path.join(Q, "FAQ.docx"), "--title", "示例智能装备 新员工首日问答"])
    expect(step, os.path.join(Q, "FAQ.md"), "共 7 问")

    # 第 3 步 P4 岗位测评
    step = "第3步 P4 岗位测评（sop-drill-trainer）"
    T, sop = S("sop-drill-trainer", "trainer.py"), os.path.join(M, "岗位SOP", "售后上门服务SOP.md")
    pts, quiz = os.path.join(PREP, "03-知识点.json"), os.path.join(PREP, "03-题库.json")
    run(step, [T, "extract", "--source", sop, "--out", O("03-考练-原文整理")])
    run(step, [T, "check", "--source", sop, "--points", pts, "--quiz", quiz, "--out", O("03-题库检查.json")])
    expect(step, O("03-题库检查.json"), '"coverage_pct": 100.0')
    run(step, [T, "build", "--source", sop, "--points", pts, "--quiz", quiz, "--out", O("03-考练包")])
    run(step, [T, "grade", "--source", sop, "--points", pts, "--quiz", quiz,
               "--answers", os.path.join(M, "测评作答-第14天.csv"), "--students", os.path.join(M, "测评名单.json"),
               "--out", O("03-成绩包")])
    expect(step, O("03-成绩包", "成绩.csv"), "新人甲,85,100,0,完成,85.0")
    expect(step, O("03-成绩包", "成绩.csv"), "新人乙,0,100,0,完成,0.0")

    # 第 4 步 P2 带教督办
    step = "第4步 P2 带教督办（task-followup-ledger）"
    run(step, [S("task-followup-ledger", "ledger.py"), "run", "--updates", os.path.join(PREP, "04-本期更新.json"),
               "--as-of", "2026-10-21", "--days", "natural", "--title", "示例智能装备 9 月入职带教督办",
               "--output", O("04-带教督办台账")])
    expect(step, O("04-带教督办台账", "督办台账.csv"), "自报完成·缺证据")

    # 第 5 步 P5 复盘评分
    step = "第5步 P5 复盘评分（rule-score-calculator）"
    run(step, [S("rule-score-calculator", "calc.py"), "--rules", os.path.join(PREP, "05-复盘评分规则.json"),
               "--data", os.path.join(M, "三十天复盘实绩.csv"), "--output", O("05-复盘评分")])
    expect(step, O("05-复盘评分", "得分表.csv"), "新人甲,售后,OK,84.2")
    expect(step, O("05-复盘评分", "得分表.csv"), "新人乙,售后,BLOCKED")

    # 第 6 步 带教门禁（用本次复跑出来的台账和成绩）
    step = "第6步 带教门禁（onboard_gate.py）"
    run(step, [S("new-hire-30day-pack", "onboard_gate.py"), "--matrix", os.path.join(M, "带教矩阵-2026-10-21.csv"),
               "--roster", os.path.join(M, "新人名单.csv"), "--as-of", "2026-10-21",
               "--ledger", O("04-带教督办台账", "督办台账.csv"), "--answers", os.path.join(M, "测评作答-第14天.csv"),
               "--scores", O("03-成绩包", "成绩.csv"), "--detail", O("03-成绩包", "逐题得分.csv"),
               "--drill-check", O("03-考练包", "检查报告.json"), "--pass-pct", "80", "--output", O("06-带教门禁")])
    try:
        r = json.load(open(O("06-带教门禁", "结果.json"), encoding="utf-8"))["新人"]
        for who, v in (("新人甲", "85/100（85.0%）"), ("新人乙", "未考")):
            ok = r[who]["测评"] == v
            print(f"  {'对' if ok else '错'} {who} 测评：{r[who]['测评']}")
            if not ok:
                fails.append(f"{step}：{who} 测评期望「{v}」")
        for who in ("新人甲", "新人乙"):
            ok = r[who]["结论"].startswith("带教进行中")
            print(f"  {'对' if ok else '错'} {who}：{r[who]['结论']}")
            if not ok:
                fails.append(f"{step}：{who} 期望“带教进行中”")
        if "串档" not in r["新人乙"]["阶段"][2]["原因"]:
            fails.append(f"{step}：新人乙 P2 期望判串档")
    except (OSError, KeyError, ValueError, IndexError) as e:
        fails.append(f"{step}：读不到结果（{e}）")


    print("\n结果：" + ("全部步骤符合期望" if not fails else "有不符合：\n- " + "\n- ".join(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
