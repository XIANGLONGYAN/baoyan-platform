"""
检查点管理器 - 支持论文写作 skill 的跨会话恢复。

用法:
    python checkpoint_manager.py init --workspace DIR --topic TOPIC --outline "引言,2.1,2.2,假设"
    python checkpoint_manager.py complete --workspace DIR --stage N [--note "备注"]
    python checkpoint_manager.py complete-section --workspace DIR --section "2.1" [--draft-file "drafts/sec1.md"]
    python checkpoint_manager.py status --workspace DIR
    python checkpoint_manager.py register-artifact --workspace DIR --key KEY --path PATH
"""

import json
import os
import sys
import argparse
from datetime import datetime, timezone, timedelta


CHECKPOINT_FILE = "checkpoint.json"
SCHEMA_VERSION = "1.0"

# 标准目录结构
STANDARD_DIRS = [
    "knowledge_cards",
    "drafts",
    "reports",
]


def _tz_now():
    """返回 UTC+8 当前时间的 ISO 字符串。"""
    tz = timezone(timedelta(hours=8))
    return datetime.now(tz).isoformat(timespec="seconds")


def _checkpoint_path(workspace):
    return os.path.join(workspace, CHECKPOINT_FILE)


def _check_version(data):
    """检查 checkpoint schema 版本兼容性。"""
    file_version = data.get("version", "0.0")
    if file_version != SCHEMA_VERSION:
        print(f"⚠️ checkpoint.json schema 版本 {file_version} 与当前版本 {SCHEMA_VERSION} 不匹配。")
        if file_version == "0.0":
            # 旧版无 version 字段，自动补充
            data["version"] = SCHEMA_VERSION
            print("   已自动升级至当前版本。")
        # 特殊迁移：将旧的 stage 55 转换为 stage 6
        if 55 in data.get("completed_stages", []):
            data["completed_stages"].remove(55)
            if 6 not in data["completed_stages"]:
                data["completed_stages"].append(6)
                data["completed_stages"].sort()
            print("   已将旧阶段编号 55（阶段5.5）迁移为阶段 6。")
    return data


def _load(workspace):
    """加载 checkpoint.json，不存在则返回 None。检查版本兼容性。"""
    path = _checkpoint_path(workspace)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    data = _check_version(data)
    return data


def _save(workspace, data):
    """将 checkpoint 数据写入磁盘。"""
    data["last_updated"] = _tz_now()
    path = _checkpoint_path(workspace)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ── init ──────────────────────────────────────────────────────────────────

def cmd_init(args):
    """初始化工作空间和检查点文件。"""
    ws = os.path.abspath(args.workspace)
    os.makedirs(ws, exist_ok=True)

    # 创建标准子目录
    for d in STANDARD_DIRS:
        os.makedirs(os.path.join(ws, d), exist_ok=True)

    sections = [s.strip() for s in args.outline.split(",") if s.strip()]

    data = {
        "version": SCHEMA_VERSION,
        "topic": args.topic,
        "author": getattr(args, 'author', '') or '',
        "outline_sections": sections,
        "workspace_dir": ws,
        "current_stage": 0,       # 尚未开始任何阶段
        "current_section": None,   # 阶段3 才有意义
        "completed_stages": [],
        "completed_sections": [],
        "created_at": _tz_now(),
        "last_updated": None,
        "artifacts": {},
        "stage_notes": {},
    }
    _save(ws, data)

    print(f"✅ 工作空间已初始化: {ws}")
    print(f"   主题: {args.topic}")
    if data['author']:
        print(f"   作者: {data['author']}")
    print(f"   章节: {sections}")
    print(f"   检查点: {_checkpoint_path(ws)}")


# ── complete ──────────────────────────────────────────────────────────────

