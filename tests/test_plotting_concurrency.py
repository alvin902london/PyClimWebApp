from __future__ import annotations

import hashlib
import io
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from PIL import Image

from apps.helpers.plotting import figure_to_bytes, serialized_matplotlib, subplots


def test_render_transactions_are_serialized_and_isolated():
    counter_lock = Lock()
    active = 0
    maximum_active = 0

    @serialized_matplotlib
    def render(token: int):
        nonlocal active, maximum_active
        with counter_lock:
            active += 1
            maximum_active = max(maximum_active, active)
        try:
            time.sleep(0.002)
            figure, axis = subplots(figsize=(3, 2), tight_layout=True)
            axis.plot([0, 1, 2], [token, token + 1, token])
            axis.set_title(f"session-{token}")
            payload = figure_to_bytes(figure, "png", dpi=80)
            return token, payload
        finally:
            with counter_lock:
                active -= 1

    with ThreadPoolExecutor(max_workers=8) as executor:
        rendered = list(executor.map(render, range(64)))

    assert maximum_active == 1
    assert len({hashlib.sha256(payload).digest() for _, payload in rendered}) == 64
    for _, payload in rendered:
        with Image.open(io.BytesIO(payload)) as image:
            assert image.format == "PNG"
            assert image.size == (240, 160)


def test_default_figure_output_is_300_dpi_jpeg():
    figure, axis = subplots(figsize=(2, 1))
    axis.plot([0, 1], [0, 1])
    payload = figure_to_bytes(figure)
    with Image.open(io.BytesIO(payload)) as image:
        assert image.format == "JPEG"
        assert image.size == (600, 300)
        assert image.info["dpi"] == (300, 300)
