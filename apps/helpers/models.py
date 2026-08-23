"""Immutable value objects shared by data loading and analyses."""

from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Iterator
from typing import Mapping

import numpy as np


class FrozenMapping(Mapping[str, tuple[str, ...]]):
    """Small immutable, pickle-friendly mapping for Streamlit's data cache."""

    def __init__(self, values: Mapping[str, tuple[str, ...]]):
        self._items = tuple(sorted(values.items()))

    def __getitem__(self, key: str) -> tuple[str, ...]:
        return dict(self._items)[key]

    def __iter__(self) -> Iterator[str]:
        return (key for key, _ in self._items)

    def __len__(self) -> int:
        return len(self._items)


@dataclass(frozen=True)
class CatalogRecord:
    station_id: str
    region: str
    country: str
    state: str | None
    title: str
    epw_url: str
    zip_url: str | None
    longitude: float
    latitude: float

    def map_record(self) -> dict[str, str | float]:
        """Return only fields that are safe and useful in the browser map."""
        return {
            "station_id": self.station_id,
            "title": self.title,
            "lon": self.longitude,
            "lat": self.latitude,
        }


@dataclass(frozen=True)
class EPWDataset:
    station_id: str
    metadata: Mapping[str, tuple[str, ...]]
    latitude: float
    longitude: float
    timezone: float
    month: np.ndarray = field(repr=False)
    day: np.ndarray = field(repr=False)
    hour: np.ndarray = field(repr=False)
    dry_bulb_temperature: np.ndarray = field(repr=False)
    relative_humidity: np.ndarray = field(repr=False)
    global_horizontal_radiation: np.ndarray = field(repr=False)
    diffuse_horizontal_radiation: np.ndarray = field(repr=False)
    wind_direction: np.ndarray = field(repr=False)
    wind_speed: np.ndarray = field(repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "metadata", FrozenMapping(dict(self.metadata)))
        for name in self.array_names():
            value = np.ascontiguousarray(getattr(self, name))
            value.setflags(write=False)
            object.__setattr__(self, name, value)

    def __setstate__(self, state: dict[str, object]) -> None:
        """Restore read-only flags after Streamlit unpickles a cached dataset."""
        for name, value in state.items():
            object.__setattr__(self, name, value)
        object.__setattr__(self, "metadata", FrozenMapping(dict(self.metadata)))
        for name in self.array_names():
            value = np.ascontiguousarray(getattr(self, name))
            value.setflags(write=False)
            object.__setattr__(self, name, value)

    @staticmethod
    def array_names() -> tuple[str, ...]:
        return (
            "month", "day", "hour", "dry_bulb_temperature",
            "relative_humidity", "global_horizontal_radiation",
            "diffuse_horizontal_radiation", "wind_direction", "wind_speed",
        )


@dataclass(frozen=True)
class TimeFilter:
    start_month: int = 1
    start_day: int = 1
    start_hour: int = 1
    end_month: int = 12
    end_day: int = 31
    end_hour: int = 24


@dataclass(frozen=True)
class ChartArtifact:
    image_bytes: bytes = field(repr=False)
    mime_type: str
    filename: str
    display_width: int
    display_height: int