def cmd_complete(args):
    """标记某阶段完成。"""
    ws = os.path.abspath(args.workspace)
    data = _load(ws)
    if data is None:
        print("❌ 未找到 checkpoint.json，请先运行 init。")
        sys.exit(1)

    stage = args.stage
    if stage not in data["completed_stages"]:
        data["completed_stages"].append(stage)
        data["completed_stages"].sort()

    # current_stage 推进到下一个
    data["current_stage"] = stage + 1

    if args.note:
        data["stage_notes"][str(stage)] = args.note

    _save(ws, data)
    print(f"✅ 阶段 {stage} 已标记完成。当前进度 → 阶段 {stage + 1}")

    # 自动生成会话交接简报
    briefing_path = _generate_briefing(ws, data)
    print(f"📋 会话交接简报已更新: {briefing_path}")


# ── complete-section ──────────────────────────────────────────────────────

def cmd_complete_section(args):
    """标记阶段3中某节完成。"""
    ws = os.path.abspath(args.workspace)
    data = _load(ws)
    if data is None:
        print("❌ 未找到 checkpoint.json，请先运行 init。")
        sys.exit(1)

    section = args.section

    # ── 硬阻断：验证该节 draft 文件存在 ──
    draft_file = args.draft_file
    if draft_file:
        draft_path = os.path.join(ws, draft_file)
    else:
        # 自动推断 draft 路径
        draft_path = os.path.join(ws, "drafts", f"sec_{section}.md")
        draft_file = f"drafts/sec_{section}.md"

    if not os.path.exists(draft_path):
        print("=" * 60)
        print(f"⛔ 硬阻断：节 '{section}' 完成标记被拒绝")
        print("=" * 60)
        print(f"\n❌ 未找到该节的草稿文件: {draft_file}")
        print(f"   完整路径: {draft_path}")
        print(f"\n   每节必须写入独立的 drafts/sec_*.md 文件。")
        print(f"   禁止一次性全写，请先创建该节草稿文件。")
        sys.exit(1)

    # 检查 draft 文件是否非空
    if os.path.getsize(draft_path) < 100:
        print(f"⚠️ 警告：草稿文件 {draft_file} 内容不足 100 字节，请检查是否为空文件。")

    if section not in data["completed_sections"]:
        data["completed_sections"].append(section)

    # 注册草稿文件
    if "drafts" not in data["artifacts"]:
        data["artifacts"]["drafts"] = {}
    data["artifacts"]["drafts"][section] = draft_file

    # 注册自检报告
    if args.report_file:
        if "self_check_reports" not in data["artifacts"]:
            data["artifacts"]["self_check_reports"] = {}
        data["artifacts"]["self_check_reports"][section] = args.report_file

    # 推进 current_section 到下一个未完成的节
    all_sections = data["outline_sections"]
    completed = set(data["completed_sections"])
    next_section = None
    for s in all_sections:
        if s not in completed:
            next_section = s
            break
    data["current_section"] = next_section

    # 如果所有节都完成了，标记阶段3完成
    if next_section is None:
        if 3 not in data["completed_stages"]:
            data["completed_stages"].append(3)
            data["completed_stages"].sort()
        data["current_stage"] = 4
        print(f"✅ 节 '{section}' 已完成。所有节均已完成 → 阶段3整体完成，进入阶段4。")
    else:
        data["current_stage"] = 3  # 仍在阶段3
        print(f"✅ 节 '{section}' 已完成。下一节 → '{next_section}'")

    _save(ws, data)


# ── register-artifact ─────────────────────────────────────────────────────

def cmd_register_artifact(args):
    """注册某个产出物的路径。"""
    ws = os.path.abspath(args.workspace)
    data = _load(ws)
    if data is None:
        print("❌ 未找到 checkpoint.json，请先运行 init。")
        sys.exit(1)

    data["artifacts"][args.key] = args.path
    _save(ws, data)
    print(f"✅ 已注册产出物: {args.key} → {args.path}")


# ── briefing（会话交接简报）────────────────────────────────────────────────

