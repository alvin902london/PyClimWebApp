"""Shared bounded disk cache and per-key single-flight locking."""

from __future__ import annotations

import importlib.util
import os
import tempfile
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from threading import Lock
from weakref import WeakValueDictionary

_KEY_LOCKS: WeakValueDictionary[str, Lock] = WeakValueDictionary()
_KEY_LOCKS_GUARD = Lock()


def cache_directory() -> Path:
    configured = os.getenv("PYCLIM_CACHE_DIR")
    path = Path(configured) if configured else Path(tempfile.gettempdir()) / "pyclim-cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


@lru_cache(maxsize=8)
def _open_cache(path: str, size_mb: int):
    from diskcache import Cache

    return Cache(path, size_limit=size_mb * 1024 * 1024)


def disk_cache():
    """Return the one configured cache provider, or ``None`` without diskcache."""
    if importlib.util.find_spec("diskcache") is None:
        return None
    size_mb = max(16, int(os.getenv("PYCLIM_DISK_CACHE_MB", "256")))
    return _open_cache(str(cache_directory()), size_mb)


@contextmanager
def keyed_singleflight(key: str):
    """Serialize identical work within a process while allowing distinct keys."""
    with _KEY_LOCKS_GUARD:
        lock = _KEY_LOCKS.setdefault(key, Lock())
    with lock:
        yield
