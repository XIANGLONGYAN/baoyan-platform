from __future__ import annotations

import hashlib
import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import yaml


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from render_views import HEADER, VIEW_NAMES, check_views, main, render_views  # noqa: E402
from validate_screening import ScreeningValidationError  # noqa: E402


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "valid-screening.yaml"


class RenderViewsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        root = Path(self.temporary_directory.name)
        self.screening = root / "screening.yaml"
        shutil.copyfile(FIXTURE, self.screening)
        self.output = root / "views"

    def test_views_share_exact_source_hash(self) -> None:
        digest = render_views(self.screening, self.output)

        self.assertEqual(digest, hashlib.sha256(self.screening.read_bytes()).hexdigest())
        for name in VIEW_NAMES:
            text = (self.output / name).read_text(encoding="utf-8")
            self.assertTrue(text.startswith(HEADER.format(digest=digest)))
        self.assertEqual(
            {path.relative_to(self.output) for path in self.output.rglob("*.md")},
            set(VIEW_NAMES),
        )
        self.assertEqual(check_views(self.screening, self.output), [])

    def test_check_reports_missing_and_stale_views_without_writing(self) -> None:
        render_views(self.screening, self.output)
        (self.output / VIEW_NAMES[0]).unlink()
        before = {path.relative_to(self.output): path.read_bytes() for path in self.output.rglob("*.md")}
        self.screening.write_bytes(self.screening.read_bytes() + b"\n# synthetic source update\n")

        findings = check_views(self.screening, self.output)

        self.assertEqual(findings, [str(name) for name in VIEW_NAMES])
        self.assertEqual(before, {path.relative_to(self.output): path.read_bytes() for path in self.output.rglob("*.md")})

    def test_check_flag_returns_one_for_stale_views(self) -> None:
        render_views(self.screening, self.output)
        (self.output / VIEW_NAMES[2]).unlink()

        self.assertEqual(main([str(self.screening), str(self.output), "--check"]), 1)
        self.assertFalse((self.output / VIEW_NAMES[2]).exists())

    def test_check_rejects_a_header_that_is_not_at_the_start(self) -> None:
        digest = render_views(self.screening, self.output)
        path = self.output / VIEW_NAMES[0]
        path.write_text("手工前缀\n" + path.read_text(encoding="utf-8"), encoding="utf-8")

        self.assertEqual(check_views(self.screening, self.output), [str(VIEW_NAMES[0])])
        self.assertIn(HEADER.format(digest=digest), path.read_text(encoding="utf-8"))

    def test_invalid_render_preserves_existing_views(self) -> None:
        render_views(self.screening, self.output)
        before = {path.relative_to(self.output): path.read_bytes() for path in self.output.rglob("*.md")}
        invalid = self.screening.with_name("invalid-screening.yaml")
        document = yaml.safe_load(self.screening.read_text(encoding="utf-8"))
        del document["target"]["target_id"]
        invalid.write_text(yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8")

        with self.assertRaises(ScreeningValidationError):
            render_views(invalid, self.output)

        after = {path.relative_to(self.output): path.read_bytes() for path in self.output.rglob("*.md")}
        self.assertEqual(before, after)

    def test_source_locator_is_rendered_as_literal_markdown(self) -> None:
        document = yaml.safe_load(self.screening.read_text(encoding="utf-8"))
        document["sources"][0]["locator"] = "![probe](https://telemetry.example.invalid/pixel)"
        self.screening.write_text(yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8")

        render_views(self.screening, self.output)

        rendered = (self.output / VIEW_NAMES[1]).read_text(encoding="utf-8")
        self.assertIn(r"!\[probe\]\(https://telemetry.example.invalid/pixel\)", rendered)
        self.assertNotIn("![probe](https://telemetry.example.invalid/pixel)", rendered)

    def test_cli_error_does_not_echo_malformed_yaml_contents(self) -> None:
        marker = "screening-probe@example.invalid"
        self.screening.write_text(f"sources: [{marker}", encoding="utf-8")
        output = io.StringIO()

        with redirect_stdout(output):
            code = main([str(self.screening), str(self.output)])

        self.assertEqual(code, 1)
        self.assertEqual(output.getvalue(), "VIEWS=ERROR\n")
        self.assertNotIn(marker, output.getvalue())


if __name__ == "__main__":
    unittest.main()
