"""Local single-operator configuration. Secrets never appear in repr or API output."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import secrets

from baoyan.paths import PROJECT_ROOT


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    api_key: str = field(repr=False)
    owner_id: str = "internal"
    collection_enabled: bool = True

    @property
    def database(self) -> Path:
        return self.data_dir / "tasks.sqlite3"

    @property
    def queue_database(self) -> Path:
        return self.data_dir / "queue.sqlite3"

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = Path(os.environ.get("XHS_APP_DATA_DIR", str(PROJECT_ROOT / "var/xhs-app"))).expanduser().absolute()
        if data_dir.is_symlink():
            raise ValueError("任务数据目录不能是符号链接。")
        data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        # This directory is explicitly dedicated to private runtime data.
        data_dir.chmod(0o700)
        token = os.environ.get("XHS_API_KEY", "").strip()
        if not token:
            token_file = data_dir / "api_token"
            if token_file.is_symlink():
                raise ValueError("API令牌文件不能是符号链接。")
            try:
                descriptor = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                token = token_file.read_text().strip()
                token_file.chmod(0o600)
            else:
                token = secrets.token_urlsafe(36)
                with os.fdopen(descriptor, "w") as handle:
                    if os.name != "nt":
                        os.fchmod(handle.fileno(), 0o600)
                    handle.write(token + "\n")
        if not token.isascii() or not 32 <= len(token) <= 512 or any(c.isspace() for c in token):
            raise ValueError("XHS_API_KEY需为32至512个无空白ASCII字符；请在本地配置。")
        enabled = os.environ.get("XHS_COLLECTION_ENABLED", "1")
        if enabled not in {"0", "1"}:
            raise ValueError("XHS_COLLECTION_ENABLED 必须为 0 或 1。")
        return cls(data_dir=data_dir, api_key=token, collection_enabled=enabled == "1")
