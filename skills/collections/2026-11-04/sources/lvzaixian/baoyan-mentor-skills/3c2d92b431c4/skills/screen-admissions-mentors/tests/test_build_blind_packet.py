from __future__ import annotations

import copy
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_blind_packet as packet  # noqa: E402


def synthetic_document() -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "target": {
            "target_id": "synthetic-t-001",
            "institution": "合成甲大学",
            "department": "合成计算学院",
            "blind_identity_tokens": ["合成甲大学", "合成计算学院", "Synthetic Program"],
            "user_constraints": {
                "unacceptable": ["长期固定坐班"],
                "strong_preferences": ["时间可预期"],
                "compromises": ["沟通频率可协商"],
            },
        },
        "sources": [
            {
                "source_key": "SRC-001",
                "locator": "https://faculty.example.invalid/mentor-a",
                "contact": "mentor-a@example.invalid",
            }
        ],
        "candidates": [
            {
                "mentor_key": "synthetic-m-001",
                "display_name": "合成导师甲",
                "title": "教授",
                "direction": "联邦学习安全",
                "workflow_state": "READY_FOR_USER_REVIEW",
                "contact_readiness": "VERIFY_FIRST",
            },
            {
                "mentor_key": "synthetic-m-002",
                "display_name": "合成导师乙",
                "title": "副教授",
                "direction": "可信机器学习",
                "workflow_state": "EVIDENCE_QUEUE",
                "contact_readiness": "NO",
            },
        ],
        "claims": [
            {
                "claim_key": "CLM-001",
                "mentor_key": "synthetic-m-001",
                "dimension": "freedom",
                "blind_tags": ["constraint", "freedom"],
                "direction": "联邦学习安全",
            },
            {
                "claim_key": "CLM-002",
                "mentor_key": "synthetic-m-002",
                "dimension": "guidance",
                "blind_tags": ["guidance"],
                "direction": "可信机器学习",
            },
        ],
        "scores": [
            {"mentor_key": "synthetic-m-001", "dimension": "reputation", "score": 5},
            {"mentor_key": "synthetic-m-002", "dimension": "freedom", "score": 1},
        ],
    }


