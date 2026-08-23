from __future__ import annotations

import hashlib
import io
import json
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest

from apps.helpers import artifacts, epw_helper
from apps.helpers.catalog import load_catalog, sort_by_distance
from apps.helpers.epw_helper import EPWError, _extract_epw_zip
from apps.helpers.models import CatalogRecord, ChartArtifact, EPWDataset
from scripts.refresh_catalog import build, station_id


def _zip(name: str, payload: bytes) -> bytes:
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, payload)
    return target.getvalue()


def test_zip_extracts_only_expected_epw(epw_bytes):
    assert _extract_epw_zip(_zip("nested/test.epw", epw_bytes), "test.epw") == epw_bytes


def test_zip_rejects_mismatch_and_traversal(epw_bytes):
    with pytest.raises(EPWError, match="expected"):
        _extract_epw_zip(_zip("other.epw", epw_bytes), "test.epw")
    with pytest.raises(EPWError, match="unsafe"):
        _extract_epw_zip(_zip("../test.epw", epw_bytes), "test.epw")


def test_zip_download_falls_back_but_invalid_archive_does_not(monkeypatch, epw_bytes):
    record = CatalogRecord("id", "r", "c", None, "test", "https://energyplus-weather.s3.amazonaws.com/test.epw",
                           "https://energyplus-weather.s3.amazonaws.com/test.zip", 0, 0)
    calls = []

    def unavailable(url):
        calls.append(url)
        if url.endswith(".zip"):
            raise EPWError("unavailable")
        return epw_bytes

    monkeypatch.setattr(epw_helper, "_cached_download", unavailable)
    assert epw_helper.download_catalog_record(record) == epw_bytes
    assert calls == [record.zip_url, record.epw_url]
    monkeypatch.setattr(epw_helper, "_cached_download", lambda _url: _zip("other.epw", epw_bytes))
    with pytest.raises(EPWError, match="expected"):
        epw_helper.download_catalog_record(record)


def test_download_disk_cache_deduplicates_concurrent_requests(monkeypatch, tmp_path):
    monkeypatch.setenv("PYCLIM_CACHE_DIR", str(tmp_path))
    url = "https://energyplus-weather.s3.amazonaws.com/concurrent.epw"
    calls = 0
    lock = threading.Lock()

    def download(_url):
        nonlocal calls
        with lock:
            calls += 1
        time.sleep(0.02)
        return b"weather"

    monkeypatch.setattr(epw_helper, "_download_limited", download)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: epw_helper._cached_download(url), range(8)))
    assert results == [b"weather"] * 8
    assert calls == 1
    cache = epw_helper._disk_cache()
    key = "download:" + hashlib.sha256(url.encode()).hexdigest()
    _, expires = cache.get(key, expire_time=True)
    assert 6.9 * 24 * 60 * 60 < expires - time.time() <= 7 * 24 * 60 * 60


def test_identical_artifact_request_renders_once(monkeypatch, tmp_path):
    monkeypatch.setenv("PYCLIM_CACHE_DIR", str(tmp_path))
    calls = 0

    def render():
        nonlocal calls
        calls += 1
        return ChartArtifact(b"image", "image/png", "chart.png", 700, 350)

    first = artifacts.get_or_render("chart:test", render)
    second = artifacts.get_or_render("chart:test", render)
    assert first == second
    assert calls == 1


def test_display_reuses_jpeg_bytes_and_defers_download(monkeypatch):
    calls = {}
    artifact = ChartArtifact(b"jpeg", "image/jpeg", "chart.jpg", 700, 350)
    monkeypatch.setattr(artifacts.st, "image", lambda data, **kwargs: calls.update(
        image=data, image_options=kwargs
    ))
    monkeypatch.setattr(artifacts.st, "download_button", lambda label, **kwargs: calls.update(
        label=label, download_options=kwargs
    ))

    artifacts.display_artifact(artifact)

    assert calls["image"] is artifact.image_bytes
    assert calls["image_options"] == {"width": 700}
    assert calls["label"] == "Download figure JPG"
    assert calls["download_options"]["file_name"].endswith(".jpg")
    assert calls["download_options"]["mime"] == "image/jpeg"
    assert calls["download_options"]["on_click"] == "ignore"
    assert callable(calls["download_options"]["data"])
    assert calls["download_options"]["data"]() is artifact.image_bytes


