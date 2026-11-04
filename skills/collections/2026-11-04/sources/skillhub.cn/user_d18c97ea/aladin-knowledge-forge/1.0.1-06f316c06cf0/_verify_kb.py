#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
_verify_kb.py —— aladin-knowledge-forge 端到端自检
跑通 归一 -> 知识 -> 报告 三段式，并对产出做断言校验：
  1. ingest 产出 ir.json 且含 >=1 条有效记录
  2. build 产出 build.json 且 notes 数 == ir 记录数
  3. 至少 1 篇被 PARA 归类到非「未分类」
  4. 至少 1 条显式或隐式双向链接（links_out 或 links_in 非空）
  5. 每个 note 有 layer4_oneliner 与 >=1 原子卡
  6. 三件套文件存在（html/md/csv）且非空
  7. 全文（SKILL.md + 脚本 + references）不含 U+FFFD 乱码
断言全绿退出 0，任一失败退出 1。
"""
import json
import os
import subprocess
import sys
import glob

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
SAMPLE_DIR = os.path.join(HERE, "samples")
OUT = os.path.join(HERE, "sample-output")
IR = os.path.join(OUT, "ir.json")
BUILD = os.path.join(OUT, "build.json")

CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append((name, cond, detail))
    print(("✅" if cond else "❌") + f" {name}" + (f" — {detail}" if detail else ""))


def main():
    # 1. ingest
    r = subprocess.run([PY, os.path.join(HERE, "scripts", "knowledge_ingest.py"),
                        os.path.join(SAMPLE_DIR, "notes_sample.md"),
                        os.path.join(SAMPLE_DIR, "notes_batch.csv"),
                        "--out", IR], capture_output=True, text=True)
    check("ingest 退出码0", r.returncode == 0, r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "")
    if not os.path.exists(IR):
        check("ir.json 存在", False)
    else:
        ir = json.load(open(IR, encoding="utf-8"))
        check("ir 含>=1记录", len(ir.get("records", [])) >= 1, f"{len(ir.get('records', []))} 篇")

    # 2. build
    r = subprocess.run([PY, os.path.join(HERE, "scripts", "knowledge_build.py"), IR, "--out", BUILD],
                       capture_output=True, text=True)
    check("build 退出码0", r.returncode == 0, r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "")
    build = json.load(open(BUILD, encoding="utf-8"))
    n_notes = len(build.get("notes", []))
    n_ir = len(ir.get("records", []))
    check("build 笔记数==ir记录数", n_notes == n_ir, f"{n_notes} vs {n_ir}")

    # 3. PARA 分类
    classified = [n for n in build["notes"] if n["domain"] != "未分类"]
    check("至少1篇非未分类", len(classified) >= 1, f"{len(classified)}/{n_notes}")

    # 4. 双向链接
    linked = [n for n in build["notes"]
              if (n["links_out_explicit"] or n["links_out_implicit"] or n["links_in"])]
    check("至少1条双向链接", len(linked) >= 1, f"{len(linked)}/{n_notes}")

    # 5. 摘要与原子
    ok_summary = all(n.get("summary", {}).get("layer4_oneliner") for n in build["notes"])
    ok_atom = all(n.get("atom_count", 0) >= 1 for n in build["notes"])
    check("每篇有一句话摘要", ok_summary)
    check("每篇>=1原子卡", ok_atom)

    # 6. 三件套
    for fn in ("kb_dashboard.html", "kb_handbook.md", "kb_matrix.csv"):
        p = os.path.join(OUT, fn)
        check(f"产物存在且非空: {fn}", os.path.exists(p) and os.path.getsize(p) > 0,
              f"{os.path.getsize(p)}B" if os.path.exists(p) else "缺失")

    # 7. 无乱码 U+FFFD
    bad = 0
    for fp in glob.glob(os.path.join(HERE, "**", "*.py"), recursive=True) + \
           glob.glob(os.path.join(HERE, "**", "*.md"), recursive=True):
        if "__pycache__" in fp:
            continue
        txt = open(fp, encoding="utf-8").read()
        bad += txt.count("\ufffd")
    check("全文无U+FFFD乱码", bad == 0, f"{bad} 处" if bad else "")

    passed = sum(1 for _, c, _ in CHECKS if c)
    total = len(CHECKS)
    print(f"\n==== {passed}/{total} 断言通过 ====")
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
