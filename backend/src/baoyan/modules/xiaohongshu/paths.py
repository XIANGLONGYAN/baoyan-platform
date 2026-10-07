"""Locate checkout data without coupling it to this module's directory depth."""

from pathlib import Path


def project_root() -> Path:
    for directory in Path(__file__).resolve().parents:
        if (directory / "backend/pyproject.toml").is_file() and (directory / "scripts/check_scaffold.py").is_file():
            return directory
    # An installed wheel has no checkout. Use the operator's working directory;
    # deployments should explicitly set XHS_APP_DATA_DIR and XHS_RUNTIME_DIR.
    return Path.cwd().resolve()


PROJECT_ROOT = project_root()
