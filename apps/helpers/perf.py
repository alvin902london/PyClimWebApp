"""Opt-in structured performance logging for production and benchmarks."""

from __future__ import annotations

import gc
import json
import logging
import os
import resource
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_LOGGER = logging.getLogger("pyclim.performance")
_RERUN_START: ContextVar[float | None] = ContextVar("pyclim_rerun_start", default=None)
_METRICS_LOCK = threading.Lock()
_LAST_METRICS_AT = 0.0
_RERUN_COUNT = 0


def enabled() -> bool:
    return os.getenv("PYCLIM_PERF_LOG", "0") == "1"


def emit(stage: str, elapsed_ms: float, **fields: object) -> None:
    if enabled():
        _LOGGER.info(json.dumps({"event": "pyclim_perf", "stage": stage,
                                 "elapsed_ms": round(elapsed_ms, 3), **fields},
                                sort_keys=True))


@contextmanager
def timed(stage: str, **fields: object) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    finally:
        emit(stage, (time.perf_counter() - started) * 1000, **fields)


def start_rerun() -> None:
    _RERUN_START.set(time.perf_counter())


def _process_metrics() -> None:
    """Emit production memory/cache gauges at most once every 30 seconds."""
    global _LAST_METRICS_AT
    if not enabled():
        return
    now = time.monotonic()
    with _METRICS_LOCK:
        if now - _LAST_METRICS_AT < 30:
            return
        _LAST_METRICS_AT = now
    rss_bytes = None
    try:
        import psutil
        rss_bytes = psutil.Process().memory_info().rss
    except (ImportError, OSError):
        pass
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports KiB and macOS reports bytes.
    peak_bytes = int(peak if os.uname().sysname == "Darwin" else peak * 1024)
    cache_path = os.getenv("PYCLIM_CACHE_DIR") or str(
        os.path.join(tempfile.gettempdir(), "pyclim-cache")
    )
    cache_bytes = 0
    cache_count = None
    try:
        for root, _directories, files in os.walk(cache_path):
            for name in files:
                try:
                    cache_bytes += os.path.getsize(os.path.join(root, name))
                except OSError:
                    pass
    except OSError:
        pass
    try:
        from diskcache import Cache
        cache = Cache(cache_path)
        cache_count = len(cache)
        cache.close()
    except (ImportError, OSError):
        pass
    emit("process_metrics", 0, rss_bytes=rss_bytes, peak_rss_bytes=peak_bytes,
         disk_cache_bytes=cache_bytes, disk_cache_count=cache_count)


def finish_rerun(**fields: object) -> None:
    global _RERUN_COUNT
    started = _RERUN_START.get()
    if started is not None:
        emit("rerun_total", (time.perf_counter() - started) * 1000, **fields)
        _RERUN_START.set(None)
    _RERUN_COUNT += 1
    if _RERUN_COUNT % 10 == 0:
        gc.collect()
        if os.uname().sysname == "Linux":
            try:
                import ctypes
                ctypes.CDLL("libc.so.6").malloc_trim(0)
            except (AttributeError, OSError):
                pass
    _process_metrics()
