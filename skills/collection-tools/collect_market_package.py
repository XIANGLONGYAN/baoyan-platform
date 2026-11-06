"""Archive an already downloaded public Skill ZIP as data, never as executable code.

Keep the provider package and member hashes separate from Git source provenance.
The descriptor must cite explicit source permission; an accessible download alone
does not establish permission to redistribute it.
"""
import argparse
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import stat
import zipfile

import collect

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("descriptor", type=collect.Path)
args = parser.parse_args()
source = json.loads(args.descriptor.read_text())
assert source["license"] in collect.OPEN_LICENSES | {"MIT-0"}
assert source.get("license_evidence_url")
data = (collect.ROOT / source["archive_cache"]).read_bytes()
digest = collect.sha(data)
archive = zipfile.ZipFile(io.BytesIO(data))
members = {}
for info in archive.infolist():
    if info.is_dir():
        continue
    collect.safe_path(info.filename)
    assert not stat.S_ISLNK(info.external_attr >> 16), "Source symlink needs explicit resolution"
    assert info.file_size <= 8 * 1024 * 1024, "Large member needs explicit handling"
    assert info.filename not in members, "Ambiguous repeated ZIP member"
    members[info.filename] = archive.read(info)
assert sum(map(len, members.values())) <= 64 * 1024 * 1024
provider = {r["path"]: r for r in source.get("provider_files", [])}
metadata_differences = []
for path, item in provider.items():
    assert path in members, path
    if collect.sha(members[path]) != item["sha256"] or len(members[path]) != item["size"]:
        assert path == "_meta.json", path
        package_version = json.loads(members[path]).get("version")
        assert str(package_version) == source["version"], "Package metadata version does not match request"
        metadata_differences.append({"path": path, "listed_sha256": item["sha256"],
                                     "archive_sha256": collect.sha(members[path]),
                                     "listed_bytes": item["size"], "archive_bytes": len(members[path]),
                                     "reason": "provider_file_manifest_metadata_mismatch"})
skills = [p for p in members if PurePosixPath(p).name.lower() == "skill.md"]
assert skills, "Package does not contain an existing SKILL.md"
if "_meta.json" in members:
    package_meta = json.loads(members["_meta.json"])
    if package_meta.get("version") is not None:
        assert str(package_meta["version"]) == source["version"], "Package version differs from requested published version"
if source["license_evidence"] == "source-package-license-or-frontmatter":
    evidence = collect.urllib.parse.parse_qs(collect.urllib.parse.urlsplit(source["license_evidence_url"]).query)["path"][0]
    scope = PurePosixPath(evidence).parent
    assert all(p == "_meta.json" or PurePosixPath(p).is_relative_to(scope) for p in members), "License evidence does not cover whole package"
    for path in skills:
        declaration = collect.frontmatter(members[path].decode("utf-8-sig")).get("license", "")
        assert not re.search("proprietary|all rights reserved", declaration, re.I), "Conflicting per-Skill license"
    if PurePosixPath(evidence).name.lower() == "skill.md":
        assert len(skills) == 1, "Single-Skill declaration cannot cover a multi-Skill package"
version = source["version"] + "@sha256:" + digest
collect.safe_path(source["repository"])
assert len(collect.safe_path(source["version"]).parts) == 1
unit = collect.OUT / "sources" / source["repository"] / (source["version"] + "-" + digest[:12])
unit.mkdir(parents=True, exist_ok=True)
package = unit / "ORIGINAL-PACKAGE.zip"
package.write_bytes(data)
for path, content in members.items():
    target = unit.joinpath(*collect.safe_path(path).parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
for path in skills:
    fm = collect.frontmatter(members[path].decode("utf-8-sig"))
    record = {
        "id": source["repository"] + "@" + version + ":" + path,
        "repository": source["repository"], "source_type": "marketplace-package",
        "source_path": path, "source_commit": version, "source_version": source["version"],
        "source_url": source["source_url"], "download_url": source["download_url"],
        "publisher": source["publisher"], "retrieved_at": collect.now(),
        "name": fm.get("name") or source["name"], "description": fm.get("description", ""),
        "candidate_categories": collect.classify(path, fm.get("name", "") + " " + fm.get("description", "")),
        "relevance_review": "preliminary_task_mapping", "status": "partial" if metadata_differences else "collected",
        "license": source["license"], "license_evidence": source["license_evidence"],
        "license_evidence_url": source["license_evidence_url"],
        "license_metadata_page_sha256": source.get("license_metadata_page_sha256"),
        "license_reference_url": "https://spdx.org/licenses/" + source["license"] + ".html",
        "path": str((unit / path).relative_to(collect.ROOT)),
        "source_root": str(unit.relative_to(collect.ROOT)) + "/",
        "source_archive": str(package.relative_to(collect.ROOT)),
        "source_archive_member": path, "source_package_sha256": digest,
        "sha256": collect.sha(members[path]), "provider_sha256": provider.get(path, {}).get("sha256"),
        "resource_files": [{"source_path": p, "sha256": collect.sha(b), "bytes": len(b),
                            "provider_sha256": provider.get(p, {}).get("sha256") if not any(d["path"] == p for d in metadata_differences) else None,
                            "provider_listed_sha256": provider.get(p, {}).get("sha256")}
                           for p, b in members.items() if p not in skills],
        "missing_resources": metadata_differences, "provider_metadata_discrepancies": metadata_differences,
        "discovery_origins": source["discovery_origins"],
        "automatic_execution": False, "execution_review": source.get("execution_review", "not-executed"),
        "integrity_basis": "Original public ZIP plus published member SHA256; not a Git commit",
    }
    key = source["repository"] + "@" + version + "/" + path
    collect.write_json(collect.OUT / "records" / (collect.sha(key.encode()) + ".json"), record)
collect.report({"source": source["repository"], "version": source["version"],
                "skills": len(skills), "resources": len(members) - len(skills),
                "published_member_hashes_verified": len(provider) - len(metadata_differences),
                "metadata_hash_discrepancies": metadata_differences, "automatic_execution": False})
