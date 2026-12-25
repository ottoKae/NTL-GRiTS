"""An exclusive local writer per target. Keep the lock file across restarts."""

from contextlib import contextmanager

from filelock import FileLock, Timeout


@contextmanager
def writer_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(path, timeout=0):
            yield
    except Timeout as exc:
        raise ValueError(f"writer already active: {path.name}") from exc
