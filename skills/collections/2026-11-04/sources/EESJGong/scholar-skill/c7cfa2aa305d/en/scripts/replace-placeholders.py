#!/usr/bin/env python3
"""
Placeholder replacement utility.
Use this before publishing if repository placeholder values still remain.

Usage:
python scripts/replace-placeholders.py
"""

from pathlib import Path
from typing import Dict

PLACEHOLDERS: Dict[str, str] = {
    "YOUR_USERNAME": "shengjie",
    "your.email@example.com": "your.real.email@gmail.com",
    "YOUR_NAMESPACE": "shengjie",
}


def replace_placeholders_in_file(file_path: Path, dry_run: bool = False) -> bool:
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        replacements_made = 0

        for placeholder, replacement in PLACEHOLDERS.items():
            if placeholder in content:
                count = content.count(placeholder)
                content = content.replace(placeholder, replacement)
                replacements_made += count
                if dry_run:
                    print(f"  Would replace {count}: {placeholder} -> {replacement}")

        if replacements_made > 0 and not dry_run:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"OK {file_path.relative_to(Path.cwd())} - replaced {replacements_made} occurrences")
            return True

        return False
    except Exception as e:
        print(f"ERROR {file_path}: {e}")
        return False


def main():
    print("=" * 60)
    print("        ScholarSkill Placeholder Replacement Tool")
    print("=" * 60)
    print()

    script_dir = Path(__file__).parent
    root_dir = script_dir.parent

    print(f"Working directory: {root_dir}")
    print()

    print("Current placeholder mapping:")
    for placeholder, replacement in PLACEHOLDERS.items():
        print(f"  {placeholder} -> {replacement}")
    print()

    response = input("Continue? (y/n): ").strip().lower()
    if response != "y":
        print("Cancelled")
        return

    files_to_process = []
    for ext in ["*.md", "*.yml", "*.py"]:
        files_to_process.extend(root_dir.glob(f"**/{ext}"))

    exclude_dirs = {"__pycache__", ".git", "node_modules", ".openclaw"}
    files_to_process = [
        f for f in files_to_process if not any(exclude in str(f) for exclude in exclude_dirs)
    ]

    print(f"Found {len(files_to_process)} files")
    print()
    print("Dry run:")
    print()

    files_with_placeholders = []
    for file_path in files_to_process:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            if any(ph in content for ph in PLACEHOLDERS):
                files_with_placeholders.append(file_path)
                replace_placeholders_in_file(file_path, dry_run=True)
        except Exception:
            continue

    print()
    print(f"{len(files_with_placeholders)} files contain placeholders")
    print()

    if files_with_placeholders:
        response = input("Apply replacements? (y/n): ").strip().lower()
        if response == "y":
            print()
            for file_path in files_with_placeholders:
                replace_placeholders_in_file(file_path, dry_run=False)
            print()
            print("=" * 60)
            print("Replacement complete")
            print("=" * 60)
        else:
            print("Cancelled")
    else:
        print("No placeholders found")


if __name__ == "__main__":
    main()
