#!/usr/bin/env python3
"""Stable JSON entry point for Campus Ready conversation actions."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

if __package__:
    from .build_context_pack import REFERENCE_ROUTES, build_context_pack, build_opportunity_context_pack
    from .calculate_readiness import calculate_readiness
    from .export_ats_resume import ATSExportError, export_ats_resume
    from .export_cover_letter import CoverLetterExportError, export_cover_letter
    from .export_resume import ResumeDeliveryError, ResumeExportError, export_resume
    from .init_workspace import init_workspace
    from .job_rank import rank_jobs
    from .job_scan import scan_jobs
    from .select_opportunity import SelectionError, select_job
    from .validate_workspace import validate_workspace
    from .workspace_state import load_workspace_state, locate_workspace
else:
    from build_context_pack import REFERENCE_ROUTES, build_context_pack, build_opportunity_context_pack
    from calculate_readiness import calculate_readiness
    from export_ats_resume import ATSExportError, export_ats_resume
    from export_cover_letter import CoverLetterExportError, export_cover_letter
    from export_resume import ResumeDeliveryError, ResumeExportError, export_resume
    from init_workspace import init_workspace
    from job_rank import rank_jobs
    from job_scan import scan_jobs
    from select_opportunity import SelectionError, select_job
    from validate_workspace import validate_workspace
    from workspace_state import load_workspace_state, locate_workspace


COMMANDS = ("start", "continue", "status", "validate", "export")
WORKFLOWS = tuple(REFERENCE_ROUTES)
OPPORTUNITY_WORKFLOWS = ("job_scan", "job_rank", "job_select")
ALL_WORKFLOWS = WORKFLOWS + OPPORTUNITY_WORKFLOWS
EXPORT_TYPES = ("resume", "cover_letter", "ats_resume")
WORKFLOW_STARTS = {
    "resume_review": ("claim_review", "先给出一项有证据的简历诊断"),
    "resume_tailor": ("tailor", "先完成一项岗位匹配改写"),
    "story_build": ("story_select", "先整理一条有证据的故事"),
    "interview_prepare": ("core_questions", "先完成最高优先级问题的口头回答"),
    "mock_coach": (
        "guided_answer_review",
        "核对第一题的准备要点和推荐回答",
    ),
    "mock_real": ("mock_question", "回答第一道真实模拟问题"),
    "debrief": ("recall_capture", "先记录一条实际面试问答"),
    "negotiation": ("offer_context", "先核对一项已确认的 offer 信息"),
}


def _result(
    *,
    command: str,
    status: str,
    conclusion: str,
    deliverable: dict[str, Any],
    source_limits: list[str],
    next_action: str | None = None,
    question: str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """Build the common result contract with exactly one continuation branch."""

    if bool(next_action) == bool(question):
        raise ValueError("result requires exactly one next action or blocking question")
    result: dict[str, Any] = {
        "command": command,
        "status": status,
        "conclusion": conclusion,
        "deliverable": deliverable,
        "source_limits": source_limits,
        **fields,
    }
    if next_action:
        result["next_action"] = next_action
    else:
        result["questions"] = [question]
    return result


def _blocked(
    command: str,
    conclusion: str,
    question: str,
    *,
    deliverable: dict[str, Any] | None = None,
    source_limits: list[str] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    return _result(
        command=command,
        status="needs_input",
        conclusion=conclusion,
        deliverable=deliverable or {},
        source_limits=source_limits or ["未在缺少确定信息时推断工作区状态。"],
        question=question,
        **fields,
    )


def _blocked_export_filesystem(exc: BaseException) -> dict[str, Any]:
    return _blocked(
        "export",
        "简历导出已安全停止。",
        "是否先修复本地文件或路径问题后再导出？",
        deliverable={"errors": [f"E_RESUME_EXPORT: {exc}"]},
        source_limits=["未在未知文件系统异常下发布简历版本。"],
    )


def _existing_workspace(root: Path) -> Path | None:
    """Resolve a direct or project-contained workspace without creating anything."""

    candidate = Path(root).expanduser().resolve()
    if (candidate / "workspace.json").is_file():
        return candidate
    nested = candidate / "career-prep"
    if (nested / "workspace.json").is_file():
        return nested
    return None


def _read_state(root: Path, command: str) -> tuple[Path, dict[str, Any]] | dict[str, Any]:
    workspace = locate_workspace(root)
    state_path = workspace / "workspace.json"
    if not state_path.is_file():
        return _blocked(
            command,
            "尚未找到持久化工作区。",
            "是否先创建 career-prep 工作区？",
            deliverable={"workspace": str(workspace)},
        )
    try:
        raw_state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return _blocked(
            command,
            "工作区状态无法读取。",
            "是否先修复 workspace.json 后再继续？",
            deliverable={"errors": [f"E_STATE: workspace.json cannot be parsed: {exc}"]},
        )
    if isinstance(raw_state, dict) and raw_state.get("schema_version") == 1:
        return _blocked(
            command,
            "检测到 V1 工作区，尚未迁移。",
            "是否先运行 V1 到 V2 的迁移预检？",
            deliverable={"workspace": str(workspace), "schema_version": 1},
            source_limits=["V1 状态保持只读；本动作没有自动迁移或覆盖。"],
        )
    errors = validate_workspace(workspace)
    if errors:
        return _blocked(
            command,
            "工作区校验未通过。",
            "是否先修复列出的工作区错误？",
            deliverable={"errors": errors},
            source_limits=["只报告确定性的结构、命名和命名空间错误。"],
        )
    try:
        return load_workspace_state(workspace)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        return _blocked(
            command,
            "工作区状态不符合 V2 协议。",
            "是否先修复工作区校验错误？",
            deliverable={"errors": [f"E_STATE: {exc}"]},
        )


def _state_fields(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "target_id": state["current_target"],
        "workflow": state["current_workflow"],
        "step": state["current_step"],
    }


def _context_result(
    root: Path,
    command: str,
    workflow: str,
    state: dict[str, Any],
    *,
    restore: bool,
) -> dict[str, Any]:
    if state.get("current_target") is None:
        return _blocked(
            command,
            "工作区已就绪，但尚未选择目标岗位。",
            "这次要准备哪个公司和岗位？",
            deliverable={"workflow": workflow},
            workflow=workflow,
            target_id=None,
            step=state["current_step"],
        )
    errors = validate_workspace(root)
    if errors:
        return _blocked(
            command,
            "工作区校验未通过。",
            "是否先修复列出的工作区错误？",
            deliverable={"errors": errors},
            workflow=workflow,
            target_id=state["current_target"],
            step=state["current_step"],
        )
    try:
        context_pack = build_context_pack(root, workflow)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        return _blocked(
            command,
            "当前流程的最小上下文包未能生成。",
            "是否先修复上下文索引或目标关联？",
            deliverable={"errors": [f"E_CONTEXT: {exc}"]},
            workflow=workflow,
            target_id=state["current_target"],
            step=state["current_step"],
        )

    if restore:
        step = state["current_step"]
        next_action = state["next_action"]
        conclusion = "已恢复到上次持久化步骤。"
    else:
        step, next_action = WORKFLOW_STARTS[workflow]
        if state["current_workflow"] == workflow:
            step = state["current_step"]
            next_action = state["next_action"]
        conclusion = "已建立当前流程的最小上下文。"
    return _result(
        command=command,
        status="ready",
        conclusion=conclusion,
        deliverable={
            "context_pack": context_pack,
            "context_pack_path": str(
                locate_workspace(root) / ".runtime/context-pack.json"
            ),
        },
        source_limits=[
            "上下文包只含当前目标关联的 ID、短状态和必要参考，不含材料正文。"
        ],
        next_action=next_action,
        target_id=state["current_target"],
        workflow=workflow,
        step=step,
    )


def run_action(
    root: Path,
    command: str,
    workflow: str | None = None,
    *,
    audit_markdown: Path | None = None,
    target_id: str | None = None,
    approval_id: str | None = None,
    sources: list[str | dict[str, object]] | None = None,
    scan_run_id: str | None = None,
    job_id: str | None = None,
) -> dict[str, Any]:
    """Route one stable Campus Ready command and return JSON-compatible data."""

    try:
        project_root = Path(root).expanduser().resolve()
    except (OSError, RuntimeError, ValueError, UnicodeError) as exc:
        if command == "export":
            return _blocked_export_filesystem(exc)
        raise
    if command not in COMMANDS:
        return _blocked(
            command,
            "无法识别请求的动作。",
            "要开始、继续、查看状态、校验，还是导出？",
            deliverable={"commands": list(COMMANDS)},
        )
    opportunity_parameters = any(
        value is not None for value in (sources, scan_run_id, job_id)
    )
    parameter_mismatch = (
        opportunity_parameters
        and (
            command not in {"start", "continue"}
            or (command == "start" and workflow not in OPPORTUNITY_WORKFLOWS)
            or (
                command == "continue"
                and workflow is not None
                and workflow not in OPPORTUNITY_WORKFLOWS
            )
            or (
                sources is not None
                and workflow != "job_scan"
                and not (command == "continue" and workflow is None)
            )
            or (
                scan_run_id is not None
                and workflow != "job_scan"
                and not (command == "continue" and workflow is None)
            )
            or (
                job_id is not None
                and workflow not in {"job_rank", "job_select"}
                and not (command == "continue" and workflow is None)
            )
        )
    )
    if parameter_mismatch:
        return _blocked(
            command,
            "参数与请求的流程不匹配。",
            "是否移除与当前流程无关的 source、scan_run_id 或 job_id？",
            deliverable={"workflow": workflow},
            source_limits=["参数校验发生在创建或修改工作区之前。"],
            workflow=workflow,
        )

    if command == "validate":
        errors = validate_workspace(project_root, deep=True)
        if errors:
            return _blocked(
                command,
                "工作区校验未通过。",
                "是否先修复列出的工作区错误？",
                deliverable={"ok": False, "errors": errors},
                source_limits=["只报告确定性的结构、命名和命名空间错误。"],
            )
        return _result(
            command=command,
            status="valid",
            conclusion="工作区校验通过。",
            deliverable={"ok": True, "errors": []},
            source_limits=["校验结果不评价内容质量或面试准备度。"],
            next_action="继续当前准备流程",
        )

    try:
        workspace = _existing_workspace(project_root)
        if workspace is None:
            if command == "start":
                if workflow is not None and workflow not in ALL_WORKFLOWS:
                    return _blocked(
                        command,
                        "无法确定要启动的准备流程。",
                        "这次要做简历、故事、面试准备、模拟、复盘，还是谈薪？",
                        deliverable={"workflows": list(ALL_WORKFLOWS)},
                        workflow=workflow,
                    )
                workspace = Path(init_workspace(project_root)["workspace"])
            else:
                return _read_state(project_root, command)

        loaded = _read_state(workspace, command)
    except (OSError, RuntimeError, ValueError, UnicodeError) as exc:
        if command == "export":
            return _blocked_export_filesystem(exc)
        raise
    if isinstance(loaded, dict):
        return loaded
    workspace, state = loaded

    selected_opportunity = workflow if workflow in OPPORTUNITY_WORKFLOWS else None
    if command == "continue" and state.get("current_workflow") in {"job_scan", "job_rank"}:
        selected_opportunity = state["current_workflow"]
        if selected_opportunity == "job_scan" and scan_run_id is None:
            scan_run_id = state.get("current_scan_run_id")
    if selected_opportunity and command in {"start", "continue"}:
        if (
            (selected_opportunity != "job_scan" and (sources is not None or scan_run_id))
            or (selected_opportunity == "job_scan" and job_id is not None)
        ):
            return _blocked(
                command,
                "机会流程参数与当前动作不匹配。",
                "是否移除仅用于 job_scan 的来源或续扫参数？",
                deliverable={"workflow": selected_opportunity},
                workflow=selected_opportunity,
                target_id=state.get("current_target"),
                step=state["current_step"],
            )
        if selected_opportunity == "job_select" and not job_id:
            return _blocked(
                command,
                "尚未指定要冻结的职位。",
                "请提供要选择的 job_id，可以吗？",
                deliverable={"workflow": selected_opportunity},
                workflow=selected_opportunity,
                scope="opportunity",
                target_id=None,
                step="select_job",
            )
        try:
            if selected_opportunity == "job_scan":
                normalized_sources = [
                    item if isinstance(item, dict) else {"url": item}
                    for item in (sources or [])
                ]
                payload = scan_jobs(
                    workspace, normalized_sources, resume_run_id=scan_run_id
                )
                if payload["status"] == "needs_input":
                    return _result(
                        command=command,
                        status="needs_input",
                        conclusion="尚未确定公开职位扫描范围。",
                        deliverable=payload.get("deliverable", {}),
                        source_limits=payload["source_limits"],
                        question=payload["questions"][0],
                        workflow="job_scan",
                        scope="opportunity",
                        target_id=None,
                        step="source_select",
                    )
                next_action = payload.pop("next_action")
                return _result(
                    command=command,
                    status=payload.pop("status"),
                    conclusion="已完成公开职位扫描并保留可追溯来源状态。",
                    deliverable=payload,
                    source_limits=["只读取公开 HTTPS 职位来源；未登录、未投递。"],
                    next_action=next_action,
                    workflow="job_scan",
                    scope="opportunity",
                    target_id=None,
                    step="scan_complete",
                )
            if selected_opportunity == "job_rank":
                payload = rank_jobs(workspace, job_ids=[job_id] if job_id else None)
                question = payload.get("questions", [None])[0]
                return _result(
                    command=command,
                    status=payload["status"],
                    conclusion="已按硬门槛、匹配度、证据覆盖和置信度完成排序。",
                    deliverable={"results": payload["results"]},
                    source_limits=["匹配分不是录取概率；缺失偏好会降低置信度。"],
                    question=question,
                    next_action=None if question else payload["next_action"],
                    workflow="job_rank",
                    scope="opportunity",
                    target_id=None,
                    step="ranked",
                )
            payload = select_job(workspace, job_id)
            next_action = payload.pop("next_action")
            selected_target = payload["target_id"]
            return _result(
                command=command,
                status=payload.pop("status"),
                conclusion="已冻结所选职位及其 JD 快照。",
                deliverable=payload,
                source_limits=["只有明确选择的职位被创建为 target；其他扫描结果保持机会记录。"],
                next_action=next_action,
                workflow="job_select",
                scope="target",
                target_id=selected_target,
                step="target_selected",
            )
        except (SelectionError, OSError, RuntimeError, ValueError, UnicodeError) as exc:
            return _blocked(
                command,
                "机会流程已安全停止。",
                "是否先修复来源、职位索引或选择参数？",
                deliverable={"errors": [f"E_OPPORTUNITY_ACTION: {exc}"]},
                source_limits=["失败时未自动投递或创建不完整目标。"],
                workflow=selected_opportunity,
                scope="opportunity",
                target_id=None,
                step=state["current_step"],
            )

    if command == "start":
        if workflow is not None and workflow not in ALL_WORKFLOWS:
            return _blocked(
                command,
                "无法确定要启动的准备流程。",
                "这次要做简历、故事、面试准备、模拟、复盘，还是谈薪？",
                deliverable={"workflows": list(ALL_WORKFLOWS)},
                workflow=workflow,
            )
        selected = workflow or state["current_workflow"]
        if selected not in WORKFLOWS:
            return _blocked(
                command,
                "工作区已初始化，尚未选择准备流程。",
                "这次要先做简历、故事、面试准备、模拟、复盘，还是谈薪？",
                deliverable={"workflows": list(WORKFLOWS)},
                workflow=selected,
            )
        return _context_result(workspace, command, selected, state, restore=False)

    if command == "export":
        if workflow not in EXPORT_TYPES:
            return _blocked(
                command,
                "导出参数不完整或不受支持。",
                "要导出哪一种成果？当前可指定 resume、cover_letter 或 ats_resume。",
                deliverable={"export_types": list(EXPORT_TYPES)},
            )
        if audit_markdown is None or target_id is None:
            return _blocked(
                command,
                "导出器可用，但尚未提供必要输入。",
                "请提供审计稿路径和目标岗位 ID，可以吗？",
                deliverable={"export_type": workflow},
                **_state_fields(state),
            )
        if workflow in {"cover_letter", "ats_resume"} and approval_id is None:
            return _blocked(
                command,
                "导出器需要绑定当前审计稿的明确确认。",
                "请提供当前审计稿的确认记录 approval_id，可以吗？",
                deliverable={"export_type": workflow},
                **_state_fields(state),
            )
        if target_id != state["current_target"]:
            return _blocked(
                command,
                "导出目标与当前持久化目标不一致。",
                "是否先切换 current_target 后再导出？",
                deliverable={
                    "export_type": workflow,
                    "requested_target": target_id,
                    "current_target": state["current_target"],
                },
                source_limits=["未在跨公司或跨日期目标上生成简历文件。"],
                **_state_fields(state),
            )
        if workflow == "cover_letter":
            try:
                exported = export_cover_letter(
                    workspace, audit_markdown, target_id, approval_id
                )
            except CoverLetterExportError as exc:
                return _blocked(
                    command,
                    "求职信导出已安全停止。",
                    "是否先修复当前审计稿、确认记录或本地文件问题？",
                    deliverable={
                        "export_type": workflow,
                        "errors": [f"E_COVER_LETTER_EXPORT: {exc}"],
                    },
                    source_limits=[
                        "失败时未发布部分版本，也未发送给招聘者或招聘系统。"
                    ],
                    target_id=target_id,
                    workflow=state["current_workflow"],
                    step=state["current_step"],
                )
            deliverable = {
                key: value
                for key, value in exported.items()
                if key not in {"status", "next_action"}
            }
            return _result(
                command=command,
                status=exported["status"],
                conclusion="已完成事实与确认校验，并生成四种本地求职信版本。",
                deliverable=deliverable,
                source_limits=[
                    "仅生成本地文件；未发送、未投递，也未使用收件人或登录凭据。",
                    "PDF 状态按本地浏览器能力单独报告。",
                ],
                next_action=exported["next_action"],
                target_id=target_id,
                workflow=state["current_workflow"],
                step=state["current_step"],
            )
        if workflow == "ats_resume":
            try:
                exported = export_ats_resume(
                    workspace, audit_markdown, target_id, approval_id
                )
            except ATSExportError as exc:
                return _blocked(
                    command,
                    "ATS 简历导出已安全停止。",
                    "是否先修复审计稿、证据、确认记录或本地能力问题？",
                    deliverable={
                        "export_type": workflow,
                        "errors": [f"E_ATS_RESUME_EXPORT: {exc}"],
                    },
                    source_limits=[
                        "失败时未登记 submitted_resume，也未把未验证结果称为 ATS 通过。"
                    ],
                    target_id=target_id,
                    workflow=state["current_workflow"],
                    step=state["current_step"],
                )
            deliverable = {
                key: value
                for key, value in exported.items()
                if key not in {"status", "next_action"}
            }
            return _result(
                command=command,
                status=exported["status"],
                conclusion="已生成本地 ATS 友好简历，并分别报告 PDF 与可解析性检查状态。",
                deliverable=deliverable,
                source_limits=[
                    "生成结果仅登记为 tailored_draft；不代表已经投递。",
                    "ATS 可解析性检查不保证任何特定厂商接受、排名或录取。",
                ],
                next_action=exported["next_action"],
                target_id=target_id,
                workflow=state["current_workflow"],
                step=state["current_step"],
            )
        try:
            exported = export_resume(workspace, audit_markdown, target_id)
        except ResumeDeliveryError as exc:
            return _blocked(
                command,
                "简历内容已通过预检，但本地交付失败。",
                "是否检查本地存储后重试这次导出？",
                deliverable={
                    "export_type": workflow,
                    "errors": [f"E_RESUME_DELIVERY: {exc}"],
                },
                source_limits=["未把不完整的临时目录发布为简历版本。"],
                target_id=target_id,
                workflow=state["current_workflow"],
                step=state["current_step"],
            )
        except ResumeExportError as exc:
            return _blocked(
                command,
                "简历导出预检未通过。",
                "是否先修复这一项事实或边界问题后再导出？",
                deliverable={
                    "export_type": workflow,
                    "errors": [f"E_RESUME_EXPORT: {exc}"],
                },
                source_limits=[
                    "预检失败时不分配版本，不生成审计稿、用户稿、HTML 或清单。"
                ],
                target_id=target_id,
                workflow=state["current_workflow"],
                step=state["current_step"],
            )
        except (OSError, RuntimeError, ValueError, UnicodeError) as exc:
            return _blocked(
                command,
                "简历导出已安全停止。",
                "是否先修复本地文件或路径问题后再导出？",
                deliverable={
                    "export_type": workflow,
                    "errors": [f"E_RESUME_EXPORT: {exc}"],
                },
                source_limits=["未在未知文件系统异常下发布简历版本。"],
                target_id=target_id,
                workflow=state["current_workflow"],
                step=state["current_step"],
            )
        deliverable = {key: value for key, value in exported.items() if key != "status"}
        return _result(
            command=command,
            status=exported["status"],
            conclusion="已完成事实校验并生成本地 Markdown 与打印 HTML。",
            deliverable=deliverable,
            source_limits=[
                "未从实际投递材料自动升级候选人事实。",
                "DOCX/PDF 能力不可用；未调用外部服务或登记伪文件。",
            ],
            next_action="确认用户稿内容后再生成或登记 DOCX/PDF",
            target_id=target_id,
            workflow=state["current_workflow"],
            step=state["current_step"],
        )

    if command == "status":
        if state.get("current_scope") == "opportunity":
            action = (
                state["current_workflow"]
                if state.get("current_workflow") in {"job_scan", "job_rank"}
                else "job_rank"
            )
            try:
                context_pack = build_opportunity_context_pack(workspace, action)
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                return _blocked(
                    command,
                    "机会索引状态无法读取。",
                    "是否先修复职位来源、职位或评分索引？",
                    deliverable={"errors": [f"E_OPPORTUNITY_CONTEXT: {exc}"]},
                    workflow=action,
                    scope="opportunity",
                    target_id=None,
                    step=state["current_step"],
                )
            return _result(
                command=command,
                status="ready",
                conclusion="已读取当前机会索引状态。",
                deliverable={
                    "context_pack": context_pack,
                    "job_count": len(context_pack["job_ids"]),
                    "source_count": len(context_pack["source_ids"]),
                    "scan_run_id": context_pack["scan_run_id"],
                },
                source_limits=["机会状态不等同于投递记录或面试准备度。"],
                next_action=state["next_action"],
                workflow=action,
                scope="opportunity",
                target_id=None,
                step=state["current_step"],
            )
        if state["current_target"] is None:
            return _result(
                command=command,
                status="ready",
                conclusion="尚未选择目标岗位，因此尚无可验证的准备覆盖。",
                deliverable={
                    "target_id": None,
                    "overall": "尚未覆盖",
                    "dimensions": {
                        "factual_safety": "尚未覆盖",
                        "story_coverage": "尚未覆盖",
                        "core_question_coverage": "尚未覆盖",
                        "completed_practice": "尚未覆盖",
                        "source_completeness": "尚未覆盖",
                    },
                    "stories": {},
                    "questions": {},
                    "today_actions": [
                        {"id": "target:select", "status": "尚未覆盖", "action": "选择目标公司和岗位"},
                        {"id": "source:jd", "status": "尚未覆盖", "action": "登记目标岗位 JD"},
                        {"id": "source:submitted", "status": "尚未覆盖", "action": "登记实际投递版本"},
                    ],
                    "largest_fact_risk": "无已识别事实风险",
                    "weakest_capability": "尚未登记岗位核心能力",
                    "next_action": "选择目标公司和岗位",
                },
                source_limits=["只基于 JSON 索引中的可验证覆盖，不预测录取结果。"],
                next_action="选择目标公司和岗位",
                **_state_fields(state),
            )
        try:
            readiness = calculate_readiness(workspace, state["current_target"])
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            ValueError,
            TypeError,
            KeyError,
        ) as exc:
            return _blocked(
                command,
                "准备度索引无法读取。",
                "是否先修复列出的 artifact 索引错误？",
                deliverable={"errors": [f"E_ARTIFACT_READINESS: {exc}"]},
                source_limits=["未在索引损坏时推断准备度。"],
                **_state_fields(state),
            )
        return _result(
            command=command,
            status="ready",
            conclusion=f"当前可验证准备状态：{readiness['overall']}。",
            deliverable=readiness,
            source_limits=["准备度只基于 JSON 索引中的事实、来源、覆盖和练习记录，不预测录取结果。"],
            next_action=readiness["next_action"],
            **_state_fields(state),
        )

    current_workflow = state["current_workflow"]
    if current_workflow not in WORKFLOWS:
        return _blocked(
            command,
            "已读取工作区，但当前流程没有可恢复的执行路由。",
            "要从哪个准备流程继续？",
            deliverable={"persisted_workflow": current_workflow},
            **_state_fields(state),
        )
    return _context_result(
        workspace, command, current_workflow, state, restore=True
    )


def _parse_cli(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a Campus Ready action as JSON.")
    parser.add_argument("positionals", nargs="*")
    parser.add_argument("--workflow")
    parser.add_argument("--export-type")
    parser.add_argument("--audit-markdown")
    parser.add_argument("--target-id")
    parser.add_argument("--approval-id")
    parser.add_argument("--source", action="append")
    parser.add_argument("--scan-run-id")
    parser.add_argument("--job-id")
    args = parser.parse_args(argv)
    values = args.positionals
    if len(values) == 1 and values[0] in COMMANDS:
        args.root, args.command = ".", values[0]
    elif len(values) == 2 and values[1] in COMMANDS:
        args.root, args.command = values
    elif len(values) == 2 and values[0] in COMMANDS:
        args.command, args.root = values
    else:
        parser.error("use: campus_ready.py [root] <command>")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_cli(argv)
    option = args.export_type if args.command == "export" else args.workflow
    result = run_action(
        Path(args.root),
        args.command,
        option,
        audit_markdown=Path(args.audit_markdown) if args.audit_markdown else None,
        target_id=args.target_id,
        approval_id=args.approval_id,
        sources=args.source,
        scan_run_id=args.scan_run_id,
        job_id=args.job_id,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] in {"ready", "valid", "published"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