def _generate_briefing(workspace, data):
    """生成 session_briefing.md —— 供新会话 Agent 一次性加载的上下文摘要。

    包含：主题、大纲进度、论点卡片摘要、写作规范速查、下一步操作。
    """
    lines = []
    lines.append("# 会话交接简报\n")
    lines.append(f"> 自动生成于 {_tz_now()}，由 checkpoint_manager.py briefing 命令产出。\n")
    lines.append(f"> 新会话 Agent 读取此文件即可恢复全部写作上下文，无需重读 SKILL.md。\n\n")

    # 1. 基本信息
    lines.append(f"## 一、论文信息\n")
    lines.append(f"- **主题**: {data.get('topic', '未知')}\n")
    lines.append(f"- **当前阶段**: {data.get('current_stage', 0)}\n")
    lines.append(f"- **已完成阶段**: {data.get('completed_stages', [])}\n\n")

    # 2. 大纲与节级进度
    sections = data.get("outline_sections", [])
    completed_sections = set(data.get("completed_sections", []))
    current_section = data.get("current_section")

    lines.append("## 二、大纲与写作进度\n\n")
    for s in sections:
        if s in completed_sections:
            icon = "✅"
        elif s == current_section:
            icon = "🔄"
        else:
            icon = "⬜"
        # 查找对应草稿
        draft_file = data.get("artifacts", {}).get("drafts", {}).get(s, "")
        draft_note = f" → `{draft_file}`" if draft_file else ""
        lines.append(f"- {icon} **{s}**{draft_note}\n")
    lines.append("\n")

    # 3. 论点卡片摘要（读取 knowledge_cards/ 中的 arg_*.md）
    #    P2-1 增强：当前节显示完整论证链清单，其余节仅前 300 字摘要
    kc_dir = os.path.join(workspace, "knowledge_cards")
    if os.path.isdir(kc_dir):
        arg_files = sorted([f for f in os.listdir(kc_dir) if f.startswith("arg_") and f.endswith(".md")])
        if arg_files:
            lines.append("## 三、论点卡片摘要\n\n")
            lines.append("> 当前节显示完整论证链清单，其余节仅前 300 字摘要。\n\n")
            for af in arg_files:
                path = os.path.join(kc_dir, af)
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        content = f.read()
                    section_name = af.replace("arg_", "").replace(".md", "")

                    # 判断是否为当前节
                    is_current = (current_section and section_name == current_section)

                    if is_current:
                        # ── 当前节：提取完整论证链清单 ──
                        lines.append(f"### 🔄 {section_name}（当前节 — 完整论证链）\n\n")

                        # 提取核心论证目标
                        import re as _re
                        goal_match = _re.search(
                            r'##\s*核心论证目标\s*\n(.*?)(?=\n---|\n##\s)',
                            content, _re.DOTALL
                        )
                        if goal_match:
                            lines.append(f"**核心论证目标**: {goal_match.group(1).strip()}\n\n")

                        # 提取论证链的 P 要点
                        p_pattern = _re.compile(
                            r'###\s+(P\d+\s+.+?)(?:\n|$)'
                        )
                        point_pattern = _re.compile(
                            r'-\s+\*\*论点\*\*[：:]\s*(.+?)(?=\n-\s+\*\*支撑文献|$)',
                            _re.DOTALL
                        )

                        p_matches = list(p_pattern.finditer(content))
                        if p_matches:
                            lines.append("**论证链清单**:\n\n")
                            for pm in p_matches:
                                p_title = pm.group(1).strip()
                                # 找到该 P 段的内容区域
                                start = pm.end()
                                # 结束：下一个 P 段或文件末尾
                                next_p = None
                                for npm in p_matches:
                                    if npm.start() > pm.start():
                                        next_p = npm.start()
                                        break
                                p_content = content[start:next_p] if next_p else content[start:]

                                # 提取论点核心句
                                pt_match = point_pattern.search(p_content)
                                if pt_match:
                                    thesis = pt_match.group(1).strip()
                                    # 截断到第一个句号
                                    first_period = -1
                                    for ch in ['。', '. ']:
                                        pos = thesis.find(ch)
                                        if pos > 0 and (first_period < 0 or pos < first_period):
                                            first_period = pos
                                    if first_period > 20:
                                        thesis = thesis[:first_period + 1]

                                    lines.append(f"- [ ] **{p_title}**: {thesis}\n")
                                else:
                                    lines.append(f"- [ ] **{p_title}**\n")
                            lines.append("\n")
                    else:
                        # ── 非当前节：前 300 字摘要 ──
                        lines.append(f"### {section_name}\n\n")
                        snippet = content[:300]
                        last_period = max(snippet.rfind("。"), snippet.rfind("."), snippet.rfind("\n"))
                        if last_period > 50:
                            snippet = snippet[:last_period + 1]
                        lines.append(f"{snippet}\n\n")
                except Exception:
                    pass

    # 4. 写作规范速查（嵌入 quick_reference.md 的核心内容）
    skill_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    qr_path = os.path.join(skill_dir, "references", "quick_reference.md")
    if os.path.exists(qr_path):
        lines.append("## 四、写作规范速查\n\n")
        try:
            with open(qr_path, "r", encoding="utf-8") as f:
                qr_content = f.read()
            lines.append(qr_content)
            lines.append("\n\n")
        except Exception:
            pass

    # 5. 已有产出物清单
    artifacts = data.get("artifacts", {})
    if artifacts:
        lines.append("## 五、已有产出物\n\n")
        for k, v in artifacts.items():
            if isinstance(v, dict):
                for sub_k, sub_v in v.items():
                    lines.append(f"- `{k}/{sub_k}`: {sub_v}\n")
            else:
                lines.append(f"- `{k}`: {v}\n")
        lines.append("\n")

    # 6. 下一步操作
    lines.append("## 六、下一步操作\n\n")
    remaining = [s for s in sections if s not in completed_sections]
    if remaining:
        lines.append(f"需要完成的节: **{', '.join(remaining)}**\n\n")
    lines.append("请运行以下命令获取具体执行步骤：\n")
    lines.append(f"```bash\npython orchestrator.py next --workspace \"{workspace}\"\n```\n")

    # 写入文件
    briefing_path = os.path.join(workspace, "session_briefing.md")
    with open(briefing_path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return briefing_path


def cmd_briefing(args):
    """生成/更新会话交接简报。"""
    ws = os.path.abspath(args.workspace)
    data = _load(ws)
    if data is None:
        print("❌ 未找到 checkpoint.json，请先运行 init。")
        sys.exit(1)

    path = _generate_briefing(ws, data)
    print(f"📋 会话交接简报已生成: {path}")
    print("   新会话开始时，Agent 只需 view_file 此文件即可恢复上下文。")


# ── status ────────────────────────────────────────────────────────────────

def cmd_status(args):
    """打印当前检查点状态。"""
    ws = os.path.abspath(args.workspace)
    data = _load(ws)
    if data is None:
        print("❌ 未找到 checkpoint.json。这是一个全新的工作空间。")
        print("   请运行 init 命令初始化。")
        sys.exit(0)

    print("=" * 60)
    print(f"📄 论文主题: {data['topic']}")
    print(f"📂 工作目录: {data['workspace_dir']}")
    print(f"⏰ 上次更新: {data['last_updated']}")
    print("-" * 60)

    # 阶段进度
    stage_names = {
        1: "文献检索与白名单构建",
        2: "三级分层阅读",
        3: "逐节撰写",
        4: "段落合并与逻辑衔接",
        5: "语言润色与论证终检",
        6: "引文终局核验",
        7: "编译 .docx",
        8: "清理与归档",
    }

    completed = set(data["completed_stages"])
    current = data["current_stage"]

    print(f"\n📊 阶段进度 (当前: 阶段{current}):")
    for stage_num in range(1, 9):
        name = stage_names.get(stage_num, f"阶段{stage_num}")
        if stage_num in completed:
            mark = "✅"
        elif stage_num == current:
            mark = "🔄"
        else:
            mark = "⬜"
        print(f"  {mark} 阶段{stage_num}: {name}")

    # 阶段3 节级进度
    if data["outline_sections"]:
        all_s = data["outline_sections"]
        done_s = set(data["completed_sections"])
        cur_s = data.get("current_section")
        print(f"\n📝 写作进度 (节级):")
        for s in all_s:
            if s in done_s:
                print(f"  ✅ {s}")
            elif s == cur_s:
                print(f"  🔄 {s} ← 当前")
            else:
                print(f"  ⬜ {s}")

    # 已注册产出物
    if data["artifacts"]:
        print(f"\n📁 已注册产出物:")
        for k, v in data["artifacts"].items():
            if isinstance(v, dict):
                for sub_k, sub_v in v.items():
                    print(f"  • {k}/{sub_k}: {sub_v}")
            else:
                print(f"  • {k}: {v}")

    # 阶段备注
    if data["stage_notes"]:
        print(f"\n📋 阶段备注:")
        for k, v in data["stage_notes"].items():
            print(f"  阶段{k}: {v}")

    print("=" * 60)

    # 输出恢复指引
    if current == 0:
        print("\n🚀 下一步: 从阶段1（文献检索）开始。")
    elif current <= 8:
        sname = stage_names.get(current, "")
        print(f"\n🚀 下一步: 从阶段{current}（{sname}）恢复执行。")
        if current == 3 and data.get("current_section"):
            print(f"   具体位置: 节 '{data['current_section']}'")
    else:
        print("\n🎉 所有阶段已完成！")


# ── CLI ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="论文写作 Skill 检查点管理器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command")

    # init
    p_init = sub.add_parser("init", help="初始化工作空间")
    p_init.add_argument("--workspace", required=True, help="工作目录路径")
    p_init.add_argument("--topic", required=True, help="论文主题")
    p_init.add_argument("--outline", required=True, help="章节列表，逗号分隔")
    p_init.add_argument("--author", default="", help="作者姓名（可选，用于引文核验时排除自引）")

    # complete
    p_comp = sub.add_parser("complete", help="标记某阶段完成")
    p_comp.add_argument("--workspace", required=True)
    p_comp.add_argument("--stage", type=int, required=True, help="阶段编号")
    p_comp.add_argument("--note", default=None, help="阶段备注")

    # complete-section
    p_sec = sub.add_parser("complete-section", help="标记阶段3某节完成")
    p_sec.add_argument("--workspace", required=True)
    p_sec.add_argument("--section", required=True, help="节名称")
    p_sec.add_argument("--draft-file", default=None, help="草稿文件相对路径")
    p_sec.add_argument("--report-file", default=None, help="自检报告相对路径")

    # register-artifact
    p_reg = sub.add_parser("register-artifact", help="注册产出物")
    p_reg.add_argument("--workspace", required=True)
    p_reg.add_argument("--key", required=True, help="产出物键名")
    p_reg.add_argument("--path", required=True, help="产出物路径")

    # briefing
    p_brief = sub.add_parser("briefing", help="生成/更新会话交接简报")
    p_brief.add_argument("--workspace", required=True)

    # status
    p_stat = sub.add_parser("status", help="查看当前进度")
    p_stat.add_argument("--workspace", required=True)

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    cmd_map = {
        "init": cmd_init,
        "complete": cmd_complete,
        "complete-section": cmd_complete_section,
        "register-artifact": cmd_register_artifact,
        "briefing": cmd_briefing,
        "status": cmd_status,
    }
    cmd_map[args.command](args)


if __name__ == "__main__":
    main()