def test_bundled_catalog_is_stable_sorted_and_compact():
    records = load_catalog()
    assert len(records) > 3_000
    assert len({record.station_id for record in records}) == len(records)
    assert all(record.station_id == station_id(record.epw_url) for record in records)
    assert list(records) == sorted(
        records,
        key=lambda item: (item.region, item.country, item.state or "", item.title, item.station_id),
    )
    compact_json = json.dumps([record.map_record() for record in records], separators=(",", ":"))
    assert len(compact_json.encode()) < 450_000
    assert "epw_url" not in compact_json and "zip_url" not in compact_json


def test_catalog_builder_is_deterministic():
    feature = {
        "properties": {
            "title": "GBR_Test_IWEC",
            "epw": "<a href=https://energyplus-weather.s3.amazonaws.com/europe_wmo_region_6/GBR/GBR_Test/GBR_Test.epw>x</a>",
            "all": "<a href=https://energyplus-weather.s3.amazonaws.com/europe_wmo_region_6/GBR/GBR_Test/GBR_Test.zip>x</a>",
        },
        "geometry": {"coordinates": [-1.5, 53.4]},
    }
    assert build({"features": [feature]}) == build({"features": [feature]})


def test_dataset_arrays_are_read_only(epw_bytes):
    from apps.helpers.epw_helper import EPWHelper

    parser = object.__new__(EPWHelper)
    parser._read(epw_bytes)
    frame = parser.dataframe
    values = frame["Month"].to_numpy(copy=True)
    dataset = EPWDataset(
        station_id="test", metadata={}, latitude=53.4, longitude=-1.5, timezone=0,
        month=values, day=values, hour=values, dry_bulb_temperature=values,
        relative_humidity=values, global_horizontal_radiation=values,
        diffuse_horizontal_radiation=values, wind_direction=values, wind_speed=values,
    )
    assert all(not getattr(dataset, name).flags.writeable for name in dataset.array_names())


def test_parsed_dataset_resource_is_shared_without_copies(monkeypatch, epw_bytes):
    record = CatalogRecord("resource-test", "r", "c", None, "test",
                           "https://energyplus-weather.s3.amazonaws.com/test.epw",
                           None, -1.5, 53.4)
    epw_helper.load_epw_dataset.clear()
    monkeypatch.setattr(epw_helper, "download_catalog_record", lambda _record: epw_bytes)
    first = epw_helper.load_epw_dataset(record)
    second = epw_helper.load_epw_dataset(record)
    assert first is second


def test_catalogue_dataset_dataframe_is_materialized_only_on_demand(monkeypatch, epw_bytes):
    record = CatalogRecord(
        "lazy-frame", "r", "c", None, "test",
        "https://energyplus-weather.s3.amazonaws.com/lazy.epw", None, -1.5, 53.4,
    )
    dataset = epw_helper.EPWDataset(
        station_id=record.station_id, metadata={"LOCATION": ("x",)},
        latitude=53.4, longitude=-1.5, timezone=0,
        month=[1], day=[1], hour=[1], dry_bulb_temperature=[10],
        relative_humidity=[60], global_horizontal_radiation=[250],
        diffuse_horizontal_radiation=[100], wind_direction=[180], wind_speed=[3],
    )
    helper = epw_helper.EPWHelper()
    monkeypatch.setattr(epw_helper, "by_epw_url", lambda: {record.epw_url: record})
    monkeypatch.setattr(epw_helper, "load_epw_dataset", lambda _record: dataset)

    helper.read_epw_f(record.epw_url)
    assert helper.dataframe.empty
    assert helper.ensure_dataframe().shape == (1, 9)


def test_distance_sort_is_vectorized_and_correct():
    records = load_catalog()[:100]
    sorted_records = sort_by_distance(records, records[20].latitude, records[20].longitude)
    assert sorted_records[0] == records[20]
