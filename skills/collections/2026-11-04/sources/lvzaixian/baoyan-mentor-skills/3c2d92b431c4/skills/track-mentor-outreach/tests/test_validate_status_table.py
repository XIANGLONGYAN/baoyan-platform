import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
VALIDATOR = ROOT / "skills/track-mentor-outreach/scripts/validate_status_table.py"
SYNTHETIC_WORKSPACE = ROOT / "examples/synthetic/workspace"
SYNTHETIC_TABLE = SYNTHETIC_WORKSPACE / "targets/导师套磁状态表.md"
WORKSPACE_TEMPLATE_TABLE = ROOT / "workspace-template/targets/导师套磁状态表.md"
FRESH_THREAD = ROOT / "tests/e2e/track-mentor-outreach-fresh-thread.md"
STATUS_TABLE_CONTRACT = ROOT / "skills/track-mentor-outreach/references/status-table-contract.md"
MATERIAL_LINKS = (
    "synthetic-alpha/mentor-outreach/周屿/套磁信-周屿老师.md",
    "synthetic-alpha/mentor-outreach/林澈/套磁信-林澈老师.md",
    "synthetic-beta/mentor-outreach/顾遥/套磁信-顾遥老师.md",
)
MATERIAL_IDENTITIES = {
    "synthetic-alpha/mentor-outreach/周屿/套磁信-周屿老师.md": ("synthetic-alpha", "synthetic-alpha-zhou-yu"),
    "synthetic-alpha/mentor-outreach/林澈/套磁信-林澈老师.md": ("synthetic-alpha", "synthetic-alpha-lin-che"),
    "synthetic-beta/mentor-outreach/顾遥/套磁信-顾遥老师.md": ("synthetic-beta", "synthetic-beta-gu-yao"),
}

FIXED_TIME_TABLE = """# 导师套磁状态表

## 合成甲学院
- target_id: `synthetic-alpha`
- 学院状态: `进行中`
- 当前动作: 08-03 09:00 可联系周屿
### 未发送
| 顺序 | 导师 | 导师研究方向 | 套磁信 | 发送条件 | 备注 |
| --- | --- | --- | --- | --- | --- |
| 2 | 周屿 <!-- mentor_key: synthetic-alpha-zhou-yu --> | 数据安全 | [套磁信](synthetic-alpha/mentor-outreach/周屿/套磁信-周屿老师.md) | 甲学院已解锁 | READY_FOR_USER_REVIEW 不等于发送 |
### 已发送
| 导师 | 导师研究方向 | 发送时间 | 等待节点 | 回复状态 | 回复摘要 | 下一步 |
| --- | --- | --- | --- | --- | --- | --- |
| [林澈](synthetic-alpha/mentor-outreach/林澈/套磁信-林澈老师.md) <!-- mentor_key: synthetic-alpha-lin-che --> | 可信计算 | 08-01 09:00 | 08-03 09:00 | 未回复 | 发送证据=用户确认；用户记录已在系统外发送 | 等待用户外部确认 |

## 合成乙学院
- target_id: `synthetic-beta`
- 学院状态: `暂停`
- 当前动作: 顾遥积极回复，暂停本学院
### 未发送
| 顺序 | 导师 | 导师研究方向 | 套磁信 | 发送条件 | 备注 |
| --- | --- | --- | --- | --- | --- |
| 2 | 沈澜 <!-- mentor_key: synthetic-beta-shen-lan --> | 系统安全 | — | 等待本学院解锁 | 材料未发送 |
### 已发送
| 导师 | 导师研究方向 | 发送时间 | 等待节点 | 回复状态 | 回复摘要 | 下一步 |
| --- | --- | --- | --- | --- | --- | --- |
| [顾遥](synthetic-beta/mentor-outreach/顾遥/套磁信-顾遥老师.md) <!-- mentor_key: synthetic-beta-gu-yao --> | 软件可靠性 | 08-01 10:00 | 08-03 10:00 | 积极回复 | 发送证据=用户确认；用户记录到积极回复 | 等待用户在系统外处理 |
"""


