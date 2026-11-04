"""Configuration-sensitive stages with content-verified artifact reuse."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from .config import Settings
from .io_utils import asset_dir, read_json, sha256_file, utc_now_iso, write_json
from .quality import fingerprint


def settings_hash(settings: Settings, provider: str | None = None, *, phase: str = "all") -> str:
    # Credentials must never be persisted, even inside reports or revision payloads.
    values = {k: str(v) if isinstance(v, Path) else v for k, v in asdict(settings).items() if k != "llm_api_key"}
    values["selected_provider"] = provider or settings.llm_provider
    if phase == "analysis":
        values = {k: v for k, v in values.items() if not k.startswith("code_") and k not in {"vault_path", "pdf_backend", "mineru_backend"}}
    return fingerprint(values)


def resource_hash(kinds: tuple[str, ...]) -> str:
    paths = []
    for kind in kinds:
        if kind == "runtime":
            paths.extend(Path(__file__).parent.glob("*.py"))
        elif kind.endswith(".py"):
            paths.append(Path(__file__).parent / kind)
        else:
            paths.extend(p for p in asset_dir(kind).rglob("*") if p.is_file())
    return fingerprint([(p.as_posix(), sha256_file(p)) for p in sorted(paths)])


def pipeline_signature(input_path: Path, settings: Settings, **options: Any) -> str:
    return fingerprint({"input": sha256_file(input_path), "settings": settings_hash(settings, options.get("provider")),
                        "options": {k: str(v) if isinstance(v, Path) else v for k, v in options.items()},
                        "resources": resource_hash(("schemas", "references", "templates", "runtime")), "version": "0.3.0"})


def artifacts_valid(artifacts: dict[str, str]) -> bool:
    return bool(artifacts) and all(Path(p).is_file() and sha256_file(Path(p)) == digest for p, digest in artifacts.items())


class Checkpoints:
    def __init__(self, path: Path, *, resume: bool = True):
        self.path, self.resume = path, resume
        try:
            self.state = read_json(path) if path.exists() else {"stages": {}}
        except (OSError, ValueError):
            self.state = {"stages": {}}
        self.reused: list[str] = []

    def run(self, name: str, signature: str, action: Callable[[], Any], files: Callable[[], list[Path]]) -> Any:
        previous = self.state["stages"].get(name, {})
        if self.resume and previous.get("status") == "complete" and previous.get("signature") == signature and artifacts_valid(previous.get("artifacts", {})):
            self.reused.append(name)
            return previous["result"]
        record = {"signature": signature, "status": "running", "started_at": utc_now_iso()}
        self.state["stages"][name] = record
        write_json(self.path, self.state)
        try:
            result = action()
            record.update(status="complete", result=result,
                          artifacts={str(p.resolve()): sha256_file(p) for p in files() if p.is_file()})
        except Exception as exc:
            record.update(status="failed", error_type=type(exc).__name__, error=str(exc))
            write_json(self.path, self.state)
            raise
        record["finished_at"] = utc_now_iso()
        write_json(self.path, self.state)
        return result
