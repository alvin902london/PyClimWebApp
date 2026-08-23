from __future__ import annotations

from typing import ClassVar

import pytest

from apps.helpers import epw_helper
from apps.helpers.epw_helper import EPWError, EPWHelper


def test_epw_parses_from_memory(epw_bytes):
    helper = object.__new__(EPWHelper)
    helper._read(epw_bytes)

    assert helper.lat == 53.4
    assert helper.lng == -1.5
    assert helper.timezone == 0.0
    assert len(helper.dataframe) == 48
    assert list(helper.dataframe.columns) == [
        "Month",
        "Day",
        "Hour",
        "Dry Bulb Temperature",
        "Relative Humidity",
        "Global Horizontal Radiation",
        "Diffuse Horizontal Radiation",
        "Wind Direction",
        "Wind Speed",
    ]


def test_epw_rejects_missing_location_header(epw_bytes):
    helper = object.__new__(EPWHelper)
    with pytest.raises(EPWError, match="LOCATION"):
        helper._read(epw_bytes.split(b"\n", 1)[1])


def test_epw_rejects_malformed_legacy_text():
    helper = object.__new__(EPWHelper)
    with pytest.raises(EPWError, match="LOCATION"):
        helper._read(b"\xff\xfe\x00")


def test_epw_accepts_windows_1252_location_headers(epw_bytes):
    helper = object.__new__(EPWHelper)
    legacy_epw = epw_bytes.replace(b"Test City", b"Lug\xe9")

    helper._read(legacy_epw)

    assert helper.headers["LOCATION"][0] == "Lugé"
    assert len(helper.dataframe) == 48


def test_epw_accepts_utf8_bom_and_decodes_only_once(monkeypatch, epw_bytes):
    calls = 0
    original = epw_helper._decode_epw_text

    def counted(data):
        nonlocal calls
        calls += 1
        return original(data)

    monkeypatch.setattr(epw_helper, "_decode_epw_text", counted)
    helper = object.__new__(EPWHelper)
    helper._read(b"\xef\xbb\xbf" + epw_bytes)

    assert calls == 1
    assert helper.headers["LOCATION"][0] == "Test City"
    assert list(helper.dataframe.columns) == list(epw_helper.EPW_COLUMNS)


def test_parser_passes_only_required_columns_to_pandas(monkeypatch, epw_bytes):
    original = epw_helper.pd.read_csv
    captured = {}

    def read_csv(*args, **kwargs):
        captured.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(epw_helper.pd, "read_csv", read_csv)
    helper = object.__new__(EPWHelper)
    helper._read(epw_bytes)
    assert captured["usecols"] == epw_helper.EPW_USECOLS


@pytest.mark.parametrize(
    "url",
    [
        "http://energyplus-weather.s3.amazonaws.com/file.epw",
        "https://example.com/file.epw",
        "file:///etc/passwd",
    ],
)
def test_download_rejects_unapproved_sources(url):
    with pytest.raises(EPWError, match="approved HTTPS"):
        epw_helper._download_limited(url)


def test_download_rejects_oversized_content(monkeypatch):
    class Response:
        headers: ClassVar = {
            "Content-Length": str(epw_helper.EPW_MAX_DOWNLOAD_BYTES + 1)
        }

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def geturl(self):
            return "https://energyplus-weather.s3.amazonaws.com/file.epw"

    monkeypatch.setattr(epw_helper, "urlopen", lambda *args, **kwargs: Response())
    with pytest.raises(EPWError, match="10 MB"):
        epw_helper._download_limited(
            "https://energyplus-weather.s3.amazonaws.com/file.epw"
        )