class StatusTableValidatorTest(unittest.TestCase):
    def test_synthetic_status_table_is_a_pre_transition_baseline(self) -> None:
        table = SYNTHETIC_TABLE.read_text(encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(VALIDATOR), str(SYNTHETIC_TABLE)],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        alpha, beta = table.split("## 合成乙学院", 1)
        self.assertIn("- 学院状态: `未开始`", alpha)
        self.assertIn("| 1 | 林澈 <!-- mentor_key: synthetic-alpha-lin-che -->", alpha)
        self.assertNotIn("| [林澈]", alpha)
        self.assertNotIn("08-03 09:00 可联系周屿", alpha)
        self.assertIn("- 学院状态: `进行中`", beta)
        self.assertIn("| [顾遥]", beta)
        self.assertIn("| 未回复 |", beta)
        self.assertNotIn("积极回复", beta)
        self.assertNotIn("- 学院状态: `暂停`", beta)

    def test_beta_ready_material_and_forward_test_protocol_are_explicit(self) -> None:
        material = SYNTHETIC_WORKSPACE / "targets/synthetic-beta/mentor-outreach/沈澜"
        self.assertTrue((material / "套磁信-沈澜老师.md").is_file())
        self.assertIn("mentor_key: synthetic-beta-shen-lan", (material / ".meta/source-notes.md").read_text(encoding="utf-8"))
        self.assertIn("material_status: READY_FOR_USER_REVIEW", (material / ".meta/source-notes.md").read_text(encoding="utf-8"))
        protocol = FRESH_THREAD.read_text(encoding="utf-8")
        for required in (
            "执行状态: `NOT_RUN`",
            "before/after diff 只有 `targets/导师套磁状态表.md`",
            "前态：synthetic-alpha 的林澈仍在未发送表首位",
            "前态：synthetic-beta 的顾遥已发送但未回复，沈澜仍未发送且仅 READY_FOR_USER_REVIEW",
            "后态：synthetic-alpha 记录林澈的用户确认发送与 08-03 09:00 等待节点，周屿解锁但仍未发送",
            "后态：synthetic-beta 的顾遥为积极回复并仅暂停本学院，沈澜仍未发送",
        ):
            self.assertIn(required, protocol)

    def test_invalid_utf8_cli_fails_without_traceback(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        table = Path(tempdir.name) / "workspace/targets/导师套磁状态表.md"
        table.parent.mkdir(parents=True)
        table.write_bytes(b"\xff\xfe")
        result = subprocess.run(
            [sys.executable, str(VALIDATOR), str(table)],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot decode status table", result.stdout)
        self.assertIn("STATUS_TABLE=FAIL", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_workspace_template_is_a_valid_bootstrap_document(self) -> None:
        result = subprocess.run(
            [sys.executable, str(VALIDATOR), str(WORKSPACE_TEMPLATE_TABLE)],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("STATUS_TABLE=PASS", result.stdout)

    def test_requires_academy_block_and_rejects_orphan_content(self) -> None:
        no_block = self.run_validator("# 导师套磁状态表\n\n发送事实：未经门禁的已发送。\n")
        self.assertNotEqual(no_block.returncode, 0)
        self.assertIn("missing academy block", no_block.stdout)
        self.assertIn("unexpected content", no_block.stdout)

        bootstrap_plus_fact = self.run_validator(
            WORKSPACE_TEMPLATE_TABLE.read_text(encoding="utf-8") + "\n发送事实：未经门禁的已发送。\n"
        )
        self.assertNotEqual(bootstrap_plus_fact.returncode, 0)
        self.assertIn("missing academy block", bootstrap_plus_fact.stdout)
        self.assertIn("unexpected content", bootstrap_plus_fact.stdout)

        orphaned = self.run_validator(
            FIXED_TIME_TABLE.replace("# 导师套磁状态表\n\n", "# 导师套磁状态表\n\n无关说明\n\n", 1),
            create_links=True,
        )
        self.assertNotEqual(orphaned.returncode, 0)
        self.assertIn("unexpected content", orphaned.stdout)

    def test_other_skills_delegate_status_table_updates_to_track(self) -> None:
        delegation = (
            "需要建立或更新联系计划时，显式加载并执行 `$track-mentor-outreach`；"
            "本 Skill 不直接编辑 `targets/导师套磁状态表.md`。"
        )
        for skill in ("screen-admissions-mentors", "prepare-mentor-outreach"):
            text = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn(delegation, text)
            self.assertEqual(text.count("$track-mentor-outreach"), 1)

        workspace_protocol = (ROOT / "workspace-template/AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(
            "只能由 `$track-mentor-outreach` 更新",
            workspace_protocol,
        )

    def test_skill_documents_the_frozen_queue_transitions(self) -> None:
        skill = (ROOT / "skills/track-mentor-outreach/SKILL.md").read_text(encoding="utf-8")
        required = (
            "学院之间独立并行；同学院按未发送表顺序串行。",
            "未回复满等待时长、官方回复、拒绝或无名额解锁下一位。",
            "积极回复或考核机会只暂停当前学院。",
            "检查器不计算等待时长或推断队列解锁。",
        )
        for sentence in required:
            self.assertIn(sentence, skill)

    def test_contract_shows_literal_metadata_and_table_skeleton(self) -> None:
        contract = STATUS_TABLE_CONTRACT.read_text(encoding="utf-8")
        skeleton = """```markdown
## 合成学院
- target_id: `synthetic-academy`
- 学院状态: `未开始`
- 当前动作: 等待用户提供外部事实
### 未发送
| 顺序 | 导师 | 导师研究方向 | 套磁信 | 发送条件 | 备注 |
| --- | --- | --- | --- | --- | --- |
### 已发送
| 导师 | 导师研究方向 | 发送时间 | 等待节点 | 回复状态 | 回复摘要 | 下一步 |
| --- | --- | --- | --- | --- | --- | --- |
```"""
        self.assertIn("`target_id` 和 `学院状态` 的值两侧反引号是必需字符", contract)
        self.assertIn(skeleton, contract)

    def run_validator(self, table: str, create_links: bool = False) -> subprocess.CompletedProcess[str]:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        workspace = Path(tempdir.name) / "workspace"
        table_path = workspace / "targets/导师套磁状态表.md"
        table_path.parent.mkdir(parents=True)
        table_path.write_text(table, encoding="utf-8")
        if create_links:
            for link in MATERIAL_LINKS:
                material = table_path.parent / link
                material.parent.mkdir(parents=True, exist_ok=True)
                material.write_text("# 虚构套磁信\n", encoding="utf-8")
                target_id, mentor_key = MATERIAL_IDENTITIES[link]
                notes = material.parent / ".meta/source-notes.md"
                notes.parent.mkdir()
                notes.write_text(
                    f"---\ntarget_id: {target_id}\nmentor_key: {mentor_key}\n---\n",
                    encoding="utf-8",
                )
        result = subprocess.run(
            [sys.executable, str(VALIDATOR), str(table_path)],
            text=True,
            capture_output=True,
            check=False,
        )
        result.workspace = workspace  # type: ignore[attr-defined]
        result.table_path = table_path  # type: ignore[attr-defined]
        return result

    def test_fixed_time_two_academies_passes(self) -> None:
        result = self.run_validator(FIXED_TIME_TABLE, create_links=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("STATUS_TABLE=PASS", result.stdout)

    def test_sent_material_notes_must_match_table_identity(self) -> None:
        for field, incorrect in (
            ("target_id", "synthetic-alpha"),
            ("mentor_key", "synthetic-alpha-lin-che"),
        ):
            tempdir = tempfile.TemporaryDirectory()
            self.addCleanup(tempdir.cleanup)
            workspace = Path(tempdir.name) / "workspace"
            shutil.copytree(SYNTHETIC_WORKSPACE, workspace)
            notes = workspace / "targets/synthetic-beta/mentor-outreach/顾遥/.meta/source-notes.md"
            notes.write_text(
                notes.read_text(encoding="utf-8").replace(
                    f"{field}: synthetic-beta-gu-yao" if field == "mentor_key" else f"{field}: synthetic-beta",
                    f"{field}: {incorrect}",
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(VALIDATOR), str(workspace / "targets/导师套磁状态表.md")],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0, field)
            self.assertIn("mentor material identity mismatch", result.stdout)

    def test_material_completion_is_not_send_evidence(self) -> None:
        invalid = FIXED_TIME_TABLE.replace("发送证据=用户确认", "发送证据=材料已完成", 1)
        result = self.run_validator(invalid, create_links=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid send evidence", result.stdout)

    def test_current_action_must_precede_the_unsent_table(self) -> None:
        action = "- 当前动作: 08-03 09:00 可联系周屿\n"
        invalid = FIXED_TIME_TABLE.replace(action, "", 1).replace("### 已发送", action + "### 已发送", 1)
        result = self.run_validator(invalid, create_links=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid block order", result.stdout)

    def test_malformed_metadata_cannot_be_ignored(self) -> None:
        invalid = FIXED_TIME_TABLE.replace(
            "### 未发送",
            "- target_id: `Synthetic Alpha`\n- 学院状态: 进行中\n### 未发送",
            1,
        )
        result = self.run_validator(invalid, create_links=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid target_id metadata", result.stdout)
        self.assertIn("invalid academy state metadata", result.stdout)

    def test_broken_relative_link_fails(self) -> None:
        result = self.run_validator(FIXED_TIME_TABLE, create_links=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("broken mentor link", result.stdout)

    def test_sent_mentor_cell_requires_exact_link_key_grammar(self) -> None:
        sent = "[林澈](synthetic-alpha/mentor-outreach/林澈/套磁信-林澈老师.md) <!-- mentor_key: synthetic-alpha-lin-che -->"
        for invalid_cell in (f"before {sent}", f"{sent} after", sent.replace(" -->", "-->")):
            result = self.run_validator(FIXED_TIME_TABLE.replace(sent, invalid_cell, 1), create_links=True)
            self.assertNotEqual(result.returncode, 0, invalid_cell)
            self.assertIn("invalid sent mentor cell", result.stdout)

    def test_unsent_mentor_cell_cannot_embed_a_link(self) -> None:
        cell = "周屿 <!-- mentor_key: synthetic-alpha-zhou-yu -->"
        invalid = "[周屿](synthetic-alpha/mentor-outreach/周屿/套磁信-周屿老师.md) <!-- mentor_key: synthetic-alpha-zhou-yu -->"
        result = self.run_validator(FIXED_TIME_TABLE.replace(cell, invalid, 1), create_links=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid unsent mentor cell", result.stdout)

    def test_sent_mentor_link_must_be_target_material_path(self) -> None:
        invalid = FIXED_TIME_TABLE.replace(
            "synthetic-alpha/mentor-outreach/林澈/套磁信-林澈老师.md",
            "index.md",
            1,
        )
        result = self.run_validator(invalid, create_links=True)
        (result.table_path.parent / "index.md").write_text("synthetic index\n", encoding="utf-8")  # type: ignore[attr-defined]
        result = subprocess.run(
            [sys.executable, str(VALIDATOR), str(result.table_path)],  # type: ignore[attr-defined]
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid mentor link path", result.stdout)

    def test_trailing_non_table_content_fails(self) -> None:
        result = self.run_validator(FIXED_TIME_TABLE + "\n### 意外标题\n未识别内容\n", create_links=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unexpected content", result.stdout)

    def test_unsent_material_link_must_be_readable_when_present(self) -> None:
        invalid = FIXED_TIME_TABLE.replace(
            "synthetic-alpha/mentor-outreach/周屿/套磁信-周屿老师.md",
            "synthetic-alpha/mentor-outreach/周屿/missing.md",
            1,
        )
        result = self.run_validator(invalid, create_links=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("broken material link", result.stdout)

    def test_external_record_must_be_safe_workspace_file(self) -> None:
        valid = FIXED_TIME_TABLE.replace(
            "发送证据=用户确认；用户记录已在系统外发送",
            "发送证据=外部记录:evidence/manual-send.md；用户记录已在系统外发送",
            1,
        )
        result = self.run_validator(valid, create_links=True)
        record = result.workspace / "evidence/manual-send.md"  # type: ignore[attr-defined]
        record.parent.mkdir()
        record.write_text("虚构外部记录\n", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(VALIDATOR), str(result.table_path)],  # type: ignore[attr-defined]
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        for bad_path in ("/tmp/record.md", "../record.md", "evidence/missing.md", "evidence/empty.md", "evidence/link.md"):
            if bad_path == "evidence/empty.md":
                (record.parent / "empty.md").write_text("", encoding="utf-8")
            if bad_path == "evidence/link.md":
                os.symlink(record, record.parent / "link.md")
            invalid = valid.replace("evidence/manual-send.md", bad_path, 1)
            failure = self.run_validator(invalid, create_links=True)
            if bad_path in {"evidence/empty.md", "evidence/link.md"}:
                target = failure.workspace / bad_path  # type: ignore[attr-defined]
                target.parent.mkdir(exist_ok=True)
                if bad_path.endswith("empty.md"):
                    target.write_text("", encoding="utf-8")
                else:
                    os.symlink(record, target)
            failure = subprocess.run(
                [sys.executable, str(VALIDATOR), str(failure.table_path)],  # type: ignore[attr-defined]
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(failure.returncode, 0, bad_path)
            self.assertIn("invalid external evidence", failure.stdout)

    def test_external_record_must_stay_under_evidence_root(self) -> None:
        for evidence_path in ("private/materials.yaml", "workspace.yaml", "evidence"):
            table = FIXED_TIME_TABLE.replace(
                "发送证据=用户确认；用户记录已在系统外发送",
                f"发送证据=外部记录:{evidence_path}；用户记录已在系统外发送",
                1,
            )
            result = self.run_validator(table, create_links=True)
            record = result.workspace / evidence_path  # type: ignore[attr-defined]
            record.parent.mkdir(parents=True, exist_ok=True)
            record.write_text("synthetic control file\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(VALIDATOR), str(result.table_path)],  # type: ignore[attr-defined]
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0, evidence_path)
            self.assertIn("invalid external evidence", result.stdout)

    def test_external_evidence_cannot_be_material_metadata_or_status_table(self) -> None:
        for evidence_path in (
            "targets/synthetic-alpha/mentor-outreach/林澈/.meta/source-notes.md",
            "Targets/synthetic-alpha/Mentor-Outreach/林澈/.meta/source-notes.md",
            "targets/导师套磁状态表.md",
        ):
            table = FIXED_TIME_TABLE.replace(
                "发送证据=用户确认；用户记录已在系统外发送",
                f"发送证据=外部记录:{evidence_path}；用户记录已在系统外发送",
                1,
            )
            result = self.run_validator(table, create_links=True)
            if evidence_path != "targets/导师套磁状态表.md":
                source_notes = result.workspace / evidence_path  # type: ignore[attr-defined]
                source_notes.parent.mkdir(parents=True, exist_ok=True)
                source_notes.write_text("material_status: DRAFT\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(VALIDATOR), str(result.table_path)],  # type: ignore[attr-defined]
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0, evidence_path)
            self.assertIn("invalid external evidence", result.stdout)

    def test_empty_academy_title_fails(self) -> None:
        result = self.run_validator(FIXED_TIME_TABLE.replace("## 合成甲学院", "## ", 1), create_links=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("empty academy title", result.stdout)

    def test_validator_does_not_calculate_waiting_time(self) -> None:
        table = FIXED_TIME_TABLE.replace("08-03 09:00 | 未回复", "08-01 09:01 | 未回复", 1)
        result = self.run_validator(table, create_links=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
