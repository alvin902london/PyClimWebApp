from types import SimpleNamespace

import pandas as pd

from apps import psychros
from apps.helpers import epw_helper
from apps.helpers.epw_helper import EPWHelper

EPW_COLUMNS = [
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


def _epw_bytes(city, encoding="utf-8-sig"):
    headers = [
        f"LOCATION,{city},State,Country,Source,12345,53.4,-1.5,0.0,100",
        "DESIGN CONDITIONS,0",
        "TYPICAL/EXTREME PERIODS,0",
        "GROUND TEMPERATURES,0",
        "HOLIDAYS/DAYLIGHT SAVINGS,No,0,0,0",
        "COMMENTS 1,Test",
        "COMMENTS 2,Test",
        "DATA PERIODS,1,1,Data,Sunday,1/1,12/31",
    ]
    climate_row = [
        2020,
        1,
        1,
        1,
        60,
        "?9?9?9?9E0?9?9?9*9*9",
        12.5,
        8.0,
        75,
        101325,
        0,
        0,
        300,
        400,
        500,
        100,
        0,
        0,
        0,
        0,
        180,
        3.5,
        5,
        5,
        20,
        77777,
        9,
        999999999,
        20,
        0.1,
        0,
        99,
        0.2,
        0,
        0,
    ]
    text = "\n".join(headers + [",".join(map(str, climate_row))]) + "\n"
    return text.encode(encoding)


def test_epw_accepts_utf8_bom_and_decodes_once(monkeypatch, tmp_path):
    calls = 0
    original_decode = epw_helper._decode_epw_text

    def counted_decode(data):
        nonlocal calls
        calls += 1
        return original_decode(data)

    monkeypatch.setattr(epw_helper, "_decode_epw_text", counted_decode)
    epw_path = tmp_path / "bom.epw"
    epw_path.write_bytes(_epw_bytes("Test City"))

    helper = object.__new__(EPWHelper)
    helper._read(epw_path)

    assert calls == 1
    assert helper.headers["LOCATION"][0] == "Test City"
    assert list(helper.dataframe.columns) == EPW_COLUMNS
    assert helper.dataframe.iloc[0]["Dry Bulb Temperature"] == 12.5


def test_epw_accepts_windows_1252_header_and_climate_data(tmp_path):
    epw_path = tmp_path / "windows-1252.epw"
    epw_path.write_bytes(_epw_bytes("Lugé", encoding="cp1252"))

    helper = object.__new__(EPWHelper)
    helper._read(epw_path)

    assert helper.headers["LOCATION"][0] == "Lugé"
    assert len(helper.dataframe) == 1
    assert helper.dataframe.iloc[0]["Relative Humidity"] == 75


def test_weather_list_includes_previously_excluded_cp1252_file(monkeypatch):
    url = (
        "https://energyplus-weather.s3.amazonaws.com/"
        "south_america_wmo_region_3/ARG/"
        "ARG_Chaco_Saenz.Pena.AP_871490_ArgTMY/"
        "ARG_Chaco_Saenz.Pena.AP_871490_ArgTMY.epw"
    )
    helper = object.__new__(EPWHelper)
    monkeypatch.setattr(
        helper,
        "_get_db",
        lambda: {
            "features": [
                {
                    "properties": {"epw": f'<a href="{url}">EPW</a>'},
                    "geometry": {"coordinates": [-60.45, -27.45]},
                }
            ]
        },
    )
    monkeypatch.setattr(helper, "_is_sort_by_distance", lambda: False)

    weather_files = helper._get_weather_data_file_list()

    assert weather_files["file_url"].tolist() == [url]


def _weather_stations():
    return [
        {
            "lon": -1.5,
            "lat": 53.4,
            "title": "First station",
            "file_url": "https://example.com/first.epw",
        },
        {
            "lon": -2.0,
            "lat": 54.0,
            "title": "Second station",
            "file_url": "https://example.com/second.epw",
        },
    ]


def test_map_is_selectable_and_uses_carto_light(monkeypatch):
    helper = object.__new__(EPWHelper)
    helper.weather_data_dropdown = _weather_stations()
    original_dropdown = helper.weather_data_dropdown
    helper.file_name = helper.weather_data_dropdown[0]
    rendered = {}
    monkeypatch.delenv("PYCLIM_MAPBOX_TOKEN", raising=False)
    monkeypatch.delenv("MAPBOX_API_KEY", raising=False)

    monkeypatch.setattr(
        epw_helper.pdk,
        "Deck",
        lambda **kwargs: rendered.setdefault("deck_kwargs", kwargs),
    )
    monkeypatch.setattr(
        epw_helper.st.sidebar,
        "pydeck_chart",
        lambda deck, **kwargs: rendered.update(chart_kwargs=kwargs),
    )
    monkeypatch.setattr(
        epw_helper.st.sidebar,
        "markdown",
        lambda body, **kwargs: rendered.update(css=body),
    )
    monkeypatch.setattr(
        epw_helper.st.sidebar,
        "caption",
        lambda body: rendered.update(caption=body),
    )

    helper.map_viewer()

    assert rendered["deck_kwargs"]["map_provider"] == "carto"
    assert rendered["deck_kwargs"]["map_style"] == epw_helper.pdk.map_styles.CARTO_LIGHT
    assert rendered["deck_kwargs"]["layers"][0].id == "weather-stations"
    assert rendered["deck_kwargs"]["layers"][0].opacity == 1.0
    assert rendered["deck_kwargs"]["layers"][1].opacity == 1.0
    assert "cursor: pointer" in rendered["css"]
    assert "width: 350px" in rendered["css"]
    assert rendered["caption"] == (
        "🔴 Available weather data   🔵 Selected weather data"
    )
    assert rendered["chart_kwargs"]["key"] == (
        "weather_map:https://example.com/first.epw"
    )
    assert rendered["chart_kwargs"]["selection_mode"] == "single-object"
    assert rendered["chart_kwargs"]["height"] == 500
    assert callable(rendered["chart_kwargs"]["on_select"])
    assert helper.weather_data_dropdown is original_dropdown


def test_map_uses_mapbox_streets_when_token_is_configured(monkeypatch):
    monkeypatch.setenv("PYCLIM_MAPBOX_TOKEN", "production-token")
    monkeypatch.delenv("MAPBOX_API_KEY", raising=False)

    assert epw_helper._weather_basemap_kwargs() == {
        "map_provider": "mapbox",
        "map_style": epw_helper.MAPBOX_STREETS,
        "api_keys": {"mapbox": "production-token"},
    }


def test_map_click_updates_weather_selectbox_and_ignores_bad_events(monkeypatch):
    helper = object.__new__(EPWHelper)
    helper.weather_data_dropdown = _weather_stations()
    session_state = {
        "weather_data_file": helper.weather_data_dropdown[0],
        "weather_map": {
            "selection": {
                "objects": {
                    "weather-stations": [
                        {"file_url": helper.weather_data_dropdown[1]["file_url"]}
                    ]
                }
            }
        },
    }
    monkeypatch.setattr(epw_helper.st, "session_state", session_state)

    helper._select_weather_data_from_map()
    assert session_state["weather_data_file"] == helper.weather_data_dropdown[1]

    for bad_event in (None, {}, {"selection": {}}, {"selection": {"objects": []}}):
        session_state["weather_map"] = bad_event
        helper._select_weather_data_from_map()
        assert session_state["weather_data_file"] == helper.weather_data_dropdown[1]


class _Context:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _Axis:
    def __init__(self):
        self.scatter_colours = []

    def scatter(self, *args, **kwargs):
        self.scatter_colours.append(kwargs["c"])

    def __getattr__(self, _name):
        return lambda *args, **kwargs: None


def test_picker_colour_keeps_monthly_palette_and_colours_evaporative_chart(
    monkeypatch,
):
    axes = []

    def subplots(*args, **kwargs):
        axis = _Axis()
        axes.append(axis)
        return object(), axis

    sidebar = SimpleNamespace(
        checkbox=lambda label, **kwargs: True,
        color_picker=lambda *args, **kwargs: "#D020D0",
        form=lambda **kwargs: _Context(),
        slider=lambda *args, **kwargs: 0.7,
    )
    monkeypatch.setattr(psychros.plt, "subplots", subplots)
    monkeypatch.setattr(psychros.st, "sidebar", sidebar)
    monkeypatch.setattr(psychros.st, "number_input", lambda *args, **kwargs: 25.0)
    monkeypatch.setattr(psychros.st, "form_submit_button", lambda **kwargs: True)
    monkeypatch.setattr(psychros.st, "write", lambda *args, **kwargs: None)
    monkeypatch.setattr(psychros, "g", lambda temperature, humidity: temperature / 1000)
    monkeypatch.setattr(psychros, "g_dry_wet", lambda dry, wet: dry / 1000)
    monkeypatch.setattr(psychros, "tsat", lambda moisture: 0)
    monkeypatch.setattr(psychros, "twetrh", lambda dry, humidity, screen: dry - 1)

    rows = 365 * 24
    dataframe = pd.DataFrame(
        {
            "Month": [
                month
                for month, days in enumerate(
                    [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], start=1
                )
                for _ in range(days * 24)
            ],
            "Day": [1] * rows,
            "Dry Bulb Temperature": [20.0] * rows,
            "Relative Humidity": [50.0] * rows,
        }
    )
    epw = SimpleNamespace(dataframe=dataframe)
    ui = SimpleNamespace(
        time_filter=lambda *args: None,
        is_filter_applied=lambda *args: False,
        base64_to_link_and_graph=lambda *args: ("graph", "href"),
    )

    psychros.app({"title": "Psychrometric", "file_title": "psychros"}, epw, ui)

    assert axes[0].scatter_colours == [
        "skyblue",
        "cyan",
        "olive",
        "green",
        "yellowgreen",
        "yellow",
        "gold",
        "orange",
        "darkorange",
        "salmon",
        "firebrick",
        "blue",
    ]
    assert axes[1].scatter_colours == ["#D020D0"]
