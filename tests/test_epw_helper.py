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


def test_epw_wraps_invalid_encoding():
    helper = object.__new__(EPWHelper)
    with pytest.raises(EPWError, match="invalid"):
        helper._read(b"\xff\xfe\x00")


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


def test_map_uses_token_free_carto_basemap(monkeypatch):
    helper = object.__new__(EPWHelper)
    helper.weather_data_dropdown = [
        {
            "lon": -1.5,
            "lat": 53.4,
            "title": "Test weather station",
            "file_url": "https://energyplus-weather.s3.amazonaws.com/test.epw",
        }
    ]
    helper.file_name = helper.weather_data_dropdown[0]

    rendered = {}
    original_deck = epw_helper.pdk.Deck

    def capture_deck(*args, **kwargs):
        rendered["deck_kwargs"] = kwargs
        return original_deck(*args, **kwargs)

    def capture_chart(deck, **kwargs):
        rendered["deck"] = deck
        rendered["chart_kwargs"] = kwargs

    monkeypatch.setattr(epw_helper.pdk, "Deck", capture_deck)
    monkeypatch.setattr(epw_helper.st.sidebar, "pydeck_chart", capture_chart)

    helper.map_viewer()

    assert rendered["deck_kwargs"]["map_provider"] == "carto"
    assert (
        rendered["deck_kwargs"]["map_style"]
        == epw_helper.pdk.map_styles.CARTO_LIGHT
    )
    assert rendered["chart_kwargs"]["height"] == 300
    assert rendered["chart_kwargs"]["key"] == "weather_map"
    assert callable(rendered["chart_kwargs"]["on_select"])
    assert rendered["chart_kwargs"]["selection_mode"] == "single-object"


def test_map_selection_updates_weather_dataset(monkeypatch):
    helper = object.__new__(EPWHelper)
    helper.weather_data_dropdown = [
        {
            "title": "First weather station",
            "file_url": "https://energyplus-weather.s3.amazonaws.com/first.epw",
        },
        {
            "title": "Second weather station",
            "file_url": "https://energyplus-weather.s3.amazonaws.com/second.epw",
        },
    ]
    session_state = {
        "weather_data_file": helper.weather_data_dropdown[0],
        "weather_map": {
            "selection": {
                "objects": {
                    "weather-stations": [
                        {
                            "title": "Second weather station",
                            "file_url": helper.weather_data_dropdown[1]["file_url"],
                        }
                    ]
                }
            }
        },
    }
    monkeypatch.setattr(epw_helper.st, "session_state", session_state)

    helper._select_weather_data_from_map()

    assert session_state["weather_data_file"] == helper.weather_data_dropdown[1]
