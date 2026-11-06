"""Archive an existing openly declared HTTP SKILL.md as an honest byte snapshot."""
import argparse
import json
from pathlib import PurePosixPath
import urllib.parse

import collect

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("url")
parser.add_argument("cache", type=collect.Path)
args = parser.parse_args()
body = args.cache.read_bytes()
fm = collect.frontmatter(body.decode("utf-8-sig"))
identity = collect.normalize_declared_license(fm.get("license"))
assert identity, "An explicit recognized source license is required"
url = urllib.parse.urlsplit(args.url)
assert url.scheme == "https" and PurePosixPath(url.path).name.lower() == "skill.md"
assert fm.get("name") and fm.get("description")
digest = collect.sha(body)
repo = url.netloc + "/" + str(PurePosixPath(url.path).parent).strip("/")
version = "response-sha256:" + digest
target = collect.OUT / "sources" / repo / digest[:12] / "SKILL.md"
target.parent.mkdir(parents=True, exist_ok=True)
target.write_bytes(body)
record = {"id": repo + "@" + version + ":SKILL.md", "repository": repo,
          "source_type": "https-snapshot", "source_commit": version, "source_path": "SKILL.md",
          "source_url": args.url, "retrieved_at": collect.now(), "sha256": digest,
          "version_basis": "SHA256 of captured HTTPS response; no Git revision or publisher release asserted",
          "name": fm["name"], "description": fm["description"], "license": identity,
          "declared_skill_license": fm["license"], "normalized_skill_license": identity,
          "license_evidence": "skill-frontmatter", "license_reference_url": "https://spdx.org/licenses/" + identity + ".html",
          "path": str(target.relative_to(collect.ROOT)), "status": "collected",
          "candidate_categories": collect.classify("SKILL.md", fm["name"] + " " + fm["description"]),
          "resource_files": [], "missing_resources": [], "automatic_execution": False,
          "discovery_origins": ["external-market-primary-resolution"],
          "source_claims_verified": False,
          "resource_review": "Standalone captured file; no local references/scripts/assets links present in this version"}
key = collect.sha((repo + "@" + version + "/SKILL.md").encode())
collect.write_json(collect.OUT / "records" / (key + ".json"), record)
collect.report({"archived": record["name"], "source_type": record["source_type"], "license": identity, "sha256": digest})
