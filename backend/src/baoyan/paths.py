"""Locate checkout data without coupling it to this module's directory depth."""

from pathlib import Path


def project_root() -> Path:
    for directory in Path(__file__).resolve().parents:
        backend = directory / "backend"
        # Locate the actual Python project, not optional tooling or Git metadata.
        if (backend / "pyproject.toml").is_file() and (backend / "src/baoyan/__init__.py").is_file():
            return directory
    # An installed wheel has no checkout. Use the operator's working directory;
    # deployments should set ACCOUNT_DATA_DIR, XHS_APP_DATA_DIR and XHS_RUNTIME_DIR.
    return Path.cwd().resolve()


PROJECT_ROOT = project_root()
