from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
FIXTURE = ROOT / "tests" / "fixtures" / "valid-screening.yaml"
sys.path.insert(0, str(SCRIPTS))

from validate_screening import (  # noqa: E402
    ScreeningValidationError,
    load_document,
    validate_document,
)


class ValidateScreeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.document = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))

    def assert_invalid(self, document: object, code: str) -> None:
        with self.assertRaises(ScreeningValidationError) as caught:
            validate_document(document)
        self.assertIn(code, {issue.code for issue in caught.exception.issues})

    def refresh_metrics(self, document: dict) -> None:
        result = validate_document({**document, "reported_metrics": {}})
        document["reported_metrics"] = result.metrics

    def test_accepts_valid_populated_document(self) -> None:
        result = validate_document(self.document)
        self.assertEqual((result.candidate_count, result.score_count), (2, 2))
        self.assertIsNone(result.metrics["synthetic-m-001"]["normalized_score"])

    def test_accepts_exact_empty_bootstrap_document(self) -> None:
        bootstrap = {
            "schema_version": "1.0",
            "target": {"target_id": "target-id-required", "display_name": ""},
            "candidates": [],
            "sources": [],
            "claims": [],
            "scores": [],
        }
        result = validate_document(bootstrap)
        self.assertEqual((result.candidate_count, result.score_count, result.metrics), (0, 0, {}))

    def test_rejects_bootstrap_with_run_or_content(self) -> None:
        document = {
            "schema_version": "1.0",
            "run": {"run_id": "not-a-bootstrap"},
            "target": {"target_id": "target-id-required", "display_name": ""},
            "candidates": [],
            "sources": [],
            "claims": [],
            "scores": [],
        }
        self.assert_invalid(document, "bootstrap.exact_shape")

    def test_rejects_bootstrap_with_extra_target_fields(self) -> None:
        document = {
            "schema_version": "1.0",
            "target": {
                "target_id": "target-id-required",
                "display_name": "",
                "institution": "must-not-be-here",
            },
            "candidates": [],
            "sources": [],
            "claims": [],
            "scores": [],
        }
        self.assert_invalid(document, "bootstrap.target.exact_shape")

    def test_rejects_noncanonical_cross_skill_target_id(self) -> None:
        document = copy.deepcopy(self.document)
        document["target"]["target_id"] = "Synthetic-Target"
        self.assert_invalid(document, "target.target_id.invalid")

        bootstrap = {
            "schema_version": "1.0",
            "target": {"target_id": "Synthetic-Target", "display_name": ""},
            "candidates": [],
            "sources": [],
            "claims": [],
            "scores": [],
        }
        self.assert_invalid(bootstrap, "bootstrap.target_id.invalid")

    def test_rejects_empty_populated_candidate_census(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"] = []
        document["sources"] = []
        document["claims"] = []
        document["scores"] = []
        document["reported_metrics"] = {}
        self.assert_invalid(document, "candidate.census.empty")

    def test_rejects_source_without_locator_or_date(self) -> None:
        document = copy.deepcopy(self.document)
        document["sources"][0]["locator"] = ""
        document["sources"][0]["retrieved_at"] = "yesterday"
        self.assert_invalid(document, "source.locator.required")
        self.assert_invalid(document, "source.retrieved_at.invalid")

    def test_accepts_verified_official_email_on_its_mentor_source(self) -> None:
        document = copy.deepcopy(self.document)
        document["sources"][0]["official_email"] = {
            "value": "mentor.a@faculty.example.invalid",
            "status": "verified",
        }
        self.assertEqual(validate_document(document).candidate_count, 2)

    def test_rejects_malformed_official_email_value(self) -> None:
        document = copy.deepcopy(self.document)
        document["sources"][0]["official_email"]["value"] = "not-an-email"
        self.assert_invalid(document, "source.official_email.value.invalid")

    def test_rejects_multiline_official_email_value(self) -> None:
        document = copy.deepcopy(self.document)
        document["sources"][0]["official_email"]["value"] = "mentor.a@faculty.example.invalid\r\nBcc: injected"
        self.assert_invalid(document, "source.official_email.value.invalid")

    def test_rejects_official_email_for_an_unknown_source_mentor(self) -> None:
        document = copy.deepcopy(self.document)
        document["sources"][0]["mentor_key"] = "synthetic-missing"
        document["sources"][0]["official_email"] = {
            "value": "mentor.a@faculty.example.invalid",
            "status": "verified",
        }
        self.assert_invalid(document, "source.mentor_key.unknown")

    def test_verified_official_email_requires_confirmed_source_identity(self) -> None:
        document = copy.deepcopy(self.document)
        document["sources"][0]["identity_status"] = "unconfirmed"
        self.assert_invalid(document, "source.official_email.verified.identity_status.confirmed_required")

    def test_rejects_verified_email_bound_to_multiple_mentors(self) -> None:
        document = copy.deepcopy(self.document)
        duplicate = copy.deepcopy(document["sources"][0])
        duplicate.update(
            source_key="SYN-S-003",
            mentor_key="synthetic-m-002",
            locator="https://faculty.example.invalid/people/synthetic-b",
            independence_group="official-profile-b",
        )
        document["sources"].append(duplicate)
        self.assert_invalid(document, "source.official_email.verified.mentor_key.conflict")

    def test_rejects_official_email_without_the_exact_evidence_shape(self) -> None:
        for evidence, code in (
            ({"value": "mentor.a@faculty.example.invalid"}, "source.official_email.exact_shape"),
            ({"value": "", "status": "verified"}, "source.official_email.value.required"),
            ({"value": "mentor.a@faculty.example.invalid", "status": "confirmed"}, "source.official_email.status.invalid"),
            (
                {"value": "mentor.a@faculty.example.invalid", "status": "verified", "note": "unbound"},
                "source.official_email.exact_shape",
            ),
        ):
            with self.subTest(evidence=evidence):
                document = copy.deepcopy(self.document)
                document["sources"][0]["official_email"] = evidence
                self.assert_invalid(document, code)

    def test_rejects_unlisted_source_fields(self) -> None:
        document = copy.deepcopy(self.document)
        document["sources"][0]["unbound_note"] = "not a canonical source field"
        self.assert_invalid(document, "source.field.unexpected")

    def test_rejects_yaml_no_boolean_collision(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"][0]["contact_readiness"] = False
        self.assert_invalid(document, "candidate.contact_readiness.invalid")

    def test_rejects_duplicate_stable_keys(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"].append(copy.deepcopy(document["candidates"][0]))
        self.assert_invalid(document, "candidate.mentor_key.duplicate")

    def test_rejects_noncanonical_cross_skill_mentor_key(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"][0]["mentor_key"] = "SYN-M-001"
        self.assert_invalid(document, "candidate.mentor_key.invalid")

    def test_rejects_noncanonical_cross_reference_mentor_keys(self) -> None:
        for collection, code in (
            ("sources", "source.mentor_key.invalid"),
            ("claims", "claim.mentor_key.invalid"),
            ("scores", "score.mentor_key.invalid"),
        ):
            with self.subTest(collection=collection):
                document = copy.deepcopy(self.document)
                document[collection][0]["mentor_key"] = "SYN-M-001"
                self.assert_invalid(document, code)

    def test_rejects_communication_state_field_aliases(self) -> None:
        for field in ("communication_status", "contact_state", "send_status", "reply_state", "通信状态", "发送状态"):
            with self.subTest(field=field):
                document = copy.deepcopy(self.document)
                document["candidates"][0][field] = "已发送"
                self.assert_invalid(document, "candidate.communication_state.forbidden")

    def test_rejects_nonstring_candidate_field_name(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"][0][1] = "not-a-schema-field"
        self.assert_invalid(document, "candidate.field.unexpected")

    def test_rejects_score_without_claim(self) -> None:
        document = copy.deepcopy(self.document)
        document["scores"][0]["claim_keys"] = []
        self.assert_invalid(document, "score.claim_keys.required")

    def test_rejects_score_claim_for_old_application_level(self) -> None:
        document = copy.deepcopy(self.document)
        document["claims"][0]["application_level"] = "博士"
        self.assert_invalid(document, "score.claim.application_level")

    def test_accepts_evidence_backed_three_point_score(self) -> None:
        document = copy.deepcopy(self.document)
        document["scores"][0]["score"] = 3
        document["reported_metrics"]["synthetic-m-001"]["known_weighted_score"] = 19.0
        result = validate_document(document)
        self.assertEqual(result.metrics["synthetic-m-001"]["known_weighted_score"], 19.0)

    def test_rejects_compound_claim_type(self) -> None:
        document = copy.deepcopy(self.document)
        document["claims"][0]["claim_type"] = ["fact", "inference"]
        self.assert_invalid(document, "claim.claim_type.invalid")

    def test_rejects_rumor_claim_as_score_evidence(self) -> None:
        document = copy.deepcopy(self.document)
        document["claims"][0]["claim_type"] = "rumor"
        self.assert_invalid(document, "score.claim.ineligible")

    def test_rejects_stale_claim_as_score_evidence(self) -> None:
        document = copy.deepcopy(self.document)
        document["claims"][0]["freshness"] = "stale"
        self.assert_invalid(document, "score.claim.ineligible")

    def test_rejects_absence_claim_as_score_evidence(self) -> None:
        document = copy.deepcopy(self.document)
        document["claims"][0]["claim_type"] = "absence"
        self.assert_invalid(document, "score.claim.ineligible")

    def test_rejects_indirect_claim_as_score_evidence(self) -> None:
        document = copy.deepcopy(self.document)
        document["claims"][0]["evidence_type"] = "indirect"
        self.assert_invalid(document, "score.claim.ineligible")

    def test_requires_normalized_score_suppression_for_partial_core_coverage(self) -> None:
        document = copy.deepcopy(self.document)
        document["reported_metrics"]["synthetic-m-001"]["normalized_score"] = 80
        self.assert_invalid(document, "metrics.normalized.must_be_suppressed")

    def test_reputation_cannot_unlock_normalized_score(self) -> None:
        document = copy.deepcopy(self.document)
        document["scores"] = [copy.deepcopy(document["scores"][1])]
        document["reported_metrics"]["synthetic-m-001"] = {
            "known_weighted_score": 4.0,
            "known_coverage": 5,
            "normalized_score": 80,
            "unknown_dimensions": ["freedom", "graduation", "internship", "communication", "guidance"],
        }
        document["candidates"][0]["unknown_dimensions"] = [
            "freedom", "graduation", "internship", "communication", "guidance", "resources"
        ]
        self.assert_invalid(document, "metrics.normalized.must_be_suppressed")

    def test_requires_fixed_core_dimensions(self) -> None:
        document = copy.deepcopy(self.document)
        document["core_dimensions"][-1] = "reputation"
        self.assert_invalid(document, "core_dimensions.fixed")

    def test_rejects_scored_dimension_listed_as_unknown(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"][0]["unknown_dimensions"].append("freedom")
        self.assert_invalid(document, "candidate.unknown_dimensions.mismatch")

    def test_requires_exact_unknown_dimension_closure(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"][0]["unknown_dimensions"].remove("resources")
        self.assert_invalid(document, "candidate.unknown_dimensions.mismatch")

    def test_prepare_contact_requires_user_material_authorization(self) -> None:
        document = copy.deepcopy(self.document)
        candidate = document["candidates"][0]
        candidate["contact_readiness"] = "PREPARE_CONTACT"
        candidate["material_authorization_basis"] = ""
        self.assert_invalid(document, "candidate.material_authorization.required")

    def test_ready_for_review_requires_confirmed_three_axes(self) -> None:
        document = copy.deepcopy(self.document)
        candidate = document["candidates"][1]
        candidate["workflow_state"] = "READY_FOR_USER_REVIEW"
        candidate["contact_readiness"] = "READY_FOR_USER_CONFIRMATION"
        self.assert_invalid(document, "state.review.confirmation_required")

    def test_ineligible_candidate_must_be_excluded(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"][0]["eligibility_status"] = "ineligible"
        self.assert_invalid(document, "state.ineligible.must_be_excluded")

    def test_excluded_candidate_cannot_claim_contact_readiness(self) -> None:
        document = copy.deepcopy(self.document)
        candidate = document["candidates"][0]
        candidate["workflow_state"] = "EXCLUDED"
        candidate["contact_readiness"] = "VERIFY_FIRST"
        self.assert_invalid(document, "state.excluded.contact_readiness")

    def test_layer_b_requires_confirmed_identity_eligibility_and_direction(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"][1]["recommendation_layer"] = "B"
        self.assert_invalid(document, "layer.b.confirmed_axes_required")

    def test_layer_a_requires_full_core_evidence(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"][0]["recommendation_layer"] = "A"
        self.assert_invalid(document, "layer.a.core_evidence_required")

    def test_layer_a_requires_current_application_level_evidence(self) -> None:
        document = copy.deepcopy(self.document)
        document["candidates"][0]["recommendation_layer"] = "A"
        document["claims"][0]["application_level"] = "博士"
        self.assert_invalid(document, "score.claim.application_level")

    def test_load_document_and_json_cli_are_read_only(self) -> None:
        loaded = load_document(FIXTURE)
        self.assertEqual(loaded["target"]["target_id"], "synthetic-computing-2027")
        before = FIXTURE.read_bytes()
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "validate_screening.py"), str(FIXTURE), "--json"],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "PASS")
        self.assertEqual(FIXTURE.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
