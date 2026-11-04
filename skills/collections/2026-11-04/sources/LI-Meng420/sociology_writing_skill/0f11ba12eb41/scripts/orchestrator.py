"""
orchestrator.py — 论文写作 Skill 统一编排器

提供 CLI 让 agent 快速知道「该做什么、怎么做、做完了没」，
无需重新解析 670 行 SKILL.md。

用法:
    python orchestrator.py status   --workspace DIR
    python orchestrator.py next     --workspace DIR
    python orchestrator.py validate --workspace DIR --stage N
"""

import json
import os
import sys
import argparse
import glob


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


# ═══════════════════════════════════════════════
# 阶段定义（状态机）
# ═══════════════════════════════════════════════

STAGE_META = {
    1: {
        "name": "文献检索与白名单构建",
        "session": "A",
        "exit_conditions": [
            ("file_exists", "citation_whitelist.json", "引文白名单"),
            ("file_exists", "metadata.json", "元数据文件"),
            ("file_exists", "references_formatted.md", "格式化参考文献"),
        ],
        "next_commands": [
            "1. 向用户确认 Zotero 集合名称",
            "2. mcp_zotero-mcp_search_collections(q=\"集合名\")",
            "3. mcp_zotero-mcp_get_collection_items(collectionKey=\"KEY\", limit=200)",
            "4. 将 MCP 返回数据写入 mcp_items.json",
            '5. python "{script_dir}\\zotero_extractor.py" --from-mcp-json "{{ws}}\\mcp_items.json" --output-dir "{{ws}}" --coverage-report',
        ],
    },
    2: {
        "name": "三级分层阅读",
        "session": "A",
        "exit_conditions": [
            ("dir_min_files", "knowledge_cards", "arg_*.md", "论点卡片"),
            ("checkpoint_ge", 2, "阶段2已完成"),
        ],
        "next_commands": [
            "1. 读取 metadata.json，按 reading_level 分配文献到章节",
            "2. B 层阅读：annotations.json + 关键词搜索定位片段",
            "3. C 层阅读：每章节 ≤4 篇全文精读",
            "4. 写入 knowledge_cards/arg_引言.md, arg_2.1.md, arg_2.2.md, ...",
            '5. python "{script_dir}\\checkpoint_manager.py" complete --workspace "{{ws}}" --stage 2',
        ],
    },
    3: {
        "name": "逐节撰写",
        "session": "B",
        "exit_conditions": [
            ("dir_min_files", "drafts", "sec_*.md", "各节草稿"),
            ("checkpoint_ge", 3, "阶段3已完成"),
        ],
        "next_commands": [
            '0. view_file "{ws}\\session_briefing.md" ← 会话交接简报（含大纲/论点卡摘要/写作规范）',
            '1. view_file 读取 quick_reference.md + journal_format.md 引注部分',
            "2. view_file 读取当前节论点卡片 knowledge_cards/arg_当前节.md",
            "3. 撰写该节 → 写入 drafts/sec_当前节.md",
            '4. python "{script_dir}\\aggregation_checker.py" --draft drafts/sec_当前节.md --stage 3',
            '5. python "{script_dir}\\checkpoint_manager.py" complete-section --workspace "{{ws}}" --section "当前节"',
            "6. 重复直到所有节完成",
        ],
    },
    4: {
        "name": "段落合并与逻辑衔接",
        "session": "B",
        "exit_conditions": [
            ("file_exists", "final_draft.md", "合并终稿"),
            ("checkpoint_ge", 4, "阶段4已完成"),
        ],
        "next_commands": [
            '0. view_file "{ws}\\session_briefing.md" ← 会话交接简报（含前几节写作摘要）',
            '1. 按顺序拼接 drafts/sec_*.md → final_draft.md',
            "2. 检查段间逻辑衔接，补充过渡句",
            '3. python "{script_dir}\\aggregation_checker.py" --draft final_draft.md --stage 3',
            '4. python "{script_dir}\\checkpoint_manager.py" complete --workspace "{{ws}}" --stage 4',
        ],
    },
    5: {
        "name": "语言润色与论证终检",
        "session": "B",
        "exit_conditions": [
            ("checkpoint_ge", 5, "阶段5已完成"),
        ],
        "next_commands": [
            '0. view_file "{ws}\\session_briefing.md" ← 会话交接简报（恢复写作上下文）',
            "1. 应用 humanizer 技能消除 AI 痕迹",
            '2. python "{script_dir}\\aggregation_checker.py" --draft final_draft.md --stage 5',
            '3. python "{script_dir}\\similarity_check.py" --draft final_draft.md --bank knowledge_cards/ --threshold 0.30 --lcs-threshold 10',
            "4. 去引文测试（抽查 3 段）",
            "5. 等待用户反馈",
            '6. python "{script_dir}\\checkpoint_manager.py" complete --workspace "{{ws}}" --stage 5',
        ],
    },
    # 5b 用特殊编号 55
    55: {
        "name": "模拟审稿（可选）",
        "session": "B",
        "exit_conditions": [
            ("file_exists", "reports/simulated_review.md", "模拟审稿报告"),
        ],
        "next_commands": [
            '1. view_file 读取 references/review_simulation.md（审稿人角色和模板）',
            '2. 以 R1（方法论审稿人）角色审阅 final_draft.md，产出结构化意见',
            '3. 以 R2（理论审稿人）角色审阅 final_draft.md，产出结构化意见',
            '4. 汇总两位审稿人意见，生成修订优先级矩阵 → reports/simulated_review.md',
            '5. 📋 呈现给用户审核，用户确认后按 P0/P1 意见修订 final_draft.md',
        ],
    },
    # 3b 用特殊编号 35
    35: {
        "name": "数据分析与实证结果撰写（条件性）",
        "session": "C",
        "exit_conditions": [
            ("file_exists", "drafts/sec_三.md", "数据分析章节"),
            ("file_exists", "drafts/sec_四.md", "实证结果章节"),
            ("dir_has_files", "figures", "*.png", "图表文件"),
        ],
        "next_commands": [
            '0. view_file "{ws}\\session_briefing.md" ← 会话交接简报（恢复写作上下文）',
            '1. python "{script_dir}\\stata_parser.py" --log stata/*.log --output stata/parsed_results.json --table stata/tables',
            "2. 编写 figures/generate_figures.py 并运行生成图表",
            '3. python "{script_dir}\\figure_checker.py" --dir figures/',
            "4. 撰写 drafts/sec_三.md（数据、变量与分析策略）",
            "5. 撰写 drafts/sec_四.md（实证分析与结果）",
            '6. python "{script_dir}\\checkpoint_manager.py" complete --workspace "{{ws}}" --stage 6 --note "阶段3b完成"',
        ],
    },
    6: {
        "name": "引文终局核验",
        "session": "D",
        "exit_conditions": [
            ("checkpoint_ge", 6, "阶段6已完成"),
        ],
        "next_commands": [
            '1. python "{script_dir}\\citation_verifier.py" --draft final_draft.md --metadata metadata.json --output reports/citation_report.txt',
            "2. 根据报告修正引文问题",
            '3. python "{script_dir}\\normalize_draft.py" final_draft.md',
            "4. 修正后重跑 citation_verifier 直到 0 个问题",
            '5. python "{script_dir}\\checkpoint_manager.py" complete --workspace "{{ws}}" --stage 6',
        ],
    },
    7: {
        "name": "编译 .docx",
        "session": "D",
        "exit_conditions": [
            ("file_exists", "output.docx", "Word 文档"),
            ("checkpoint_ge", 7, "阶段7已完成"),
        ],
        "next_commands": [
            '1. python "{script_dir}\\normalize_draft.py" final_draft.md',
            '2. python "{script_dir}\\compile_docx.py" final_draft.md output.docx',
            '3. python -c "from docx import Document; d=Document(\'output.docx\'); print(f\'验证通过: {{len(d.paragraphs)}} 段落\')"',
            '4. python "{script_dir}\\checkpoint_manager.py" complete --workspace "{{ws}}" --stage 7',
        ],
    },
    8: {
        "name": "清理与归档",
        "session": "D",
        "exit_conditions": [
            ("checkpoint_ge", 8, "阶段8已完成"),
        ],
        "next_commands": [
            '1. python "{script_dir}\\cleanup_workspace.py" --workspace "{{ws}}"',
            "2. 确认 final_draft.md 和 output.docx 保留",
            '3. python "{script_dir}\\checkpoint_manager.py" complete --workspace "{{ws}}" --stage 8',
        ],
    },
}

