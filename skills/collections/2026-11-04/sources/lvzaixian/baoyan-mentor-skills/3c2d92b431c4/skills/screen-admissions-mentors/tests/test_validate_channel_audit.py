"""Synthetic contract tests for the configuration-driven channel audit."""

from __future__ import annotations

import copy
import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import validate_channel_audit as channel_audit


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _screening_bytes(document: dict[str, object]) -> bytes:
    return yaml.safe_dump(document, allow_unicode=True, sort_keys=False).encode("utf-8")


def _candidate_hash(document: dict[str, object]) -> str:
    candidates = document["candidates"]
    assert isinstance(candidates, list)
    keys = sorted(row["mentor_key"] for row in candidates)
    return _sha256(json.dumps(keys, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _config() -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "registry_version": "synthetic-test",
        "channels": [
            {
                "channel_id": "official-faculty",
                "default_applicability": "required",
                "risk_radar": False,
                "allowed_hosts": ["faculty.example.invalid"],
            },
            {
                "channel_id": "academic-index",
                "default_applicability": "conditional",
                "risk_radar": False,
                "allowed_hosts": ["scholar.example.invalid"],
            },
            {
                "channel_id": "community-risk",
                "default_applicability": "conditional",
                "risk_radar": True,
                "allowed_hosts": ["reviews.example.invalid"],
            },
        ],
    }


def _screening() -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "candidates": [
            {"mentor_key": "synthetic-m-001"},
            {"mentor_key": "synthetic-m-002"},
        ],
    }


def _coverage(mentor_key: str, status: str = "completed") -> dict[str, object]:
    return {"mentor_key": mentor_key, "status": status, "observations": []}


def _audit(screening: dict[str, object], screening_bytes: bytes) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "screening": {"sha256": _sha256(screening_bytes)},
        "candidate_universe": {"sha256": _candidate_hash(screening)},
        "channels": [
            {
                "channel_id": "official-faculty",
                "status": "completed",
                "coverage": [_coverage("synthetic-m-001"), _coverage("synthetic-m-002")],
            },
            {
                "channel_id": "academic-index",
                "status": "partial",
                "coverage": [
                    _coverage("synthetic-m-001"),
                    _coverage("synthetic-m-002", "partial"),
                ],
            },
            {
                "channel_id": "community-risk",
                "status": "not_applicable",
                "not_applicable_reason": "synthetic scope exclusion",
                "coverage": [],
            },
        ],
    }


