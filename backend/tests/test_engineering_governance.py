"""Offline release failure drills and PR policy tests. Never contact the deployed site."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checks = load(ROOT / "scripts/release_checks.py")
policy = load(ROOT / "tools/governance/review_policy.py")
SHA = "7" * 40


def test_core_uses_the_current_mentor_flow_and_every_script_exists():
    assert set(checks.SUITES["core"]) == {"profile", "materials", "mentor_discovery", "interview", "applications",
                                          "notices", "reading", "mentor_outreach", "resume_review"}
    for command in checks.CHECKS.values():
        assert (ROOT / "scripts" / command.split()[0]).is_file()
    assert checks.CHECKS["profile"].endswith("--scope profile")
    assert set(checks.SUITES["all"]) == {*checks.SUITES["core"], "model", "legacy-mentor"}


@pytest.mark.parametrize("failure", ["profile", "model", "legacy-mentor", "materials"])
def test_failed_check_does_not_hide_independent_results(failure):
    seen = []

    def run(revision, name):
        assert revision == SHA
        seen.append(name)
        return name != failure

    result = checks.verify(SHA, "all", run, lambda rev: rev == SHA)
    assert seen == list(checks.CHECKS)
    assert result[failure] == "failed"
    assert list(result.values()).count("passed") == len(result) - 1


def test_revision_change_and_lost_health_stop_remaining_writes():
    run = lambda *_: True
    for bad in ["", "main", "A" * 40, "abcdef1", SHA + "\n"]:
        with pytest.raises(ValueError):
            checks.verify(bad, "modules", run, lambda _: True)
    assert checks.verify(SHA, "profile", run, lambda _: False)["profile"] == "version mismatch"
    health = iter([True, False])
    result = checks.verify(SHA, "modules", run, lambda _: next(health))
    assert result["materials"] == "version changed"
    assert set(list(result.values())[1:]) == {"skipped"}

    def offline(_):
        raise OSError

    assert checks.verify(SHA, "model", run, offline)["model"] == "health unavailable"


def test_health_failure_is_reported_as_unavailable_and_instance_is_optional(monkeypatch):
    def unavailable(_):
        raise OSError("offline")

    assert checks.verify(SHA, "profile", lambda *_: True, unavailable)["profile"] == "health unavailable"
    monkeypatch.delenv("YANLUAI_INSTANCE_ID", raising=False)
    monkeypatch.setattr(checks.sys, "argv", ["release", "--revision", SHA, "--suite", "profile", "--profile", "ops"])
    with pytest.raises(SystemExit):
        checks.main()


def test_nonzero_exit_and_summary_when_a_check_fails(monkeypatch, tmp_path):
    summary = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("YANLUAI_INSTANCE_ID", "example")
    monkeypatch.setattr(checks.sys, "argv", ["check", "--revision", SHA, "--suite", "modules", "--profile", "ops"])
    monkeypatch.setattr(checks, "verify", lambda *_: {"materials": "failed", "applications": "passed"})
    assert checks.main() == 1
    assert SHA in summary.read_text() and "applications | passed" in summary.read_text()


def test_remote_command_pins_installation_and_does_not_reinstall(monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(checks.subprocess, "run", run)
    assert checks.run_remote("ops", "example", SHA, "profile")
    script = calls[0][-1]
    assert f"/releases/{SHA}" in script and script.count("readlink -f") == 2
    assert "check_profile_intake.py --scope profile" in script and "install" not in script


def change(path, **kwargs):
    return {"filename": path, "changes": 10, "status": "modified", "patch": "@@ example", **kwargs}


def test_only_explicit_low_risk_files_can_qualify():
    style = change("frontend/src/app/landing/cover.css")
    note = change("docs/frontend-review/test/README.md")
    assert policy.risk([style], 1)[0] == policy.risk([note], 1)[0] == "low"
    for f in [change("backend/src/baoyan/accounts/mail.py"), change("frontend/src/app/App.tsx"),
              change(".github/workflows/deploy.yml"), change("AGENTS.md"), change("docs/roadmap.md"),
              change("docs/reports/../../scripts/x.md"), {**style, "status":"renamed"},
              {**style, "changes":201}, {**style, "patch":None}]:
        assert policy.risk([f], 1)[0] == "manual"
    for files, count in [([], 0), ([style], 2), ([style, note], 2), ([style, style], 2)]:
        assert policy.risk(files, count)[0] == "manual"


def test_review_is_required_even_for_low_risk_changes():
    pr = dict(state="open", draft=False, base={"ref":"main"}, head={"repo":{"full_name":policy.REPO}},
              changed_files=1, rebaseable=True)
    verdict = dict(decision="approve", review_complete=True, needs_runtime_validation=False, findings=[])
    files = [change("docs/reports/test.md")]
    assert policy.automatic(pr, files, verdict)
    for k, v in dict(state="closed", draft=True, base={"ref":"other"}, head={"repo":None},
                     changed_files=2, rebaseable=None).items():
        assert not policy.automatic({**pr,k:v}, files, verdict)
    for k, v in dict(decision="blocked", review_complete=False, needs_runtime_validation=True, findings=[1]).items():
        assert not policy.automatic(pr, files, {**verdict,k:v})


def test_frontend_suite_discovers_tests_and_preserves_release_gate():
    workflow = (ROOT / ".github/workflows/deploy.yml").read_text()
    package = json.loads((ROOT / "frontend/package.json").read_text())
    assert "tests/*.test.ts" in package["scripts"]["test:unit"]
    assert "npm run test:unit" in workflow
    assert "needs: [web, backend, search, workspace, materials, practice]" in workflow
    assert "name: Check backend and frontend" in workflow and "needs: verify" in workflow
    assert "scripts/release_checks.py" in workflow and "--suite all" in workflow