# 标准阶段顺序（不含 3b/5b）
STAGE_ORDER = [1, 2, 3, 4, 5, 6, 7, 8]
# 含 3b 的阶段顺序（在阶段5后插入）
STAGE_ORDER_WITH_3B = [1, 2, 3, 4, 5, 35, 6, 7, 8]
# 含 5b 的阶段顺序（在阶段5后插入）
STAGE_ORDER_WITH_5B = [1, 2, 3, 4, 5, 55, 6, 7, 8]
# 含 3b + 5b 的阶段顺序
STAGE_ORDER_WITH_3B_5B = [1, 2, 3, 4, 5, 35, 55, 6, 7, 8]


# ═══════════════════════════════════════════════
# Checkpoint 读取（复用 checkpoint_manager 逻辑）
# ═══════════════════════════════════════════════

def _load_checkpoint(workspace):
    """加载 checkpoint.json，不存在返回 None。"""
    path = os.path.join(workspace, "checkpoint.json")
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _get_current_stage(cp):
    """从 checkpoint 推断当前阶段号。"""
    if cp is None:
        return 0
    return cp.get("current_stage", 0)


def _has_3b(workspace, cp):
    """判断工作目录是否需要阶段 3b（数据分析）。"""
    # 如果 stata/ 目录存在且有文件，或 checkpoint 记录了阶段3b
    stata_dir = os.path.join(workspace, "stata")
    if os.path.isdir(stata_dir) and os.listdir(stata_dir):
        return True
    if cp and 35 in cp.get("completed_stages", []):
        return True
    if cp and 6 in cp.get("completed_stages", []):
        # 阶段6（旧的 3b 编号）可能标记完成
        notes = cp.get("stage_notes", {})
        if "6" in notes and "3b" in notes["6"].lower():
            return True
    return False


