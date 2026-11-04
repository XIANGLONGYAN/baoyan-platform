from __future__ import annotations

import shutil

from _bootstrap import PROJECT_ROOT

root = PROJECT_ROOT
package_assets = root / "modeling_mastery" / "assets"

for name in ["schemas", "templates", "references", "benchmarks"]:
    destination = package_assets / name
    shutil.copytree(root / name, destination, dirs_exist_ok=True)

skills_destination = package_assets / "skills"
skills_destination.mkdir(parents=True, exist_ok=True)

orchestrator = skills_destination / "modeling-mastery"
orchestrator.mkdir(parents=True, exist_ok=True)
shutil.copy2(root / "SKILL.md", orchestrator / "SKILL.md")
orchestrator_references = orchestrator / "references"
orchestrator_references.mkdir(parents=True, exist_ok=True)
for reference in (root / "references").glob("*.md"):
    shutil.copy2(reference, orchestrator_references / reference.name)
for child in sorted((root / "skills").iterdir()):
    if child.is_dir() and (child / "SKILL.md").exists():
        shutil.copytree(child, skills_destination / child.name, dirs_exist_ok=True)

print(package_assets)
