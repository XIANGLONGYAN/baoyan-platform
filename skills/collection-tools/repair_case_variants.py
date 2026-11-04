"""Keep source case variants separately and preserve original ZIP member paths."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import unicodedata
import zipfile

import collect


def original_bytes(record, source_path):
    if record.get("source_type") == "marketplace-package":
        with zipfile.ZipFile(collect.ROOT / record["source_archive"]) as package:
            return package.read(source_path)
    return collect.raw(record["repository"], record["source_commit"], source_path)

records = {}
groups = defaultdict(list)
for file in (collect.OUT / "records").glob("*.json"):
    r = json.loads(file.read_text())
    if not r.get("path") or r["status"] not in ("collected", "partial"):
        continue
    records[file] = r
    unit = r.get("source_root") or r["path"][:-len(r["source_path"])]
    r["source_root"] = unit
    primary_key = unicodedata.normalize("NFD", unit + r["source_path"]).casefold()
    groups[primary_key].append((file, None, unit + r["source_path"]))
    for index, resource in enumerate(r.get("resource_files", [])):
        original_local = unit + resource["source_path"]
        key = unicodedata.normalize("NFD", original_local).casefold()
        groups[key].append((file, index, original_local))

collisions = [items for items in groups.values() if len({entry[2] for entry in items}) > 1]
archives = defaultdict(dict)
changed = set()
for entries in collisions:
    for record_file, index, original_local in entries:
        r = records[record_file]
        resource = r if index is None else r["resource_files"][index]
        source_path = resource["source_path"]
        data = original_bytes(r, source_path)
        assert hashlib.sha256(data).hexdigest() == resource["sha256"]
        if resource.get("source_git_blob_sha"):
            collect.verify_blob(data, resource["source_git_blob_sha"])
        package = collect.sha((r["repository"] + "@" + r["source_commit"]).encode())[:20]
        folder = collect.OUT / "case-variants" / package
        target = folder / collect.sha(source_path.encode())[:20] / Path(source_path).name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        archive = folder / "case-sensitive-paths.zip"
        original_package = r.get("source_archive") if r.get("source_type") == "marketplace-package" else None
        resource.update(path=str(target.relative_to(collect.ROOT)), source_archive=str(archive.relative_to(collect.ROOT)),
                        archive_member=resource["source_path"], storage_note="case-preserving supplement; original source bytes unchanged")
        if index is None and original_package:
            r["source_archive"] = original_package
            r["case_variant_archive"] = str(archive.relative_to(collect.ROOT))
        archives[archive][resource["source_path"]] = data
        primary = original_bytes(r, r["source_path"])
        assert hashlib.sha256(primary).hexdigest() == r["sha256"]
        archives[archive][r["source_path"]] = primary
        if r.get("source_license_path"):
            archives[archive][r["source_license_path"]] = original_bytes(r, r["source_license_path"])
        changed.add(record_file)

for archive, items in archives.items():
    temp = archive.with_suffix(".zip.tmp")
    with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(items.items()):
            collect.safe_path(name)
            z.writestr(name, data)
    temp.replace(archive)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        for name, data in items.items():
            assert z.read(name) == data
for file in changed:
    records[file]["source_layout_note"] = "Case-colliding references have separate physical paths and a ZIP supplement retaining original names."
    collect.write_json(file, records[file])
result = {"case_collision_groups": len(collisions), "records_updated": len(changed), "zip_supplements": len(archives),
          "all_variant_bytes_verified": True, "source_skill_text_modified": False, "source_records_deleted": 0}
collect.write_json(collect.OUT / "case-variant-repair.json", result)
collect.report(result)