def _has_5b(workspace, cp):
    """判断工作目录是否需要阶段 5b（模拟审稿）。"""
    # 如果用户在 checkpoint 中显式请求了 5b，或已完成 55
    if cp and 55 in cp.get("completed_stages", []):
        return True
    if cp:
        notes = cp.get("stage_notes", {})
        for k, v in notes.items():
            if "5b" in str(v).lower() or "审稿" in str(v):
                return True
    # 如果已经生成了模拟审稿报告
    report = os.path.join(workspace, "reports", "simulated_review.md")
    if os.path.exists(report):
        return True
    return False


# ═══════════════════════════════════════════════
# 退出条件检查
# ═══════════════════════════════════════════════

def _check_condition(cond, workspace, cp):
    """
    检查单个退出条件是否满足。
    返回 (passed: bool, message: str)。
    """
    ctype = cond[0]

    if ctype == "file_exists":
        filepath = os.path.join(workspace, cond[1])
        exists = os.path.exists(filepath)
        label = cond[2]
        if exists:
            size = os.path.getsize(filepath)
            return True, f"✅ {label}: {cond[1]} ({size:,} bytes)"
        return False, f"❌ {label}: {cond[1]} 不存在"

    elif ctype == "dir_min_files":
        dirpath = os.path.join(workspace, cond[1])
        pattern = cond[2]
        label = cond[3]
        if not os.path.isdir(dirpath):
            return False, f"❌ {label}: 目录 {cond[1]}/ 不存在"
        matches = glob.glob(os.path.join(dirpath, pattern))
        count = len(matches)
        if count > 0:
            return True, f"✅ {label}: {cond[1]}/{pattern} 共 {count} 个文件"
        return False, f"❌ {label}: {cond[1]}/{pattern} 无匹配文件"

    elif ctype == "dir_has_files":
        dirpath = os.path.join(workspace, cond[1])
        pattern = cond[2]
        label = cond[3]
        if not os.path.isdir(dirpath):
            return False, f"❌ {label}: 目录 {cond[1]}/ 不存在"
        matches = glob.glob(os.path.join(dirpath, pattern))
        if matches:
            return True, f"✅ {label}: {len(matches)} 个文件"
        return False, f"❌ {label}: {cond[1]}/{pattern} 无文件"

    elif ctype == "checkpoint_ge":
        target = cond[1]
        label = cond[2]
        if cp is None:
            return False, f"❌ {label}: checkpoint.json 不存在"
        completed = cp.get("completed_stages", [])
        if target in completed:
            return True, f"✅ {label}"
        return False, f"❌ {label}: 阶段 {target} 尚未标记完成"

    return False, f"⚠️ 未知条件类型: {ctype}"


