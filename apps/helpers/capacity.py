"""Capacity controls for CPU-heavy analyses."""

from contextlib import contextmanager
from os import cpu_count, getenv
from threading import BoundedSemaphore


class AnalysisCapacityError(RuntimeError):
    """Raised when the server is already processing its safe workload."""


def _configured_slots() -> int:
    default = min(2, max(1, (cpu_count() or 2) - 1))
    try:
        return max(1, int(getenv("PYCLIM_MAX_HEAVY_ANALYSES", str(default))))
    except (TypeError, ValueError):
        return default


_HEAVY_ANALYSIS_SLOTS = BoundedSemaphore(_configured_slots())


@contextmanager
def heavy_analysis_slot(timeout: float = 30.0):
    acquired = _HEAVY_ANALYSIS_SLOTS.acquire(timeout=timeout)
    if not acquired:
        raise AnalysisCapacityError(
            "The server is busy with other analyses. Please try again shortly."
        )
    try:
        yield
    finally:
        _HEAVY_ANALYSIS_SLOTS.release()