class ChannelAuditTests(unittest.TestCase):
    """23 baseline checks plus two configuration replacement checks."""

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.config = _config()
        self.config_path = self.root / "channels.yaml"
        self.config_path.write_text(yaml.safe_dump(self.config, sort_keys=False), encoding="utf-8")
        self.rules = channel_audit.load_channel_config(self.config_path)
        self.screening = _screening()
        self.screening_bytes = _screening_bytes(self.screening)
        self.audit = _audit(self.screening, self.screening_bytes)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def assert_invalid(self, audit: dict[str, object], code: str) -> None:
        with self.assertRaises(channel_audit.ChannelAuditError) as caught:
            channel_audit.validate_document(audit, self.screening, self.screening_bytes, self.rules)
        self.assertIn(code, {issue.code for issue in caught.exception.issues})

    def validate(self, audit: dict[str, object] | None = None) -> channel_audit.ValidationResult:
        return channel_audit.validate_document(
            self.audit if audit is None else audit,
            self.screening,
            self.screening_bytes,
            self.rules,
        )

    def test_valid_partial_document(self) -> None:
        self.assertEqual(self.validate().research_completeness, "PARTIAL")

    def test_missing_registered_channel_is_invalid(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"].pop()
        self.assert_invalid(audit, "channel.missing")

    def test_unknown_channel_is_invalid(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["channel_id"] = "unknown-channel"
        self.assert_invalid(audit, "channel.unknown")

    def test_duplicate_channel_row_is_invalid(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"].append(copy.deepcopy(audit["channels"][0]))
        self.assert_invalid(audit, "channel.duplicate")

    def test_completed_channel_needs_coverage(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"] = []
        self.assert_invalid(audit, "coverage.empty")

    def test_not_applicable_needs_reason(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][2].pop("not_applicable_reason")
        self.assert_invalid(audit, "not_applicable.reason_required")

    def test_required_channel_cannot_be_not_applicable(self) -> None:
        audit = copy.deepcopy(self.audit)
        channel = audit["channels"][0]
        channel.update(status="not_applicable", not_applicable_reason="synthetic")
        channel["coverage"] = []
        self.assert_invalid(audit, "channel.required.not_applicable")

    def test_conditional_channel_can_be_not_applicable(self) -> None:
        self.audit["channels"][1].update(status="not_applicable", not_applicable_reason="synthetic")
        self.audit["channels"][1]["coverage"] = []
        self.assertEqual(self.validate().research_completeness, "COMPLETE")

    def test_not_applicable_channel_rejects_non_matching_coverage(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][1].update(
            status="completed",
            coverage=[_coverage("synthetic-m-001"), _coverage("synthetic-m-002")],
        )
        audit["channels"][2]["coverage"] = [
            _coverage("synthetic-m-001", "unscanned"),
            _coverage("synthetic-m-002", "not_applicable"),
        ]
        audit["channels"][2]["coverage"][1]["not_applicable_reason"] = "synthetic"
        self.assert_invalid(audit, "coverage.not_applicable.mismatch")

    def test_completed_channel_cannot_cover_only_a_subset(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"].pop()
        self.assert_invalid(audit, "coverage.incomplete")

    def test_unscanned_channel_is_valid_but_partial(self) -> None:
        self.audit["channels"][1].update(status="unscanned", coverage=[])
        self.assertEqual(self.validate().research_completeness, "PARTIAL")

    def test_risk_radar_observation_cannot_be_score_eligible(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][2].update(status="completed", coverage=[_coverage("synthetic-m-001"), _coverage("synthetic-m-002")])
        audit["channels"][2]["coverage"][0]["observations"] = [
            self.observation("https://reviews.example.invalid/a", score_eligible=True)
        ]
        self.assert_invalid(audit, "observation.risk_radar.score_eligible")

    def test_teaching_observation_cannot_be_score_eligible(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"][0]["observations"] = [
            self.observation("https://faculty.example.invalid/a", scope="teaching", score_eligible=True)
        ]
        self.assert_invalid(audit, "observation.teaching.score_eligible")

    def test_same_source_requires_single_lineage(self) -> None:
        audit = copy.deepcopy(self.audit)
        observations = [
            self.observation("https://faculty.example.invalid/a", independence_group="one"),
            self.observation("https://faculty.example.invalid/a", independence_group="two"),
        ]
        audit["channels"][0]["coverage"][0]["observations"] = observations
        self.assert_invalid(audit, "observation.url.reused")

    def test_duplicate_disposition_needs_canonical_reference(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"][0]["observations"] = [
            self.observation("https://faculty.example.invalid/a", disposition="duplicate")
        ]
        self.assert_invalid(audit, "observation.duplicate.reference_required")
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"][0]["observations"] = [
            self.observation("https://faculty.example.invalid/a"),
            {
                **self.observation("https://faculty.example.invalid/a", disposition="duplicate"),
                "duplicate_of": "https://faculty.example.invalid/a#not-normalized",
            },
        ]
        self.assert_invalid(audit, "observation.duplicate.reference_not_normalized")
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"][0]["observations"] = [
            self.observation("https://faculty.example.invalid/a"),
            {
                **self.observation("https://faculty.example.invalid/a", disposition="duplicate"),
                "duplicate_of": "https://faculty.example.invalid/a",
            },
        ]
        self.assertEqual(self.validate(audit).research_completeness, "PARTIAL")

    def test_discovery_only_observation_cannot_be_score_eligible(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"][0]["observations"] = [
            self.observation(
                "https://faculty.example.invalid/a",
                disposition="discovery_only",
                score_eligible=True,
            )
        ]
        self.assert_invalid(audit, "observation.disposition.score_eligible")

    def test_observation_host_must_come_from_registry(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"][0]["observations"] = [
            self.observation("https://untrusted.example.invalid/a")
        ]
        self.assert_invalid(audit, "observation.host.not_allowed")

    def test_fragment_repackaging_does_not_create_a_new_source(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"][0]["observations"] = [
            self.observation("https://faculty.example.invalid/a"),
            self.observation("https://faculty.example.invalid/a#repacked"),
        ]
        self.assert_invalid(audit, "observation.url.reused")

    def test_tracking_repackaging_does_not_create_a_new_source(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"][0]["observations"] = [
            self.observation("https://faculty.example.invalid/a"),
            self.observation("https://faculty.example.invalid/a?utm_source=synthetic"),
        ]
        self.assert_invalid(audit, "observation.url.reused")

    def test_default_port_repackaging_does_not_create_a_new_source(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["channels"][0]["coverage"][0]["observations"] = [
            self.observation("https://faculty.example.invalid/a"),
            self.observation("https://faculty.example.invalid:443/a"),
        ]
        self.assert_invalid(audit, "observation.url.reused")

    def test_hash_bindings_must_match_the_screening_bytes_and_census(self) -> None:
        for key in ("screening", "candidate_universe"):
            with self.subTest(key=key):
                audit = copy.deepcopy(self.audit)
                audit[key]["sha256"] = "0" * 64
                self.assert_invalid(audit, f"{key}.sha256.mismatch")

    def test_empty_candidate_census_is_invalid(self) -> None:
        screening = {"schema_version": "1.0", "candidates": []}
        source = _screening_bytes(screening)
        audit = _audit(screening, source)
        with self.assertRaises(channel_audit.ChannelAuditError) as caught:
            channel_audit.validate_document(audit, screening, source, self.rules)
        self.assertIn("candidate_universe.empty", {issue.code for issue in caught.exception.issues})

    def test_require_complete_text_returns_exit_three(self) -> None:
        code, output = self.run_cli(require_complete=True)
        self.assertEqual(code, 3)
        self.assertTrue(output.startswith("INCOMPLETE "), output)

    def test_require_complete_json_returns_exit_three(self) -> None:
        code, output = self.run_cli(require_complete=True, as_json=True)
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(output)["status"], "INCOMPLETE")

    def test_cli_config_error_does_not_echo_malformed_yaml_contents(self) -> None:
        screening_path = self.root / "screening.yaml"
        audit_path = self.root / "audit.yaml"
        marker = "channel-audit-probe@example.invalid"
        screening_path.write_bytes(self.screening_bytes)
        audit_path.write_text(f"channels: [{marker}", encoding="utf-8")
        output = io.StringIO()
        arguments = [str(audit_path), "--screening", str(screening_path), "--channel-config", str(self.config_path)]

        with patch.object(channel_audit, "validate_screening_document", return_value=None), redirect_stderr(output):
            code = channel_audit.main(arguments)

        self.assertEqual(code, 2)
        self.assertEqual(output.getvalue(), "CHANNEL_AUDIT=CONFIG_ERROR\n")
        self.assertNotIn(marker, output.getvalue())

    def test_custom_registry_replaces_the_default_set(self) -> None:
        config = {
            "channels": [
                {
                    "channel_id": channel_id,
                    "default_applicability": "required",
                    "risk_radar": False,
                    "allowed_hosts": [f"{channel_id}.example.invalid"],
                }
                for channel_id in ("custom-one", "custom-two", "custom-three")
            ]
        }
        path = self.root / "custom.yaml"
        path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
        rules = channel_audit.load_channel_config(path)
        audit = _audit(self.screening, self.screening_bytes)
        audit["channels"] = [
            {
                "channel_id": channel_id,
                "status": "completed",
                "coverage": [_coverage("synthetic-m-001"), _coverage("synthetic-m-002")],
            }
            for channel_id in rules
        ]
        result = channel_audit.validate_document(audit, self.screening, self.screening_bytes, rules)
        self.assertEqual(result.channel_count, 3)
        self.assertEqual({row["channel_id"] for row in audit["channels"]}, set(rules))

    def test_private_preferences_wrapper_is_a_registry(self) -> None:
        private = copy.deepcopy(self.config)
        private["screening_channels"] = private.pop("channels")
        path = self.root / "preferences.yaml"
        path.write_text(yaml.safe_dump(private, sort_keys=False), encoding="utf-8")
        rules = channel_audit.load_channel_config(path)
        self.assertEqual(set(rules), {"official-faculty", "academic-index", "community-risk"})

    @staticmethod
    def observation(
        url: str,
        *,
        disposition: str = "evidence_candidate",
        scope: str = "research",
        independence_group: str = "synthetic-source",
        score_eligible: bool = False,
    ) -> dict[str, object]:
        return {
            "url": url,
            "disposition": disposition,
            "scope": scope,
            "independence_group": independence_group,
            "score_eligible": score_eligible,
        }

    def run_cli(self, *, require_complete: bool, as_json: bool = False) -> tuple[int, str]:
        screening_path = self.root / "screening.yaml"
        audit_path = self.root / "audit.yaml"
        screening_path.write_bytes(self.screening_bytes)
        audit_path.write_text(yaml.safe_dump(self.audit, sort_keys=False), encoding="utf-8")
        arguments = [str(audit_path), "--screening", str(screening_path), "--channel-config", str(self.config_path)]
        if require_complete:
            arguments.append("--require-complete")
        if as_json:
            arguments.append("--json")
        output = io.StringIO()
        with patch.object(channel_audit, "validate_screening_document", return_value=None), redirect_stdout(output), redirect_stderr(output):
            code = channel_audit.main(arguments)
        return code, output.getvalue().strip()


if __name__ == "__main__":
    unittest.main()
