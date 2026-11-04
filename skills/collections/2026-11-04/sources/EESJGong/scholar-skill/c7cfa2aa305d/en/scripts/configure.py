#!/usr/bin/env python3
"""
ScholarSkill setup script.
Detects the Obsidian vault path, checks dependency skills, creates the folder
layout, and generates the config file.

Modes:
- auto
- semi
- manual
"""

import argparse
import sys
import yaml
from pathlib import Path
from typing import Dict, List, Optional


class Colors:
    HEADER = "\033[95m"
    OKCYAN = "\033[96m"
    OKGREEN = "\033[92m"
    WARNING = "\033[93m"
    FAIL = "\033[91m"
    ENDC = "\033[0m"
    BOLD = "\033[1m"


def print_header(text: str):
    print(f"\n{Colors.HEADER}{Colors.BOLD}{'=' * 60}{Colors.ENDC}")
    print(f"{Colors.HEADER}{Colors.BOLD}{text.center(60)}{Colors.ENDC}")
    print(f"{Colors.HEADER}{Colors.BOLD}{'=' * 60}{Colors.ENDC}\n")


def print_success(text: str):
    print(f"{Colors.OKGREEN}OK {text}{Colors.ENDC}")


def print_warning(text: str):
    print(f"{Colors.WARNING}WARN {text}{Colors.ENDC}")


def print_error(text: str):
    print(f"{Colors.FAIL}ERROR {text}{Colors.ENDC}")


def print_info(text: str):
    print(f"{Colors.OKCYAN}INFO {text}{Colors.ENDC}")


SKILL_ROOT = Path(__file__).resolve().parents[1]
LANGUAGE_CODE = "en"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Configure the ScholarSkill Obsidian workflow")
    parser.add_argument("mode", nargs="?", default="auto", choices=["auto", "semi", "manual"])
    parser.add_argument("--vault-path", dest="vault_path", help="Explicitly set the target Obsidian vault path")
    return parser.parse_args()


def detect_obsidian_vault() -> Optional[str]:
    print_info("Detecting Obsidian vault...")

    common_paths = [
        Path.home() / "ObsidianVault",
        Path.home() / "Documents" / "ObsidianVault",
        Path.home() / "obsidian-vault",
        Path.home() / "knowledge-base",
        Path.home() / "second-brain",
    ]

    for path in common_paths:
        if path.exists() and (path / ".obsidian").exists():
            print_success(f"Found Obsidian vault: {path}")
            return str(path)

    print_info("Searching common directories...")
    search_dirs = [
        Path.home() / "Documents",
        Path.home(),
        Path("/Volumes"),
    ]

    for search_dir in search_dirs:
        if search_dir.exists():
            try:
                for item in search_dir.rglob(".obsidian"):
                    vault_path = item.parent
                    if vault_path != search_dir:
                        print_success(f"Found Obsidian vault: {vault_path}")
                        return str(vault_path)
            except PermissionError:
                continue

    print_warning("No Obsidian vault detected automatically")
    return None


def check_dependencies() -> Dict[str, bool]:
    print_info("Checking dependency skills...")

    dependencies = {
        "arxiv-watcher": False,
        "academic-research-hub": False,
        "obsidian-direct": False,
        "obsidian-cli": False,
        "tavily": False,
        "pdf": False,
        "durable-task-runner": False,
    }

    skills_dir = Path.home() / ".openclaw" / "workspace-scholar" / "skills"
    if not skills_dir.exists():
        skills_dir = Path.home() / ".openclaw" / "workspace" / "skills"

    if not skills_dir.exists():
        print_error(f"Skills directory not found: {skills_dir}")
        return dependencies

    for dep in dependencies:
        dep_path = skills_dir / dep
        if dep_path.exists():
            if dep == "durable-task-runner":
                print_success(f"{dep} installed (durable orchestration)")
            elif dep == "obsidian-cli":
                print_success(f"{dep} installed (Obsidian CLI utilities)")
            else:
                print_success(f"{dep} installed")
            dependencies[dep] = True
        else:
            if dep == "durable-task-runner":
                print_warning(f"{dep} missing (recommended for L3 and batch tasks)")
            elif dep == "obsidian-cli":
                print_warning(f"{dep} missing (Obsidian CLI utilities)")
            else:
                print_warning(f"{dep} missing")

    return dependencies