class BuildBlindPacketTests(unittest.TestCase):
    def setUp(self) -> None:
        self.document = synthetic_document()
        self.validator = patch.object(packet, "_validate_screening", return_value=None)
        self.validator.start()
        self.addCleanup(self.validator.stop)

    def build(self, output: Path, document: dict[str, object] | None = None, **kwargs: object) -> None:
        packet.build_packet(
            document or self.document,
            output,
            source_file_sha256="a" * 64,
            channel_config_sha256="b" * 64,
            _nonce_factory=lambda: b"fixed-test-nonce",
            **kwargs,
        )

    @staticmethod
    def snapshot(directory: Path) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in directory.iterdir()}

    def test_pass1_excludes_identity_ranking_scores_and_state(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output)
            text = (output / "pass1-input.json").read_text(encoding="utf-8")

        for forbidden in (
            "合成导师甲",
            "合成导师乙",
            "synthetic-m-001",
            "synthetic-m-002",
            "synthetic-t-001",
            "合成甲大学",
            "教授",
            "reputation",
            "scores",
            "workflow_state",
            "contact_readiness",
        ):
            self.assertNotIn(forbidden, text)

    def test_constraint_identity_token_is_not_disclosed_to_pass1(self) -> None:
        document = copy.deepcopy(self.document)
        document["target"]["user_constraints"]["unacceptable"].append("合成甲大学")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output, document)
            payload = json.loads((output / "pass1-input.json").read_text(encoding="utf-8"))

        self.assertNotIn("合成甲大学", json.dumps(payload, ensure_ascii=False))
        self.assertEqual(payload["constraint_counts"]["unacceptable"], 2)

    def test_urls_and_emails_are_not_disclosed_to_pass1(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output)
            text = (output / "pass1-input.json").read_text(encoding="utf-8")

        self.assertNotIn("https://", text)
        self.assertNotIn("@example.invalid", text)

    def test_target_alias_in_constraint_is_not_disclosed_to_pass1(self) -> None:
        document = copy.deepcopy(self.document)
        document["target"]["user_constraints"]["strong_preferences"].append("合成计算学院")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output, document)
            payload = json.loads((output / "pass1-input.json").read_text(encoding="utf-8"))

        self.assertNotIn("合成计算学院", json.dumps(payload, ensure_ascii=False))
        self.assertEqual(payload["constraint_counts"]["strong_preferences"], 2)

    def test_constraint_prose_is_not_disclosed_regardless_of_case(self) -> None:
        document = copy.deepcopy(self.document)
        document["target"]["user_constraints"]["compromises"].append("synthetic program")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output, document)
            payload = json.loads((output / "pass1-input.json").read_text(encoding="utf-8"))

        self.assertNotIn("synthetic program", json.dumps(payload, ensure_ascii=False).casefold())
        self.assertEqual(payload["constraint_counts"]["compromises"], 2)

    def test_claim_without_blind_tags_is_rejected(self) -> None:
        document = copy.deepcopy(self.document)
        document["claims"][0].pop("blind_tags")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(packet.BlindPacketError):
                self.build(Path(directory) / "packet", document)

    def test_claim_with_unknown_blind_tag_is_rejected(self) -> None:
        document = copy.deepcopy(self.document)
        document["claims"][0]["blind_tags"] = ["unreviewed-tag"]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(packet.BlindPacketError):
                self.build(Path(directory) / "packet", document)

    def test_direction_claim_is_rejected(self) -> None:
        document = copy.deepcopy(self.document)
        document["claims"][0]["blind_tags"] = ["direction"]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(packet.BlindPacketError):
                self.build(Path(directory) / "packet", document)

    def test_fixed_nonce_is_independent_of_source_order(self) -> None:
        first = copy.deepcopy(self.document)
        second = copy.deepcopy(self.document)
        second["candidates"].reverse()
        second["claims"].reverse()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build(root / "first", first)
            self.build(root / "second", second)
            self.assertEqual(
                (root / "first/pass1-input.json").read_bytes(),
                (root / "second/pass1-input.json").read_bytes(),
            )

    def test_reputation_is_removed_while_constraint_counts_are_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output)
            payload = json.loads((output / "pass1-input.json").read_text(encoding="utf-8"))

        self.assertEqual(
            payload["constraint_counts"],
            {"unacceptable": 1, "strong_preferences": 1, "compromises": 1},
        )
        self.assertNotIn("reputation", json.dumps(payload, ensure_ascii=False))

    def test_constraint_prose_is_absent_from_pass1(self) -> None:
        document = copy.deepcopy(self.document)
        document["target"]["user_constraints"]["unacceptable"].extend(["深度学习", "深度学习方向"])
        document["target"]["user_constraints"]["strong_preferences"].append("联邦学习")
        document["target"]["user_constraints"]["compromises"].append("federated learning")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output, document)
            serialized = (output / "pass1-input.json").read_text(encoding="utf-8")
            payload = json.loads(serialized)

        for text in (
            "深度学习",
            "深度学习方向",
            "联邦学习",
            "federated learning",
            "长期固定坐班",
            "时间可预期",
            "沟通频率可协商",
        ):
            self.assertNotIn(text, serialized)
        self.assertEqual(
            payload["constraint_counts"],
            {"unacceptable": 3, "strong_preferences": 2, "compromises": 2},
        )

    def test_invalid_rebuild_preserves_previous_success_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output)
            before = self.snapshot(output)
            invalid = copy.deepcopy(self.document)
            invalid["claims"][0].pop("blind_tags")

            with self.assertRaises(packet.BlindPacketError):
                self.build(output, invalid, replace=True)

            self.assertEqual(before, self.snapshot(output))

    def test_existing_output_is_rejected_without_replace(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output)
            before = self.snapshot(output)
            with self.assertRaisesRegex(packet.BlindPacketError, "output"):
                self.build(output)
            self.assertEqual(before, self.snapshot(output))

    def test_replace_successfully_replaces_existing_packet(self) -> None:
        changed = copy.deepcopy(self.document)
        changed["target"]["user_constraints"]["unacceptable"] = ["不接受长期夜间值守", "不接受固定坐班"]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output)
            before = (output / "pass1-input.json").read_bytes()
            self.build(output, changed, replace=True)
            after = (output / "pass1-input.json").read_bytes()

            self.assertNotEqual(before, after)
            self.assertFalse(list(Path(directory).glob(".packet.backup-*")))

    def test_publish_failure_restores_previous_packet(self) -> None:
        changed = copy.deepcopy(self.document)
        changed["target"]["user_constraints"]["unacceptable"] = ["不接受长期夜间值守"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "packet"
            self.build(output)
            before = self.snapshot(output)
            original_replace = packet.os.replace

            def fail_stage_publish(source: object, destination: object) -> None:
                source_path = Path(source)
                if source_path.name.startswith(".blind-stage-") and Path(destination) == output:
                    raise OSError("forced publication failure")
                original_replace(source, destination)

            with patch.object(packet.os, "replace", side_effect=fail_stage_publish):
                with self.assertRaises(packet.BlindPacketError):
                    self.build(output, changed, replace=True)

            self.assertEqual(before, self.snapshot(output))
            self.assertFalse(list(root.glob(".blind-stage-*")))
            self.assertFalse(list(root.glob(".packet.backup-*")))

    def test_identity_map_is_mode_0600(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output)
            mode = stat.S_IMODE((output / "identity-map.json").stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_manifest_is_narrow_and_identity_free(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            self.build(output)
            manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
            serialized = json.dumps(manifest, ensure_ascii=False)

        self.assertEqual(
            set(manifest),
            {
                "schema_version",
                "source_file_sha256",
                "channel_config_sha256",
                "artifact_sha256",
                "randomization",
                "leakage_scan",
                "reviewer_prohibited_items",
            },
        )
        for forbidden in ("合成导师甲", "synthetic-m-001", "合成甲大学", "fixed-test-nonce"):
            self.assertNotIn(forbidden, serialized)
        self.assertIn("commitment", manifest["randomization"])

    def test_stage_and_backup_are_cleaned_after_prepublication_failure(self) -> None:
        invalid = copy.deepcopy(self.document)
        invalid["claims"][0].pop("blind_tags")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(packet.BlindPacketError):
                self.build(root / "packet", invalid)
            self.assertFalse(list(root.glob(".blind-stage-*")))
            self.assertFalse(list(root.glob(".packet.backup-*")))

    def test_screening_validation_failure_does_not_mutate_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "packet"
            with patch.object(packet, "_validate_screening", side_effect=ValueError("invalid")):
                with self.assertRaises(packet.BlindPacketError):
                    self.build(output)
            self.assertFalse(output.exists())

    def test_rejects_symlink_and_non_directory_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regular = root / "regular-file"
            regular.write_text("not a packet", encoding="utf-8")
            with self.assertRaises(packet.BlindPacketError):
                self.build(regular)

            link = root / "packet-link"
            link.symlink_to(root / "target", target_is_directory=True)
            with self.assertRaises(packet.BlindPacketError):
                self.build(link)

    def test_cli_reports_a_stable_safe_input_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "build_blind_packet.py"),
                    str(root / "private-name-should-not-echo.yaml"),
                    str(root / "packet"),
                    "--channel-config",
                    str(root / "private-channel-should-not-echo.yaml"),
                ],
                text=True,
                capture_output=True,
                check=False,
            )

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "BLIND_PACKET=ERROR category=input\n")
        self.assertNotIn("private-name-should-not-echo", result.stderr)


if __name__ == "__main__":
    unittest.main()
