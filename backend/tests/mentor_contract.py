"""Run mentor matching's own Node profile intake on what it would receive for a stored profile.

server.mjs passes Gateway.profile(owner, revision) to acquireProfile(), which validates with
site/profile-contract.mjs. This helper runs exactly that function with the real Node runtime.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AGENT = ROOT / "backend/src/baoyan/modules/mentor_matching/node/server/agents/data-acquisition.mjs"
CATALOG = ROOT / "frontend/src/modules/profile-intake/original/field-catalog.js"
SCRIPT = """
const { acquireProfile } = await import(process.argv[1]);
let input = '';
for await (const chunk of process.stdin) input += chunk;
const body = JSON.parse(input);
try {
  const result = acquireProfile(body.profile, { submission_id: body.submission_id, profile_revision: body.profile_revision, at: body.profile_created_at });
  console.log(JSON.stringify({ accepted: true, status: result.status }));
} catch (error) {
  console.log(JSON.stringify({ accepted: false, status: error.status ?? null, message: error.message }));
}
"""


def node():
    binary = shutil.which("node")
    if binary is None:
        if os.environ.get("CI"):
            raise AssertionError("Node is required to check the mentor matching profile contract in CI.")
        pytest.skip("Node is not installed")
    return binary


def mentor_intake(body: dict) -> dict:
    """body: the dict Gateway.profile() returns. Result: accepted, plus status or the 400 message."""
    out = subprocess.run([node(), "--input-type=module", "-e", SCRIPT, AGENT.as_uri()], input=json.dumps(body, ensure_ascii=False),
                         capture_output=True, text=True, encoding="utf-8", timeout=60, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def disciplines() -> list[dict]:
    """The questionnaire's discipline catalog, the only source of target_discipline ids."""
    source = CATALOG.read_text(encoding="utf-8")
    return [{k: row[k] for k in ("id", "group", "name")} for row in json.loads(source[source.index("["):source.rindex("]") + 1])]