# ═══════════════════════════════════════════════
# 子命令实现
# ═══════════════════════════════════════════════

def cmd_status(args):
    """打印当前状态和下一步指引。"""
    ws = os.path.abspath(args.workspace)
    cp = _load_checkpoint(ws)
    current = _get_current_stage(cp)
    use_3b = _has_3b(ws, cp)
    use_5b = _has_5b(ws, cp)
    if use_3b and use_5b:
        order = STAGE_ORDER_WITH_3B_5B
    elif use_3b:
        order = STAGE_ORDER_WITH_3B
    elif use_5b:
        order = STAGE_ORDER_WITH_5B
    else:
        order = STAGE_ORDER
    completed = set(cp.get("completed_stages", [])) if cp else set()

    print("=" * 60)
    print("📋 论文写作编排器 — 状态总览")
    print("=" * 60)

    if cp:
        print(f"📄 主题: {cp.get('topic', '未知')}")
        print(f"📂 工作目录: {ws}")
        print(f"⏰ 上次更新: {cp.get('last_updated', '未知')}")
        author = cp.get('author', '')
        if author:
            print(f"✍️ 作者: {author}")
        print(f"🔀 数据分析分支: {'需要（含会话C）' if use_3b else '不需要'}")
    else:
        print(f"📂 工作目录: {ws}")
        print("⚠️ 未找到 checkpoint.json，工作空间未初始化。")
        print(f'\n\ud83d\ude80 \u521d\u59cb\u5316\u547d\u4ee4:')
        print(f'   python "{SCRIPT_DIR}\\checkpoint_manager.py" init '
              f'--workspace "{ws}" --topic "\u8bba\u6587\u4e3b\u9898" --outline "\u5f15\u8a00,2.1,2.2,2.3" --author "\u4f5c\u8005\u59d3\u540d"')
        return

    print(f"\n{'─' * 40}")
    for snum in order:
        meta = STAGE_META.get(snum, {})
        name = meta.get("name", f"阶段{snum}")
        session = meta.get("session", "?")
        if snum in completed:
            icon = "✅"
        elif snum == current or (current == 0 and snum == 1):
            icon = "🔄"
        else:
            icon = "⬜"
        label = "3b" if snum == 35 else ("5b" if snum == 55 else str(snum))
        print(f"  {icon} 阶段{label} [{session}]: {name}")

    # 节级进度
    if cp and cp.get("outline_sections"):
        done_s = set(cp.get("completed_sections", []))
        cur_s = cp.get("current_section")
        if current == 3 or (current <= 3 and 3 not in completed):
            print(f"\n📝 节级进度:")
            for s in cp["outline_sections"]:
                if s in done_s:
                    print(f"  ✅ {s}")
                elif s == cur_s:
                    print(f"  🔄 {s} ← 当前")
                else:
                    print(f"  ⬜ {s}")

    print("=" * 60)


