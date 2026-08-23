"""Bounded, concurrency-safe chart artifact cache and Streamlit delivery."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import tempfile
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from threading import Lock
from weakref import WeakValueDictionary

import streamlit as st

from .models import ChartArtifact
from .perf import emit, timed

RENDERER_VERSION = "4"
_ARTIFACT_LOCKS: WeakValueDictionary[str, Lock] = WeakValueDictionary()
_ARTIFACT_LOCKS_GUARD = Lock()


def cache_directory() -> Path:
    configured = os.getenv("PYCLIM_CACHE_DIR")
    path = Path(configured) if configured else Path(tempfile.gettempdir()) / "pyclim-cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache():
    if importlib.util.find_spec("diskcache") is None:
        # Keep local development usable before dependencies are installed.
        return None
    size_mb = max(16, int(os.getenv("PYCLIM_DISK_CACHE_MB", "256")))
    return _open_cache(str(cache_directory()), size_mb)


@lru_cache(maxsize=8)
def _open_cache(path: str, size_mb: int):
    from diskcache import Cache
    return Cache(path, size_limit=size_mb * 1024 * 1024)


def artifact_key(analysis: str, station_id: str, parameters: object) -> str:
    material = repr((RENDERER_VERSION, analysis, station_id, parameters)).encode()
    return "chart:" + hashlib.sha256(material).hexdigest()


def get_or_render(key: str, renderer: Callable[[], ChartArtifact]) -> ChartArtifact:
    cache = _cache()
    if cache is not None:
        cached = cache.get(key)
        if isinstance(cached, ChartArtifact):
            return cached
        with _ARTIFACT_LOCKS_GUARD:
            key_lock = _ARTIFACT_LOCKS.setdefault(key, Lock())
        # Keep the expensive Matplotlib transaction single-flight across sessions.
        with key_lock:
            cached = cache.get(key)
            if isinstance(cached, ChartArtifact):
                return cached
            with timed("chart_render", cache_key=key):
                artifact = renderer()
            cache.set(key, artifact)
            emit("chart_artifact", 0, chart_bytes=len(artifact.image_bytes))
            return artifact
    with timed("chart_render", cache_key=key):
        artifact = renderer()
    emit("chart_artifact", 0, chart_bytes=len(artifact.image_bytes))
    return artifact


def display_artifact(artifact: ChartArtifact) -> None:
    """Use one byte payload for both display and download, without unsafe HTML."""
    st.image(artifact.image_bytes, width=artifact.display_width)
    st.download_button(
        "Download figure",
        # Streamlit 1.61 evaluates callable download data only on click, so the
        # media payload is not prepared or transferred during ordinary reruns.
        data=lambda: artifact.image_bytes,
        file_name=artifact.filename,
        mime=artifact.mime_type,
        on_click="ignore",
    )
