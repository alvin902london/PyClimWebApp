"""Thread-safe Matplotlib primitives for the Streamlit application."""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from io import BytesIO
from threading import RLock
from typing import Any, TypeVar

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

_MATPLOTLIB_LOCK = RLock()
_F = TypeVar("_F", bound=Callable[..., Any])


def serialized_matplotlib(func: _F) -> _F:
    """Serialize figure creation, mutation, and rendering across sessions."""

    @wraps(func)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        with _MATPLOTLIB_LOCK:
            return func(*args, **kwargs)

    return wrapped  # type: ignore[return-value]


def subplots(
    nrows: int = 1,
    ncols: int = 1,
    *,
    figsize: tuple[float, float] | None = None,
    tight_layout: bool = False,
    subplot_kw: dict[str, Any] | None = None,
):
    """Create an Agg-backed figure without pyplot's global registry."""

    with _MATPLOTLIB_LOCK:
        figure = Figure(figsize=figsize, tight_layout=tight_layout)
        FigureCanvasAgg(figure)
        axes = figure.subplots(nrows=nrows, ncols=ncols, subplot_kw=subplot_kw)
    return figure, axes


def render_lock() -> RLock:
    """Expose the shared lock to the image serializer and stress tests."""

    return _MATPLOTLIB_LOCK


def figure_to_bytes(figure: Figure, image_format: str = "jpg", dpi: int = 150) -> bytes:
    """Serialize a figure while participating in the shared render transaction."""

    try:
        with _MATPLOTLIB_LOCK, BytesIO() as buffer:
            options = {"quality": 82, "optimize": True, "progressive": True} if image_format in {"jpg", "jpeg"} else {"optimize": True}
            figure.savefig(buffer, format=image_format, dpi=dpi, pil_kwargs=options)
            return buffer.getvalue()
    finally:
        # Figure objects are not registered with pyplot, but clearing them is
        # still important: axes can retain several full-year arrays.
        with _MATPLOTLIB_LOCK:
            figure.clear()
