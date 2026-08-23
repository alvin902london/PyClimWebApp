"""Stable identities for catalogue and value-based custom weather datasets."""

from __future__ import annotations

import hashlib

import numpy as np

from .models import EPWDataset


def _update_array(digest, values) -> None:
    contiguous = np.ascontiguousarray(values)
    digest.update(contiguous.dtype.str.encode())
    digest.update(repr(contiguous.shape).encode())
    digest.update(contiguous.tobytes())


def dataset_identity(epw) -> str:
    """Identify exactly one immutable catalogue dataset or custom data value."""
    dataset = getattr(epw, "dataset", None)
    if isinstance(dataset, EPWDataset) and dataset.station_id:
        return dataset.station_id

    digest = hashlib.sha256()
    digest.update(repr((
        getattr(epw, "lat", None), getattr(epw, "lng", None),
        getattr(epw, "timezone", None),
    )).encode())
    if dataset is not None and all(hasattr(dataset, name) for name in EPWDataset.array_names()):
        for name in EPWDataset.array_names():
            _update_array(digest, getattr(dataset, name))
    else:
        frame = epw.dataframe
        for column in (
            "Month", "Day", "Hour", "Dry Bulb Temperature", "Relative Humidity",
            "Global Horizontal Radiation", "Diffuse Horizontal Radiation",
            "Wind Direction", "Wind Speed",
        ):
            _update_array(digest, frame[column].to_numpy(copy=False))
    return "custom:" + digest.hexdigest()[:20]
