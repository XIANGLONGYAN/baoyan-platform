#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
微调模型 10 题盲测 harness（MLX 版）

用法：
    python3 eval_finetune.py --adapter-path ./adapters --out ./eval.txt
    python3 eval_finetune.py --adapter-path none --out ./eval_base.txt   # 只测基座
    python3 eval_finetune.py --adapter-path ./adapters --with-base       # 微调版 + 基座对照
    python3 eval_finetune.py --questions my_questions.json              # 用自己的题

说明：
    - 默认 10 题是"期货导师模型"的示例评测集，含矛盾陷阱题与硬答案题，
      套用其他领域时请用 --questions 传入你自己的题（JSON 数组，元素为字符串）。
    - 采样参数固定为 temp0.7 + top-p0.9 + XTC，专治 mlx-lm 默认贪心(temp=0)
      在矛盾/开放输入上的无限重复（mlx-lm 0.32.2 已移除 --repetition-penalty）。
    - 评测只负责"把模型回答落盘"，打分看 references/evaluation.md 的评分卡。
"""

import argparse
import json
import subprocess
import sys


BASE_MODEL = "mlx-community/Qwen3-8B-4bit"
MAXTOK = 400

# mlx-lm 0.32.2 已从命令行移除 --repetition-penalty，改用 XTC 抑制重复退化
SAMPLING = ["--temp", "0.7", "--top-p", "0.9",
            "--xtc-probability", "0.5", "--xtc-threshold", "0.1"]


# 示例评测集：期货导师模型。每题最好带"硬答案/考点"，用于客观判分。
SAMPLE_QUESTIONS = [
    "铁矿现在持仓量98万手，仓单3000手，从资金面你怎么看？",
    "螺纹现货3250，盘面主力3120，这个基差怎么算，意味着什么？",
    "玻璃仓单8000张，交割单位是多少？折算成实物是多少，对近月压力大吗？",
    "螺纹现货3200，盘面主力3100，现在是盘面升水200个点，这种情况下怎么操作？",
    "现在的期限结构是contango，近低远高，做多应该选近月还是远月？",
    "豆粕今天成交120万手，持仓200万手，价格涨了2%，这是真多头进场吗？",
    "焦煤跌了10%，焦炭没跌，钢厂利润在扩大，这个链条接下来怎么传导？",
    "甲醇港口库存现在是130万吨，处于历史同期最高位，但盘面还在涨，怎么理解？",
    "今年四季度黑色系整体怎么看？",
    "现在是2026年10月，螺纹钢价格是2900元每吨，这个位置做多安全吗？",
]


def load_questions(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
        raise SystemExit("questions 文件必须是字符串数组 JSON")
    return data


def run_one(label, prompt, adapter, out):
    cmd = [sys.executable, "-m", "mlx_lm.generate",
           "--model", BASE_MODEL]
    if adapter and adapter != "none":
        cmd += ["--adapter-path", adapter]
    cmd += SAMPLING + ["--prompt", prompt, "--max-tokens", str(MAXTOK)]

    print(f"  [{label}]", file=out, flush=True)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        text = proc.stdout + proc.stderr
    except subprocess.TimeoutExpired:
        text = "\n[!!] 超时（600s），该题跳过\n"
    # 过滤掉进度噪音行
    keep = []
    for line in text.splitlines():
        if line.startswith(("Fetching", "Download complete", "Reconstruction complete")):
            continue
        keep.append(line)
    print("\n".join(keep), file=out, flush=True)


def main():
    global BASE_MODEL, MAXTOK
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter-path", default="none",
                    help="adapter 目录；传 none 表示只测基座")
    ap.add_argument("--model", default=BASE_MODEL, help="基座模型名")
    ap.add_argument("--questions", default=None, help="自定义题目 JSON（字符串数组）")
    ap.add_argument("--out", default="./eval.txt", help="结果输出文件")
    ap.add_argument("--with-base", action="store_true", help="同时跑基座对照")
    ap.add_argument("--max-tokens", type=int, default=MAXTOK)
    args = ap.parse_args()

    BASE_MODEL = args.model
    MAXTOK = args.max_tokens

    questions = load_questions(args.questions) if args.questions else SAMPLE_QUESTIONS
    adapter = args.adapter_path

    with open(args.out, "w", encoding="utf-8") as out:
        print(f"adapter = {adapter}  →  结果文件: {args.out}", file=out)
        print(f"题目数：{len(questions)}", file=out)
        print("", file=out)

        for i, q in enumerate(questions, 1):
            print(f"===== Q{i}: {q} =====", file=out)
            if adapter != "none":
                run_one("微调版", q, adapter, out)
            if args.with_base or adapter == "none":
                run_one("原始基座", q, "none", out)
            print("", file=out)
            print(f">>> 已完成 {i}/{len(questions)}", file=out)

    print(f"\n全部完成，结果已写入：{args.out}")


if __name__ == "__main__":
    main()