def create_obsidian_structure(vault_path: str) -> bool:
    print_info("Creating Obsidian folder structure...")

    vault = Path(vault_path)
    directories = [
        vault / "0-Inbox",
        vault / "1-Papers" / "By-Topic",
        vault / "1-Papers" / "By-Year",
        vault / "1-Papers" / "To-Process",
        vault / "2-Knowledge" / "Concepts",
        vault / "2-Knowledge" / "Insights",
        vault / "2-Knowledge" / "Methods",
        vault / "2-Knowledge" / "Questions",
        vault / "2-Knowledge" / "People",
        vault / "3-MOCs",
        vault / "4-Applications",
        vault / "4-Surveys",
        vault / "4-Outputs" / "Reflections",
        vault / "4-Outputs" / "Reflections" / "L1",
        vault / "4-Outputs" / "Reflections" / "L2",
        vault / "4-Outputs" / "Reflections" / "L3",
        vault / "4-Outputs" / "Confirmation-Records",
        vault / "4-Outputs" / "Drafts",
        vault / "4-Outputs" / "Literature-Reviews",
        vault / "9-Templates",
        vault / "memory" / "semantic",
        vault / "memory" / "episodic",
        vault / "memory" / "inbox",
    ]

    try:
        for directory in directories:
            if not directory.exists():
                directory.mkdir(parents=True, exist_ok=True)
                print_success(f"Created: {directory.relative_to(vault)}")
            else:
                print_info(f"Exists: {directory.relative_to(vault)}")
        print_success("Obsidian folder structure complete")
        return True
    except Exception as e:
        print_error(f"Failed to create directories: {e}")
        return False


def sync_templates_to_vault(vault_path: str) -> bool:
    print_info("Syncing packaged templates into the vault...")

    source_dir = SKILL_ROOT / "templates"
    target_dir = Path(vault_path) / "9-Templates" / LANGUAGE_CODE
    target_dir.mkdir(parents=True, exist_ok=True)

    try:
        for template_file in source_dir.glob("*.md"):
            target_path = target_dir / template_file.name
            target_path.write_text(template_file.read_text(encoding="utf-8"), encoding="utf-8")
            print_success(f"Synced: 9-Templates/{LANGUAGE_CODE}/{template_file.name}")
        return True
    except Exception as e:
        print_error(f"Failed to sync templates: {e}")
        return False


