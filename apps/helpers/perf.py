"""Opt-in structured performance logging for production and benchmarks."""

from __future__ import annotations

import json
import logging
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

_LOGGER = logging.getLogger("pyclim.performance")
_RERUN_START: ContextVar[float | None] = ContextVar("pyclim_rerun_start", default=None)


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


def finish_rerun(**fields: object) -> None:
    started = _RERUN_START.get()
    if started is not None:
        emit("rerun_total", (time.perf_counter() - started) * 1000, **fields)
        _RERUN_START.set(None)

