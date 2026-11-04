#!/usr/bin/env python3
"""Create a non-destructive HTML resume copy from a bundled master."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


LANG_PATTERN = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
PHOTO_ELEMENTS = {
    "classic-professional": re.compile(
        r'<figure class="photo"[^>]*>.*?</figure>', re.DOTALL
    ),
    "academic-minimal": re.compile(
        r'<figure class="photo"[^>]*>.*?</figure>', re.DOTALL
    ),
    "signal-tech": re.compile(r'<div class="photo-slot">.*?</div>', re.DOTALL),
    "quiet-rail": re.compile(r'<div class="photo-slot">.*?</div>', re.DOTALL),
    "civic-slate": re.compile(r'<div class="photo-slot">.*?</div>', re.DOTALL),
}
PHOTO_REMOVAL_CSS = {
    "classic-professional": "header { grid-template-columns:1fr auto; }",
    "academic-minimal": "header { grid-template-columns:1fr; }",
    "signal-tech": "header { grid-template-columns:minmax(0,1fr) auto; }",
    "quiet-rail": ".header-row { grid-template-columns:minmax(0,1fr) auto; }",
    "civic-slate": ".top { grid-template-columns:minmax(0,1fr) auto; }",
}


def load_manifest(root: Path) -> dict[str, dict[str, object]]:
    path = root / "assets" / "html-templates" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {entry["id"]: entry for entry in data["templates"]}


def parse_args(template_ids: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Copy a bundled HTML master without changing the source asset."
    )
    parser.add_argument("--template", required=True, choices=template_ids)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--locale",
        default="en",
        help="BCP 47-style document language, for example en, en-US, or zh-CN",
    )
    parser.add_argument(
        "--photo",
        choices=("keep", "remove"),
        default="keep",
        help="Keep the fictional placeholder for later replacement, or remove and rebalance it",
    )
    return parser.parse_args()


def derive_html(source: str, template_id: str, locale: str, photo: str) -> str:
    rendered, replacements = re.subn(
        r'<html\s+lang="[^"]*">', f'<html lang="{locale}">', source, count=1
    )
    if replacements != 1:
        raise ValueError("template does not contain exactly one HTML language attribute")

    rendered = rendered.replace(
        "data-preview-locale=", "data-source-preview-locale=", 1
    )
    if photo == "remove":
        pattern = PHOTO_ELEMENTS[template_id]
        rendered, photo_count = pattern.subn("", rendered, count=1)
        if photo_count != 1:
            raise ValueError("template photo placeholder could not be removed safely")
        rendered = rendered.replace('data-photo="optional"', 'data-photo="removed"', 1)
        rendered = rendered.replace(
            "</style>",
            f"  /* Derived output: photo removed and header rebalanced. */\n"
            f"  {PHOTO_REMOVAL_CSS[template_id]}\n</style>",
            1,
        )

    marker = (
        f"<!-- Derived from {template_id}; locale={locale}; photo={photo}. "
        "Replace all fictional placeholders before delivery. -->\n"
    )
    return rendered.replace("<!doctype html>\n", f"<!doctype html>\n{marker}", 1)


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    try:
        manifest = load_manifest(root)
        args = parse_args(sorted(manifest))
        if not LANG_PATTERN.fullmatch(args.locale):
            raise ValueError("--locale must resemble a BCP 47 language tag")

        output = args.output.expanduser().resolve()
        if output.suffix.lower() != ".html":
            raise ValueError("--output must end in .html")
        if output.exists():
            print(f"error: output already exists; refusing to overwrite: {output}", file=sys.stderr)
            return 1

        entry = manifest[args.template]
        source_path = root / "assets" / "html-templates" / str(entry["file"])
        rendered = derive_html(
            source_path.read_text(encoding="utf-8"),
            args.template,
            args.locale,
            args.photo,
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
