from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
VALIDATOR_PATH = REPOSITORY_ROOT / "scripts" / "validate_skills.py"
SPEC = importlib.util.spec_from_file_location("skill_validator", VALIDATOR_PATH)
assert SPEC and SPEC.loader
validator = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = validator
SPEC.loader.exec_module(validator)


def _gallery(tmp_path: Path) -> Path:
    gallery = tmp_path / validator.FIGURE_REFERENCE_GALLERY
    gallery.mkdir(parents=True)
    (gallery / "NOTICE.md").write_text("Licensed references only.\n", encoding="utf-8")
    asset = gallery / "third-party" / "licensed.svg"
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b"licensed-reference")
    ledger = {
        "schema_version": "1",
        "entries": [
            {
                "id": "licensed_reference",
                "kind": "quantitative",
                "asset": "third-party/licensed.svg",
                "sha256": hashlib.sha256(asset.read_bytes()).hexdigest(),
                "rights": {
                    "license_id": "MIT",
                    "license_url": "https://example.invalid/license",
                    "attribution": "Test attribution",
                },
                "source": {
                    "source_url": "https://example.invalid/source",
                    "revision": "test-revision",
                    "retrieved_at": "2026-08-17",
                },
                "usage": ["visual reference"],
            }
        ],
    }
    (gallery / "gallery.json").write_text(json.dumps(ledger), encoding="utf-8")
    return gallery


def _write_local_override(gallery: Path, source_root: Path, asset_path: str = "reference.png") -> str:
    source_asset = source_root / "reference.png"
    expected_hash = hashlib.sha256(source_asset.read_bytes()).hexdigest()
    payload = {
        "schema_version": "1",
        "mode": "user_authorized_local_only",
        "distribution": "forbidden",
        "priority": "highest",
        "root": str(source_root),
        "policy": "Reference-only visual grounding. Do not copy, trace, distribute, or include assets in outputs.",
        "entries": [
            {
                "id": "external_reference",
                "path": asset_path,
                "categories": ["architecture"],
                "reference_only": True,
                "sha256": expected_hash,
            }
        ],
    }
    (gallery / validator.LOCAL_REFERENCE_OVERRIDE_FILE).write_text(json.dumps(payload), encoding="utf-8")
    return expected_hash


def test_local_reference_override_is_optional(tmp_path: Path) -> None:
    findings: list[validator.Finding] = []

    assert validator.check_local_figure_reference_override(tmp_path, findings) == set()
    assert findings == []


def test_local_reference_override_accepts_authorized_reference_only_catalog(tmp_path: Path, monkeypatch) -> None:
    gallery = _gallery(tmp_path)
    source_root = tmp_path / "figures4papers" / "assets"
    source_root.mkdir(parents=True)
    (source_root / "reference.png").write_bytes(b"local-only-reference")
    monkeypatch.setattr(validator, "LOCAL_REFERENCE_OVERRIDE_ROOT", source_root)
    expected_hash = _write_local_override(gallery, source_root)
    findings: list[validator.Finding] = []

    assert validator.check_local_figure_reference_override(tmp_path, findings) == {expected_hash}
    assert findings == []


def test_local_reference_override_rejects_paths_outside_authorized_root(tmp_path: Path, monkeypatch) -> None:
    gallery = _gallery(tmp_path)
    source_root = tmp_path / "figures4papers" / "assets"
    source_root.mkdir(parents=True)
    (source_root / "reference.png").write_bytes(b"local-only-reference")
    monkeypatch.setattr(validator, "LOCAL_REFERENCE_OVERRIDE_ROOT", source_root)
    _write_local_override(gallery, source_root, "../outside.png")
    findings: list[validator.Finding] = []

    validator.check_local_figure_reference_override(tmp_path, findings)

    assert any("invalid or missing local reference path" in finding.message for finding in findings)


def test_bundled_gallery_rejects_copied_local_only_reference_asset(tmp_path: Path, monkeypatch) -> None:
    gallery = _gallery(tmp_path)
    source_root = tmp_path / "figures4papers" / "assets"
    source_root.mkdir(parents=True)
    source_asset = source_root / "reference.png"
    source_asset.write_bytes(b"local-only-reference")
    copied_asset = gallery / "third-party" / "copied-reference.png"
    copied_asset.write_bytes(source_asset.read_bytes())
    monkeypatch.setattr(validator, "LOCAL_REFERENCE_OVERRIDE_ROOT", source_root)
    findings: list[validator.Finding] = []

    validator.check_figure_reference_gallery(tmp_path, findings)

    assert any("contains a copied asset from a local-only prohibited source" in finding.message for finding in findings)
