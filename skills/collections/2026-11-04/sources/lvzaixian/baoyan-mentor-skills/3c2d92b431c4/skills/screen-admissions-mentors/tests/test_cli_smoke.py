from __future__ import annotations

import json
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
FIXTURES = ROOT / "tests" / "fixtures"
SCREENING = FIXTURES / "valid-screening.yaml"
AUDIT = FIXTURES / "valid-channel-audit.yaml"
CHANNELS = FIXTURES / "custom-channels.yaml"


class CliSmokeTests(unittest.TestCase):
    def run_command(self, *arguments: Path | str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, *map(str, arguments)], text=True, capture_output=True, check=False
        )

    def test_behavior_baseline_has_at_least_sixty_tests(self) -> None:
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern="test_*.py")
        self.assertGreaterEqual(suite.countTestCases(), 60)

    def test_synthetic_cli_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            commands = (
                (SCRIPTS / "validate_screening.py", SCREENING, "--json"),
                (
                    SCRIPTS / "validate_channel_audit.py",
                    AUDIT,
                    "--screening",
                    SCREENING,
                    "--channel-config",
                    CHANNELS,
                    "--json",
                ),
                (SCRIPTS / "render_views.py", SCREENING, root / "views"),
                (
                    SCRIPTS / "build_blind_packet.py",
                    SCREENING,
                    root / "packet",
                    "--channel-config",
                    CHANNELS,
                ),
            )
            results = [self.run_command(*command) for command in commands]
            self.assertEqual([result.returncode for result in results], [0, 0, 0, 0], results)
            self.assertEqual(json.loads(results[0].stdout)["status"], "PASS")
            self.assertEqual(json.loads(results[1].stdout)["research_completeness"], "PARTIAL")
            pass1 = (root / "packet/pass1-input.json").read_text(encoding="utf-8")
            self.assertNotIn("合成导师甲", pass1)
            self.assertEqual(stat.S_IMODE((root / "packet/identity-map.json").stat().st_mode), 0o600)

    def test_failed_cli_rebuild_preserves_previous_packet(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packet = root / "packet"
            initial = self.run_command(
                SCRIPTS / "build_blind_packet.py", SCREENING, packet, "--channel-config", CHANNELS
            )
            self.assertEqual(initial.returncode, 0, initial.stderr)
            before = {path.name: path.read_bytes() for path in packet.iterdir()}
            invalid = root / "invalid.yaml"
            document = yaml.safe_load(SCREENING.read_text(encoding="utf-8"))
            document["claims"][0].pop("blind_tags")
            invalid.write_text(yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8")
            failed = self.run_command(
                SCRIPTS / "build_blind_packet.py",
                invalid,
                packet,
                "--channel-config",
                CHANNELS,
                "--replace",
            )
            self.assertEqual(failed.returncode, 1)
            self.assertEqual(before, {path.name: path.read_bytes() for path in packet.iterdir()})
            self.assertFalse(list(root.glob(".blind-stage-*")))
            self.assertFalse(list(root.glob(".packet.backup-*")))


if __name__ == "__main__":
    unittest.main()
