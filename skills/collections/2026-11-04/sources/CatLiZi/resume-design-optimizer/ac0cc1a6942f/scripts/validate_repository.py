#!/usr/bin/env python3
"""Validate the portable structure and privacy boundaries of this Agent Skill."""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from pathlib import Path
from urllib.parse import unquote

from scan_sensitive_data import scan_paths


ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "resume-design-optimizer"
EXPECTED_TEMPLATES = {
    "academic-minimal",
    "civic-slate",
    "classic-professional",
    "quiet-rail",
    "signal-tech",
}
EXPECTED_PREVIEW_IMAGES = {
    *(f"assets/html-template-previews/{template_id}.png" for template_id in EXPECTED_TEMPLATES),
    "assets/html-template-previews/gallery.png",
}
RASTER_IMAGE_SUFFIXES = {".heic", ".jpeg", ".jpg", ".png", ".webp"}
PNG_PRIVATE_METADATA_CHUNKS = {b"eXIf", b"iTXt", b"tEXt", b"zTXt"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate the Skill repository; --release adds publication metadata gates."
    )
    parser.add_argument(
        "--release",
        action="store_true",
        help="Also reject unresolved repository-owner and changelog placeholders",
    )
    return parser.parse_args()
REQUIRED_FILES = {
    ".gitignore",
    ".github/workflows/validate.yml",
    ".pre-commit-config.yaml",
    "CHANGELOG.md",
    "CODE_OF_CONDUCT.md",
    "COMPATIBILITY.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "README.md",
    "README.zh-CN.md",
    "RELEASING.md",
    "SECURITY.md",
    "SKILL.md",
    "THIRD_PARTY_NOTICES.md",
    "agents/openai.yaml",
    "assets/html-template-gallery.html",
    "assets/html-template-previews/manifest.json",
    "assets/html-templates/manifest.json",
    "package.json",
    "package-lock.json",
    "references/onboarding-and-lifecycle.md",
    "references/evidence-hierarchy-and-first-screen.md",
    "references/education-experience-and-research-details.md",
    "references/iterative-content-and-layout-refinement.md",
    "references/strict-resume-audit.md",
    "scripts/init_career_workspace.py",
    "scripts/measure_resume_html.mjs",
}