def cmd_next(args):
    """输出当前阶段应执行的具体命令列表。"""
    ws = os.path.abspath(args.workspace)
    cp = _load_checkpoint(ws)
    current = _get_current_stage(cp)
    use_3b = _has_3b(ws, cp)

    if cp is None:
        print("⚠️ 工作空间未初始化。请先运行:")
        print(f'   python "{SCRIPT_DIR}\\checkpoint_manager.py" init '
              f'--workspace "{ws}" --topic "论文主题" --outline "引言,2.1,2.2,2.3"')
        return

    # 确定当前阶段
    completed = set(cp.get("completed_stages", []))
    use_5b = _has_5b(ws, cp)
    if use_3b and use_5b:
        order = STAGE_ORDER_WITH_3B_5B
    elif use_3b:
        order = STAGE_ORDER_WITH_3B
    elif use_5b:
        order = STAGE_ORDER_WITH_5B
    else:
        order = STAGE_ORDER

    # 处理特殊路由
    target = current
    if target == 0:
        target = 1  # 新初始化工作空间 → 从阶段1开始
    if current == 6 and use_3b and 35 not in completed:
        target = 35  # 需要先走 3b

    # ── 硬阻断：入口门禁检查 ──
    gate_blocked = False

    # 门禁1: 阶段3 需要论点卡片
    if target == 3:
        cards_dir = os.path.join(ws, "knowledge_cards")
        card_files = glob.glob(os.path.join(cards_dir, "arg_*.md")) if os.path.isdir(cards_dir) else []
        if len(card_files) == 0:
            print("=" * 60)
            print("⛔ 入口门禁：阶段3（逐节写作）被阻断")
            print("=" * 60)
            print(f"\n❌ knowledge_cards/ 目录中未找到 arg_*.md 论点卡片文件。")
            print(f"   请先完成阶段2（分层阅读），生成论点卡片后再进入写作。")
            print(f"\n   所需文件: knowledge_cards/arg_引言.md, arg_2.1.md, arg_2.2.md, ...")
            gate_blocked = True

    # 门禁2: 阶段7 需要引文核验报告
    if target == 7:
        report_path = os.path.join(ws, "reports", "citation_report.txt")
        if not os.path.exists(report_path):
            print("=" * 60)
            print("⛔ 入口门禁：阶段7（编译）被阻断")
            print("=" * 60)
            print(f"\n❌ 未找到 reports/citation_report.txt（引文核验报告）。")
            print(f"   请先完成阶段6（引文终局核验）。")
            print(f'\n   运行: python "{SCRIPT_DIR}\\citation_verifier.py" --draft final_draft.md --metadata metadata.json --output reports/citation_report.txt')
            gate_blocked = True

    if gate_blocked:
        sys.exit(1)

    meta = STAGE_META.get(target)
    if meta is None:
        if current > 8:
            print("🎉 所有阶段已完成！")
        else:
            print(f"⚠️ 未知阶段 {target}")
        return

    label = "3b" if target == 35 else ("5b" if target == 55 else str(target))
    print("=" * 60)
    print(f"📌 阶段{label}: {meta['name']} [会话 {meta['session']}]")
    print("=" * 60)

    # ── 阶段3 特别提醒：逐节写作硬阻断 ──
    if target == 3:
        print()
        print("  ⛔⛔⛔ 硬阻断规则 ⛔⛔⛔")
        print("  │ 每节必须写入独立 drafts/sec_*.md 文件")
        print("  │ 每节写完必须运行 aggregation_checker.py")
        print("  │ 通过后运行 checkpoint_manager.py complete-section")
        print("  │ 方可进入下一节。一次性全写将被节级检查点阻断。")
        print("  ⛔⛔⛔⛔⛔⛔⛔⛔⛔⛔⛔")

    print(f"\n执行以下步骤:\n")

    for cmd in meta["next_commands"]:
        # 替换占位符
        rendered = cmd.format(script_dir=SCRIPT_DIR, ws=ws)
        rendered = rendered.replace("{ws}", ws)
        print(f"  {rendered}")

    print()


def cmd_validate(args):
    """验证指定阶段的退出条件。"""
    ws = os.path.abspath(args.workspace)
    cp = _load_checkpoint(ws)
    stage = args.stage

    meta = STAGE_META.get(stage)
    if meta is None:
        print(f"❌ 未知阶段编号: {stage}")
        print(f"   有效编号: {list(STAGE_META.keys())}")
        sys.exit(1)

    label = "3b" if stage == 35 else str(stage)
    print("=" * 60)
    print(f"🔍 阶段{label} 退出条件验证: {meta['name']}")
    print("=" * 60)

    all_passed = True
    for cond in meta["exit_conditions"]:
        passed, msg = _check_condition(cond, ws, cp)
        print(f"  {msg}")
        if not passed:
            all_passed = False

    print("─" * 40)
    if all_passed:
        print(f"✅ 阶段{label} 退出条件全部满足，可以进入下一阶段。")
    else:
        print(f"❌ 阶段{label} 退出条件未满足，请先完成上述缺失项。")

    sys.exit(0 if all_passed else 1)


# ═══════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="论文写作 Skill 统一编排器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command")

    p_status = sub.add_parser("status", help="查看当前状态总览")
    p_status.add_argument("--workspace", required=True, help="工作目录路径")

    p_next = sub.add_parser("next", help="获取下一步应执行的命令")
    p_next.add_argument("--workspace", required=True, help="工作目录路径")

    p_val = sub.add_parser("validate", help="验证指定阶段的退出条件")
    p_val.add_argument("--workspace", required=True, help="工作目录路径")
    p_val.add_argument("--stage", type=int, required=True,
                       help="阶段编号（1-8, 35=3b）")

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    cmd_map = {
        "status": cmd_status,
        "next": cmd_next,
        "validate": cmd_validate,
    }
    cmd_map[args.command](args)


if __name__ == "__main__":
    main()
