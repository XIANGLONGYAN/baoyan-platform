"""Describe possible student-task adaptations of frozen sources, not new Skills.

Profiles are review metadata. They neither verify a source's advertised behavior
nor grant execution authority, and are never counted as acquired SKILL.md files.
"""
import json
import re
from collections import Counter

import collect

profiles = {
    "information": ("公告与信息收集", "按国内院校当年通知重建关键词、时间窗、官方出处和更新频率。"),
    "profile": ("个人材料与背景档案", "把通用解析字段映射为学生事实，并保留材料出处、确认状态与版本。"),
    "mentor": ("院校与导师发现", "匹配国内院系、研究方向与当年招生信息，区分官网事实和经验评价。"),
    "outreach": ("导师联系准备", "以已确认经历与导师论文形成逐导师草稿；实际发信需另行接入和授权。"),
    "resume": ("学术简历", "将求职经历表达适配为课程、科研、竞赛与项目贡献，数字来自学生材料。"),
    "application_writing": ("个人陈述与研究计划", "按目标项目要求调整文体、篇幅、研究问题与证据，保留真实经历和引用。"),
    "language": ("自我介绍与英语表达", "调整为保研场景、学生本人经历、学术词汇与限定时长的表达训练。"),
    "interview": ("专业与科研面试", "把招聘或通用题型适配为目标学科、项目追问与科研表达，单独建立评价依据。"),
    "research": ("文献与科研准备", "确认学科、文献来源及方法假设；医学或商业等特定领域方法需审查适用范围。"),
    "documents": ("申请文档与演示材料", "核对学校模板、中文字体、页数、导出格式与可编辑性，整理所需运行依赖。"),
    "planning": ("学习和申请进度", "把通用任务结构换为申请批次、实际截止时间、材料状态与个人可用时间。"),
    "decision": ("申请方案与录取选择", "采用学生确认的目标与约束，区分事实、权重偏好和未知条件，保留比较依据。"),
}
collect.write_json(collect.OUT / "ADAPTATION-PROFILES.json", {
    "meaning": "Potential adaptation notes only; not newly authored Skills or verified product capabilities",
    "profiles": {key: {"student_operation": title, "adaptation_needed": note} for key, (title, note) in profiles.items()},
    "quality_ranking_performed": False, "new_SKILL_files_created": 0,
})
counts = Counter()
total = 0
target = collect.OUT / "ADAPTATION-CANDIDATES.jsonl"
manifest = collect.OUT / "INDEX-MANIFEST.json"
inputs = [collect.OUT / r["path"] for r in json.loads(manifest.read_text())["shards"] if r["format"] == "jsonl"] if manifest.exists() else [collect.OUT / "STAGED-INDEX.jsonl"]
def input_rows():
    for file in inputs:
        with file.open() as stream:
            yield from stream
with target.open("w") as dst:
    for line in input_rows():
        r = json.loads(line)
        categories = r.get("checkpoint_candidate_categories", [])
        text = (r.get("name") or "") + " " + r.get("description", "")
        direct = bool(re.search(r"保研|推免|套磁|baoyan|tuimian|taoci", text, re.I))
        scope = "mentions-domestic-admission-terms" if direct else "generic-transfer-candidate" if categories else "topic-mapping-unconfirmed"
        counts[scope] += 1
        row = {"id": r["id"], "record_file": r["record_file"], "checkpoint_record_object": r["checkpoint_record_object"],
               "source_acquisition_status": r["status"], "scope_signal": scope,
               "candidate_student_operation_profiles": categories,
               "mapping_basis": "Source name/description keyword signals only; source claims, topic fit and compatibility still require review"}
        dst.write(json.dumps(row, ensure_ascii=False) + "\n")
        total += 1
collect.write_json(collect.OUT / "ADAPTATION-SUMMARY.json", {"generated_at": collect.now(), "frozen_source_records": total,
                   "scope_signal_counts": dict(counts), "new_SKILL_files_created": 0, "goal_complete": False})
collect.report({"source_records_with_adaptation_metadata": total, "scope_signal_counts": dict(counts), "new_SKILL_files_created": 0})