def relative(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def png_private_metadata_chunks(path: Path) -> set[str]:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid PNG signature")
    offset = 8
    found: set[str] = set()
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = data[offset + 4 : offset + 8]
        chunk_end = offset + 12 + length
        if chunk_end > len(data):
            raise ValueError("truncated PNG chunk")
        if chunk_type in PNG_PRIVATE_METADATA_CHUNKS:
            found.add(chunk_type.decode("ascii"))
        offset = chunk_end
        if chunk_type == b"IEND":
            return found
    raise ValueError("missing PNG IEND chunk")


def parse_frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md must start with YAML frontmatter")
    try:
        end = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    except StopIteration as exc:
        raise ValueError("SKILL.md frontmatter is not closed") from exc
    values: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        if ":" not in line:
            raise ValueError(f"invalid frontmatter line: {line!r}")
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def markdown_links(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return re.findall(r"(?<!!)\[[^\]]*\]\(([^)]+)\)", text)


def local_link_target(source: Path, raw_target: str) -> Path | None:
    target = raw_target.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1]
    if not target or target.startswith(("#", "http://", "https://", "mailto:")):
        return None
    target = unquote(target.split("#", 1)[0])
    return (source.parent / target).resolve()


def main() -> int:
    args = parse_args()
    errors: list[str] = []
    passes: list[str] = []

    for required in sorted(REQUIRED_FILES):
        if not (ROOT / required).is_file():
            errors.append(f"missing required file: {required}")
    if not errors:
        passes.append("required repository files")

    try:
        frontmatter = parse_frontmatter((ROOT / "SKILL.md").read_text(encoding="utf-8"))
        if frontmatter.get("name") != SKILL_NAME:
            errors.append("SKILL.md name does not match the repository directory")
        if len(frontmatter.get("description", "")) < 40:
            errors.append("SKILL.md description is missing or too short")
        if set(frontmatter) != {"name", "description"}:
            errors.append("SKILL.md frontmatter must contain only name and description")
        if not any(error.startswith("SKILL.md") for error in errors):
            passes.append("SKILL.md frontmatter")
    except (OSError, ValueError) as exc:
        errors.append(str(exc))

    metadata_path = ROOT / "agents" / "openai.yaml"
    if metadata_path.is_file():
        metadata = metadata_path.read_text(encoding="utf-8")
        if f"${SKILL_NAME}" not in metadata:
            errors.append("agents/openai.yaml default_prompt must mention the Skill explicitly")
        if not re.search(r'^\s*display_name:\s*["\']Resume Design Optimizer["\']\s*$', metadata, re.M):
            errors.append("agents/openai.yaml display_name must use the public English title")
        if not re.search(r'^\s*short_description:\s*["\'].{10,80}["\']\s*$', metadata, re.M):
            errors.append("agents/openai.yaml short_description must be a quoted 10-80 character string")
        if not any("agents/openai.yaml" in error for error in errors):
            passes.append("agents/openai.yaml metadata")

    for markdown in sorted(ROOT.rglob("*.md")):
        if any(part in {"node_modules", ".git"} for part in markdown.parts):
            continue
        for raw_target in markdown_links(markdown):
            target = local_link_target(markdown, raw_target)
            if target is not None and not target.exists():
                errors.append(
                    f"broken relative link in {relative(markdown)}: {raw_target}"
                )
    if not any("relative link" in error for error in errors):
        passes.append("Markdown relative links")

    manifest_path = ROOT / "assets" / "html-templates" / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = manifest.get("templates", [])
        ids = [entry.get("id") for entry in entries]
        if len(ids) != len(set(ids)):
            errors.append("template manifest contains duplicate IDs")
        if set(ids) != EXPECTED_TEMPLATES:
            errors.append("template manifest does not contain the expected five IDs")

        actual_html = {
            path.stem for path in (ROOT / "assets" / "html-templates").glob("*.html")
        }
        if actual_html != EXPECTED_TEMPLATES:
            errors.append("HTML template files do not match the manifest set")

        for entry in entries:
            template_id = entry.get("id", "")
            template_path = manifest_path.parent / entry.get("file", "")
            preview_path = manifest_path.parent / entry.get("preview", "")
            if not template_path.is_file():
                errors.append(f"missing template file for {template_id}")
                continue
            if not preview_path.is_file() or preview_path.stat().st_size == 0:
                errors.append(f"missing or empty preview for {template_id}")
            html = template_path.read_text(encoding="utf-8")
            lang_match = re.search(r'<html\s+lang="([^"]+)"', html, re.I)
            if not lang_match or lang_match.group(1) != entry.get("sample_locale"):
                errors.append(f"HTML lang does not match manifest for {template_id}")
            required_attributes = {
                "data-template-id": template_id,
                "data-fictional": "true",
                "data-page-size": entry.get("page_size"),
                "data-density": entry.get("density"),
                "data-photo": entry.get("photo"),
                "data-preview-locale": entry.get("sample_locale"),
            }
            if not all(
                entry.get(key)
                for key in (
                    "glyph_probe",
                    "photo_selector",
                    "photo_removal_grid_selector",
                )
            ):
                errors.append(f"{template_id}: manifest lacks a validation selector or glyph probe")
            for attribute, expected in required_attributes.items():
                if f'{attribute}="{expected}"' not in html:
                    errors.append(f"{template_id}: missing {attribute}={expected}")
            if not re.search(r"@page\s*{[^}]*size\s*:\s*A4", html, re.I | re.S):
                errors.append(f"{template_id}: missing A4 print rule")
            if not re.search(r"\.resume-page\s*{[^}]*width\s*:\s*210mm[^}]*height\s*:\s*297mm", html, re.I | re.S):
                errors.append(f"{template_id}: missing fixed A4 page geometry")
            if "Candidate Name" not in html or "University Name" not in html or "PHOTO" not in html:
                errors.append(f"{template_id}: required fictional placeholders are missing")
            if re.search(r"<(?:script|iframe)\b", html, re.I):
                errors.append(f"{template_id}: executable or embedded content is not allowed")
            if re.search(
                r"(?:src|href)\s*=\s*[\"'](?:https?:)?//|url\(\s*[\"']?https?://|@import",
                html,
                re.I,
            ):
                errors.append(f"{template_id}: remote resource is not allowed")
        if not any("template" in error.lower() or "HTML" in error for error in errors):
            passes.append("template manifest and HTML masters")
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        errors.append(f"template manifest error: {exc}")

    gallery = ROOT / "assets" / "html-template-gallery.html"
    if gallery.is_file():
        gallery_text = gallery.read_text(encoding="utf-8")
        gallery_links = set(re.findall(r'href="html-templates/([^"]+\.html)"', gallery_text))
        gallery_previews = set(
            re.findall(r'src="html-template-previews/([^"]+\.png)"', gallery_text)
        )
        if {f"{item}.html" for item in EXPECTED_TEMPLATES} != gallery_links:
            errors.append("gallery template links do not match the manifest")
        if {f"{item}.png" for item in EXPECTED_TEMPLATES} != gallery_previews:
            errors.append("gallery preview images do not match the manifest")
        if not any(error.startswith("gallery") for error in errors):
            passes.append("gallery links and previews")

    raster_images = {
        relative(path)
        for path in ROOT.rglob("*")
        if path.is_file()
        and path.suffix.lower() in RASTER_IMAGE_SUFFIXES
        and not any(part in {".git", "node_modules"} for part in path.parts)
    }
    unexpected_images = raster_images - EXPECTED_PREVIEW_IMAGES
    missing_images = EXPECTED_PREVIEW_IMAGES - raster_images
    if unexpected_images:
        errors.append(
            "unexpected raster image assets: " + ", ".join(sorted(unexpected_images))
        )
    if missing_images:
        errors.append(
            "missing expected preview image assets: " + ", ".join(sorted(missing_images))
        )
    for preview_name in sorted(EXPECTED_PREVIEW_IMAGES & raster_images):
        try:
            metadata_chunks = png_private_metadata_chunks(ROOT / preview_name)
        except (OSError, ValueError) as exc:
            errors.append(f"preview image validation {preview_name}: {exc}")
            continue
        if metadata_chunks:
            errors.append(
                f"preview image {preview_name} contains metadata chunks: "
                + ", ".join(sorted(metadata_chunks))
            )
    if not unexpected_images and not missing_images and not any(
        error.startswith("preview image") for error in errors
    ):
        passes.append("preview-image allowlist and metadata")

    workspace_names = {
        "00-source-jd.md",
        "01-requirements.md",
        "02-fit.md",
        "03-resume.md",
        "04-claim-map.csv",
        "05-claim-check.md",
        "06-interview.md",
        "07-form-fields.md",
        "08-evidence-upgrade.md",
    }
    zh_names = {
        path.name for path in (ROOT / "assets" / "application").iterdir() if path.is_file()
    }
    en_dir = ROOT / "assets" / "application" / "en"
    en_names = {path.name for path in en_dir.iterdir() if path.is_file()} if en_dir.is_dir() else set()
    if zh_names != workspace_names or en_names != workspace_names:
        errors.append("English and zh-CN application workspace assets are incomplete")
    else:
        passes.append("localized application workspace assets")

    career_workspace_names = {
        "backup-index.csv",
        "backups-readme.md",
        "change-log.md",
        "claim-risk-register.csv",
        "deliverables-readme.md",
        "disclosure-rules.md",
        "drafts-readme.md",
        "facts-readme.md",
        "material-index.csv",
        "pending-questions.md",
        "privacy.gitignore",
        "private-contact.md",
        "project-state.md",
        "qa-readme.md",
        "targets-readme.md",
        "workspace.md",
        "workspace-profile.md",
    }
    workspace_asset_root = ROOT / "assets" / "career-workspace"
    localized_workspace_assets = {
        locale: {
            path.name
            for path in (workspace_asset_root / locale).iterdir()
            if path.is_file()
        }
        for locale in ("en", "zh-CN")
        if (workspace_asset_root / locale).is_dir()
    }
    if (
        localized_workspace_assets.get("en") != career_workspace_names
        or localized_workspace_assets.get("zh-CN") != career_workspace_names
    ):
        errors.append("English and zh-CN career workspace assets are incomplete")
    else:
        passes.append("localized career workspace assets")

    for script in sorted((ROOT / "scripts").glob("*.py")):
        try:
            compile(script.read_text(encoding="utf-8"), str(script), "exec")
        except (OSError, SyntaxError) as exc:
            errors.append(f"Python syntax error in {relative(script)}: {exc}")
    if not any("Python syntax" in error for error in errors):
        passes.append("Python syntax")

    _, privacy_findings = scan_paths([ROOT])
    for finding in privacy_findings:
        errors.append(
            f"privacy scan {relative(finding.path)}:{finding.line}: {finding.rule}"
        )
    if not privacy_findings:
        passes.append("sensitive-data scan")

    if args.release:
        release_sources = [
            ROOT / "README.md",
            ROOT / "README.zh-CN.md",
            ROOT / "CHANGELOG.md",
        ]
        unresolved_owner = any(
            "<owner>" in path.read_text(encoding="utf-8") for path in release_sources
        )
        if unresolved_owner:
            errors.append("release metadata still contains the <owner> placeholder")
        if "- Unreleased" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"):
            errors.append("release changelog still has an Unreleased date")
        if not unresolved_owner and not any("release changelog" in error for error in errors):
            passes.append("release metadata")

    for message in passes:
        print(f"PASS {message}")
    for message in errors:
        print(f"ERROR {message}")
    if errors:
        print(f"RESULT FAIL ({len(errors)} error(s))")
        return 1
    print(f"RESULT PASS ({len(passes)} check groups)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