def generate_config(vault_path: str) -> str:
    print_info("Generating config file...")

    config = {
        "obsidian": {
            "vault_path": vault_path,
            "inbox_folder": "0-Inbox",
            "paper_notes_folder": "1-Papers",
            "paper_by_topic_folder": "1-Papers/By-Topic",
            "paper_by_year_folder": "1-Papers/By-Year",
            "paper_queue_folder": "1-Papers/To-Process",
            "knowledge_folder": "2-Knowledge",
            "concepts_folder": "2-Knowledge/Concepts",
            "insights_folder": "2-Knowledge/Insights",
            "methods_folder": "2-Knowledge/Methods",
            "questions_folder": "2-Knowledge/Questions",
            "people_folder": "2-Knowledge/People",
            "moc_folder": "3-MOCs",
            "applications_folder": "4-Applications",
            "surveys_folder": "4-Surveys",
            "outputs_folder": "4-Outputs",
            "reflections_folder": "4-Outputs/Reflections",
            "confirmation_records_folder": "4-Outputs/Confirmation-Records",
            "templates_folder": f"9-Templates/{LANGUAGE_CODE}",
            "memory": {
                "semantic_folder": "memory/semantic",
                "episodic_folder": "memory/episodic",
                "procedural_file": "memory/procedural.md",
                "inbox_folder": "memory/inbox",
            },
        },
        "reading": {
            "default_level": "L2",
            "enable_memory_extraction": True,
            "enable_knowledge_consolidation": True,
            "memory_counts": {
                "l2_semantic": "3-5",
                "l2_episodic": "1-2",
                "l2_procedural": "1",
                "l3_semantic": "5-8",
                "l3_episodic": "2-3",
                "l3_procedural": "2-3",
            },
            "priority": {
                "p0_keywords": ["CAD Generation", "Physical AI", "World Model"],
                "p1_keywords": ["LLM Agent", "Reasoning", "3D Generation"],
                "p2_keywords": ["Other topics"],
            },
        },
        "notification": {
            "feishu_enabled": False,
            "feishu_user_id": "",
            "push_on": {
                "l1_complete": False,
                "l2_complete": True,
                "l3_complete": True,
                "l3_milestone": True,
            },
        },
        "consolidation": {
            "schedule": "weekly",
            "auto_merge": True,
            "conflict_resolution": "manual",
            "output_report": True,
            "report_day": "Sunday",
        },
        "templates": {
            "paper_note_l1": "",
            "paper_note_l2": "",
            "paper_note_l3": "",
            "reflection_l1": f"9-Templates/{LANGUAGE_CODE}/Template-Reflection-L1.md",
            "reflection_l2": f"9-Templates/{LANGUAGE_CODE}/Template-Reflection-L2.md",
            "reflection_l3": f"9-Templates/{LANGUAGE_CODE}/Template-Reflection-L3.md",
            "confirmation_request": f"9-Templates/{LANGUAGE_CODE}/Template-Confirmation-Request.md",
            "concept": f"9-Templates/{LANGUAGE_CODE}/Template-Concept.md",
            "insight": f"9-Templates/{LANGUAGE_CODE}/Template-Insight.md",
            "method": f"9-Templates/{LANGUAGE_CODE}/Template-Method.md",
            "question": f"9-Templates/{LANGUAGE_CODE}/Template-Question.md",
            "person": f"9-Templates/{LANGUAGE_CODE}/Template-Person.md",
            "moc": f"9-Templates/{LANGUAGE_CODE}/Template-MOC.md",
            "semantic_memory": "",
            "episodic_memory": "",
            "procedural_memory": "",
        },
        "reflection": {
            "enable_reflection": True,
            "l1_after_each_paper": True,
            "l2_schedule": "weekly",
            "l2_report_day": "Sunday",
            "l3_schedule": "monthly",
            "l3_requires_confirmation": True,
        },
        "confirmation": {
            "enable_human_confirmation": True,
            "high_priority_timeout_hours": 48,
            "trigger_on_new_moc": True,
            "trigger_on_core_paper": True,
            "trigger_on_many_new_concepts": True,
            "trigger_on_cognitive_conflict": True,
            "trigger_on_direction_shift": True,
        },
        "logging": {
            "level": "info",
            "file": "~/.openclaw/workspace/logs/scholar.log",
            "verbose": False,
        },
        "advanced": {
            "batch_size": 3,
            "max_reading_time": 180,
            "api_retry_count": 3,
            "use_cache": True,
            "cache_dir": "~/.openclaw/workspace/cache/scholar",
        },
    }

    config_dir = Path.home() / ".openclaw" / "workspace-scholar" / "config"
    if not config_dir.exists():
        config_dir = Path.home() / ".openclaw" / "workspace" / "config"
    config_dir.mkdir(parents=True, exist_ok=True)

    config_file = config_dir / "scholar.yml"
    with open(config_file, "w", encoding="utf-8") as f:
        yaml.dump(config, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

    print_success(f"Config written: {config_file}")
    print_info("Preferred path is ~/.openclaw/workspace-scholar/config/ when available")
    return str(config_file)


def install_dependencies(missing_deps: List[str], mode: str = "auto"):
    if not missing_deps:
        print_success("All dependency skills are installed")
        return

    print_header(f"{len(missing_deps)} dependency skills still required")

    for dep in missing_deps:
        print_info(f"Dependency: {dep}")
        if mode == "auto":
            print_warning(f"Run: clawhub install {dep}")
        elif mode == "semi":
            response = input(f"Already installed {dep}? (y/n): ").strip().lower()
            if response == "y":
                print_success(f"{dep} confirmed")
            else:
                print_warning(f"Install first: clawhub install {dep}")
                input("Press Enter after installation...")
        else:
            print_info(f"Install later: clawhub install {dep}")


def main():
    print_header("ScholarSkill Setup Wizard")

    args = parse_args()
    mode = args.mode

    print_info(f"Mode: {mode}")

    vault_path = args.vault_path
    if vault_path:
        print_info(f"Using explicitly provided Obsidian vault: {vault_path}")
    else:
        vault_path = detect_obsidian_vault()
    if not vault_path:
        if mode == "auto":
            print_error("Auto mode requires an existing Obsidian vault")
            print_info("Use semi/manual mode or pass --vault-path to target a specific vault")
            sys.exit(1)
        vault_path = input("Enter Obsidian vault path: ").strip()

    if not Path(vault_path).exists():
        print_error(f"Path does not exist: {vault_path}")
        response = input("Create this directory? (y/n): ").strip().lower()
        if response == "y":
            Path(vault_path).mkdir(parents=True, exist_ok=True)
            print_success(f"Created: {vault_path}")
        else:
            print_error("Setup aborted")
            sys.exit(1)

    should_create = mode == "auto" or (mode == "semi" and input("\nCreate Obsidian folder structure? (y/n): ").strip().lower() == "y")
    if should_create:
        create_obsidian_structure(vault_path)
        sync_templates_to_vault(vault_path)

    dependencies = check_dependencies()
    missing_deps = [dep for dep, installed in dependencies.items() if not installed]

    if missing_deps:
        install_dependencies(missing_deps, mode)

    config_file = generate_config(vault_path)

    print_header("Setup Complete")
    print_success(f"Config file: {config_file}")
    print_success(f"Obsidian vault: {vault_path}")
    if should_create:
        print_success(f"Templates synced into 9-Templates/{LANGUAGE_CODE}/")

    if missing_deps:
        print_warning(f"{len(missing_deps)} dependency skills are still missing:")
        for dep in missing_deps:
            print(f"  - {dep}")
        print_info("Install commands:")
        for dep in missing_deps:
            print(f"  clawhub install {dep}")

    print_info("Next steps:")
    print("  1. Install missing dependency skills if needed")
    print(f"  2. Review the generated config: {config_file}")
    print(f"  3. Review 9-Templates/{LANGUAGE_CODE}/ and 0-Inbox/ in the vault")
    print("  4. Start using ScholarSkill")


if __name__ == "__main__":
    main()
