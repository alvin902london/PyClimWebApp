"""Bounded, concurrency-safe chart artifact cache and Streamlit delivery."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Callable

import streamlit as st

from .models import ChartArtifact
from .perf import timed

RENDERER_VERSION = "2"


def cache_directory() -> Path:
    configured = os.getenv("PYCLIM_CACHE_DIR")
    path = Path(configured) if configured else Path(tempfile.gettempdir()) / "pyclim-cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache():
    try:
        from diskcache import Cache
    except ImportError:  # Keep local development usable before dependencies are installed.
        return None
    size_mb = max(16, int(os.getenv("PYCLIM_DISK_CACHE_MB", "512")))
    return Cache(str(cache_directory()), size_limit=size_mb * 1024 * 1024)


def artifact_key(analysis: str, station_id: str, parameters: object) -> str:
    material = repr((RENDERER_VERSION, analysis, station_id, parameters)).encode()
    return "chart:" + hashlib.sha256(material).hexdigest()


def get_or_render(key: str, renderer: Callable[[], ChartArtifact]) -> ChartArtifact:
    cache = _cache()
    if cache is not None:
        cached = cache.get(key)
        if isinstance(cached, ChartArtifact):
            return cached
    with timed("chart_render", cache_key=key):
        artifact = renderer()
    if cache is not None:
        cache.set(key, artifact)
    return artifact


def display_artifact(artifact: ChartArtifact) -> None:
    """Use one byte payload for both display and download, without unsafe HTML."""
    st.image(artifact.image_bytes, width=artifact.display_width)
    st.download_button(
        "Download figure",
        data=artifact.image_bytes,
        file_name=artifact.filename,
        mime=artifact.mime_type,
        on_click="ignore",
    )
