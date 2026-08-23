"""Fast, offline weather-station catalog access."""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .models import CatalogRecord
from .perf import timed

CATALOG_PATH = Path(__file__).parents[2] / "data" / "catalog.json.gz"


@lru_cache(maxsize=1)
def load_catalog() -> tuple[CatalogRecord, ...]:
    with timed("catalog_load"), gzip.open(CATALOG_PATH, "rt", encoding="utf-8") as source:
        return tuple(CatalogRecord(**record) for record in json.load(source))


@lru_cache(maxsize=1)
def by_station_id() -> dict[str, CatalogRecord]:
    return {record.station_id: record for record in load_catalog()}


@lru_cache(maxsize=1)
def by_epw_url() -> dict[str, CatalogRecord]:
    return {record.epw_url: record for record in load_catalog()}


def sort_by_distance(records: tuple[CatalogRecord, ...], latitude: float,
                     longitude: float) -> tuple[CatalogRecord, ...]:
    """Haversine sort without Pandas row-wise callbacks."""
    latitudes = np.radians(np.fromiter((r.latitude for r in records), dtype=float))
    longitudes = np.radians(np.fromiter((r.longitude for r in records), dtype=float))
    lat = np.radians(latitude)
    lon = np.radians(longitude)
    dlat, dlon = latitudes - lat, longitudes - lon
    a = np.sin(dlat / 2) ** 2 + np.cos(lat) * np.cos(latitudes) * np.sin(dlon / 2) ** 2
    order = np.argsort(2 * np.arctan2(np.sqrt(a), np.sqrt(1 - a)))
    return tuple(records[index] for index in order)


@lru_cache(maxsize=1)
def compact_map_records() -> tuple[dict[str, str | float], ...]:
    return tuple(record.map_record() for record in load_catalog())


@lru_cache(maxsize=1)
def map_records_by_station_id() -> dict[str, dict[str, str | float]]:
    return {record["station_id"]: record for record in compact_map_records()}
