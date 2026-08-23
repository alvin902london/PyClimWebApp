"""Bounded, concurrency-safe chart artifact cache and Streamlit delivery."""

from __future__ import annotations

import hashlib
from collections.abc import Callable

import streamlit as st

from .cache import disk_cache, keyed_singleflight
from .models import ChartArtifact
from .perf import emit, timed

RENDERER_VERSION = "6-300dpi-original-ui"
_cache = disk_cache


def artifact_key(analysis: str, station_id: str, parameters: object) -> str:
    material = repr((RENDERER_VERSION, analysis, station_id, parameters)).encode()
    return "chart:" + hashlib.sha256(material).hexdigest()


def get_or_render(key: str, renderer: Callable[[], ChartArtifact]) -> ChartArtifact:
    cache = _cache()
    if cache is not None:
        cached = cache.get(key)
        if isinstance(cached, ChartArtifact):
            return cached
        with keyed_singleflight(key):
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
        "Download figure JPG",
        # Streamlit 1.61 evaluates callable download data only on click, so the
        # media payload is not prepared or transferred during ordinary reruns.
        data=lambda: artifact.image_bytes,
        file_name=artifact.filename,
        mime=artifact.mime_type,
        on_click="ignore",
    )
