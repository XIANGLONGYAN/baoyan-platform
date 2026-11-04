#!/usr/bin/env python3
"""科研项目的阶段管理：建立项目文档、查看进度与下一步、记录实验日志。

用法：
    python research_project.py init 项目文件夹 --title "fMRI 头动对功能连接的影响"
    python research_project.py status 项目文件夹
    python research_project.py log 项目文件夹 --name "基线 36P" --config cfg.yaml --result "FC-QC r=0.12" [--note "..."]

init 生成 7 个阶段文档（选题卡、文献矩阵、实验计划、实验日志、写作大纲、投稿清单、审稿回复），不覆盖已有文件。
status 读取各文档中的检查项（- [ ] / - [x]），给出每个阶段的完成度、当前所处阶段和接下来最该做的 3 件事。
log 在实验日志中追加一条记录，自动写入时间、git 提交号（若在 git 仓库中）和配置文件内容摘要。
"""
import argparse
import datetime as dt
import hashlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "..", "assets", "templates")
STAGES = [
    ("01_选题卡.md", "选题"),
    ("02_文献矩阵.md", "文献调研"),
    ("03_实验计划.md", "实验设计"),
    ("04_实验日志.md", "实验执行"),
    ("05_写作大纲.md", "论文写作"),
    ("06_投稿清单.md", "投稿"),
    ("07_审稿回复.md", "审稿与修改"),
]
CHECK = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+(.+)$")


def init(root, title):
    os.makedirs(root, exist_ok=True)
    today = dt.date.today().isoformat()
    made = []
    for fn, _ in STAGES:
        path = os.path.join(root, fn)
        if os.path.exists(path):
            continue
        with open(os.path.join(TPL, fn), encoding="utf-8") as fh:
            text = fh.read().replace("{{title}}", title).replace("{{date}}", today)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        made.append(fn)
    print("项目「%s」：新建 %d 个文件%s" % (title, len(made), ("：" + "、".join(made)) if made else "（全部已存在）"))
    print("下一步：填写 01_选题卡.md，然后运行 status 查看进度。")


def status(root):
    rows, current, todo = [], None, []
    for fn, stage in STAGES:
        path = os.path.join(root, fn)
        if not os.path.exists(path):
            rows.append((stage, None, None))
            continue
        with open(path, encoding="utf-8") as fh:
            items = [(m.group(1).lower() == "x", m.group(2).strip()) for m in map(CHECK.match, fh) if m]
        done = sum(d for d, _ in items)
        rows.append((stage, done, len(items)))
        if current is None and items and done < len(items):
            current = stage
            todo = [t for d, t in items if not d][:3]
    def pad(s, width):          # 中文字符占两个显示宽度
        return s + " " * max(0, width - sum(2 if ord(ch) > 0x2E80 else 1 for ch in s))

    print("%s %s  进度" % (pad("阶段", 12), pad("完成", 8)))
    for stage, d, n in rows:
        if n is None:
            print("%s %s  （文件不存在）" % (pad(stage, 12), pad("-", 8)))
        else:
            bar = "█" * round(10 * d / n) + "░" * (10 - round(10 * d / n)) if n else ""
            print("%s %s  %s" % (pad(stage, 12), pad("%d/%d" % (d, n), 8), bar))
    if current:
        print("\n当前阶段：%s。接下来最该做的：" % current)
        for t in todo:
            print("  - " + t)
    else:
        print("\n所有检查项都已完成。")


def git_commit(path):
    try:
        out = subprocess.run(["git", "-C", path, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10)
        dirty = subprocess.run(["git", "-C", path, "status", "--porcelain"], capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            return out.stdout.strip() + (" (有未提交修改)" if dirty.stdout.strip() else "")
    except (OSError, subprocess.SubprocessError):
        pass
    return "非 git 仓库"


def log(root, name, config, result, note, code_dir):
    path = os.path.join(root, "04_实验日志.md")
    if not os.path.exists(path):
        sys.exit("找不到 %s，先运行 init" % path)
    cfg_line = "无"
    if config:
        with open(config, "rb") as fh:
            data = fh.read()
        cfg_line = "`%s`（sha256 %s）" % (config, hashlib.sha256(data).hexdigest()[:12])
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = "\n### %s　%s\n\n- 代码版本：%s\n- 配置：%s\n- 结果：%s\n%s" % (
        now, name, git_commit(code_dir or root), cfg_line, result or "（待填）", "- 备注：%s\n" % note if note else "")
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(entry)
    print("已记录实验「%s」到 %s" % (name, path))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init")
    i.add_argument("root")
    i.add_argument("--title", required=True)
    s = sub.add_parser("status")
    s.add_argument("root")
    l = sub.add_parser("log")
    l.add_argument("root")
    l.add_argument("--name", required=True)
    l.add_argument("--config")
    l.add_argument("--result")
    l.add_argument("--note")
    l.add_argument("--code-dir", help="代码所在 git 仓库（默认为项目文件夹）")
    a = ap.parse_args()
    if a.cmd == "init":
        init(a.root, a.title)
    elif a.cmd == "status":
        status(a.root)
    else:
        log(a.root, a.name, a.config, a.result, a.note, a.code_dir)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
