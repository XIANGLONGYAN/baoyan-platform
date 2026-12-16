"""Verify a specific active release via the existing operator CLI. Never activate a release."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.request

# Older releases already contain the eight independent checks. They do not
# understand --scope, so the recovery action also offers the modules-only suite.
MODULES = ("materials", "mentor_discovery", "interview", "applications",
           "notices", "reading", "mentor_outreach", "resume_review")
CHECKS = {
    "profile": "check_profile_intake.py --scope profile",
    **{name: f"check_{name}.py" for name in MODULES},
    "model": "check_profile_intake.py --scope model",
    "legacy-mentor": "check_profile_intake.py --scope legacy-mentor",
}
SUITES = {"all": tuple(CHECKS), "core": ("profile", *MODULES), "modules": MODULES,
          **{name: (name,) for name in CHECKS}}


def active(revision):
    try:
        with urllib.request.urlopen("https://yanluai.cn/health", timeout=12) as response:
            data = json.load(response)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("health unavailable") from exc
    if not isinstance(data, dict) or data.get("status") != "ok":
        raise RuntimeError("health unavailable")
    return data.get("revision") == revision


def run_remote(profile, instance, revision, check):
    # Use the selected installation, even if the symlink changes while the CLI connects.
    release = f"/srv/yanluai/releases/{revision}"
    command = (
        f'set -eu; cd "{release}"; '
        'test "$(readlink -f /srv/yanluai/current)" = "$PWD"; '
        f'backend/.venv/bin/python -B scripts/{CHECKS[check]}; '
        'test "$(readlink -f /srv/yanluai/current)" = "$PWD"'
    )
    timeout = 300 if check == "legacy-mentor" else 180
    args = ["workbench", "-P", profile, "-r", "cn-hongkong", "-o", "json", "exec",
            "-i", instance, "--timeout", str(timeout), "-c", command]
    # Keep raw operator output out of the job summary.
    try:
        return subprocess.run(args, timeout=timeout + 30, check=False).returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def verify(revision, suite, run, health=active):
    if not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("Expected the full release SHA")
    results = {name: "skipped" for name in SUITES[suite]}
    for name in results:
        try:
            if not health(revision):
                results[name] = "version mismatch"
                break
            print(f"::group::Verify {name}", flush=True)
            try:
                passed = run(revision, name)
            finally:
                print("::endgroup::", flush=True)
            if not health(revision):
                results[name] = "version changed"
                break
            results[name] = "passed" if passed else "failed"
        except (OSError, ValueError):
            results[name] = "health unavailable"
            break
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--suite", choices=SUITES, required=True)
    parser.add_argument("--profile", choices=("ci", "ops"), required=True)
    args = parser.parse_args()
    instance = os.environ.get("YANLUAI_INSTANCE_ID", "").strip()
    if not instance:
        parser.error("Missing instance")
    results = verify(args.revision, args.suite,
                     lambda rev, name: run_remote(args.profile, instance, rev, name))
    report = [f"## Release checks · {args.revision}", "", "| Check | Result |", "|---|---|"]
    report.extend(f"| {name} | {state} |" for name, state in results.items())
    print("\n".join(report))
    if dest := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(dest).open("a", encoding="utf8") as stream:
            print("\n".join(report), file=stream)
    return 0 if all(result == "passed" for result in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
