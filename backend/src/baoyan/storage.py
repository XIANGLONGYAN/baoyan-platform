"""Small process and service shared lock for private artifact snapshots."""
from contextlib import contextmanager
import os
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows uses the single-process fallback.
    fcntl = None


@contextmanager
def artifact_lock(root):
    root = Path(root)
    lock_path = root.parent / '.storage.lock'
    if lock_path.is_symlink():
        raise ValueError('存储锁不能是符号链接')
    lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if fcntl is not None:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        if fcntl is not None:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)
