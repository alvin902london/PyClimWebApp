from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from apps.helpers.catalog import load_catalog
from apps.helpers.epw_helper import EPWHelper
from test_app import _epw_bytes


def _menu(session):
    return next(widget for widget in session.selectbox if widget.label == "Analysis Tools:")


def _annual_epw_bytes() -> bytes:
    lines = ["LOCATION,Test City,State,GBR,Test,000000,53.4,-1.5,0,100"]
    month_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    day_of_year = 0
    for month, days in enumerate(month_days, 1):
        for day in range(1, days + 1):
            day_of_year += 1
            for hour in range(1, 25):
                row = [0.0] * 35
                row[0:6] = [2020, month, day, hour, 60, "A"]
                row[6], row[8], row[9] = 12 + 8 * ((hour - 12) / 12), 60, 101325
                daylight = 250 if 7 <= hour <= 18 else 0
                row[13], row[15], row[20], row[21] = daylight, daylight * .4, (day_of_year * 7) % 360, 1 + hour % 8
                lines.append(",".join(map(str, row)))
    return ("\n".join(lines) + "\n").encode()


def test_ten_streamlit_session_states_remain_independent(monkeypatch):
    """Exercise independent reruns without sharing AppTest's global test runtime.

    Real rendering concurrency is covered by test_plotting_concurrency. Streamlit's
    in-process AppTest harness owns a process-global Runtime and is not safe to run
    concurrently from multiple Python threads.
    """
    monkeypatch.setattr(
        EPWHelper, "read_epw_f", lambda self, _url: self._read(_epw_bytes())
    )

    app_path = Path(__file__).parents[1] / "app.py"
    sessions = [AppTest.from_file(app_path).run(timeout=20) for _ in range(10)]
    selections = [
        "Sun Path and Shading Analysis" if index % 2 else "About"
        for index in range(len(sessions))
    ]
    for session, selection in zip(sessions, selections):
        _menu(session).select(selection)

    completed = [session.run(timeout=30) for session in sessions]

    for session, selection in zip(completed, selections):
        assert not session.exception
        menu = _menu(session)
        expected_title = selection
        assert menu.value["title"] == expected_title


def test_weather_analysis_renders_all_original_charts(monkeypatch, tmp_path):
    from apps import WeatherAnalysis

    annual = _annual_epw_bytes()
    monkeypatch.setenv("PYCLIM_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    original_subplots = WeatherAnalysis.subplots
    figures = 0

    def counted_subplots(*args, **kwargs):
        nonlocal figures
        figures += 1
        return original_subplots(*args, **kwargs)

    monkeypatch.setattr(WeatherAnalysis, "subplots", counted_subplots)
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)
    menu = _menu(session)
    menu.select("Weather Analysis")
    session.run(timeout=20)
    assert not session.exception
    assert figures == 8
    assert len(session.get("download_button")) == 8
    assert not [pill for pill in session.get("pills") if pill.label == "Chart"]


def test_analysis_page_keeps_one_permanent_sidebar_map(monkeypatch):
    annual = _annual_epw_bytes()
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)
    _menu(session).select("Weather Analysis")
    session.run(timeout=30)
    assert not session.exception
    assert len(session.sidebar.get("deck_gl_json_chart")) == 1
    assert not session.main.get("deck_gl_json_chart")


def test_sidebar_picker_is_present_before_navigation_on_analysis(monkeypatch):
    annual = _annual_epw_bytes()
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)
    _menu(session).select("Weather Analysis")
    session.run(timeout=30)

    assert not session.exception
    assert [item.label for item in session.expander] == ["Weather Data Search"]
    mode = session.get("button_group")[0]
    assert mode.label == "Search mode"
    assert mode.value == "Near coordinates"
    assert [widget.label for widget in session.sidebar.number_input][:2] == [
        "Latitude", "Longitude"
    ]
    labels = [widget.label for widget in session.selectbox]
    assert labels[:2] == ["Weather Data File List", "Analysis Tools:"]
    assert len(session.sidebar.get("deck_gl_json_chart")) == 1
    assert not any(button.label in {"Use station", "Cancel", "Change weather station"}
                   for button in session.button)


def test_about_has_complete_sidebar_picker_and_no_main_picker(monkeypatch):
    annual = _annual_epw_bytes()
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)

    assert not session.exception
    assert len(session.sidebar.get("deck_gl_json_chart")) == 1
    assert not session.main.get("deck_gl_json_chart")
    assert _menu(session).value["title"] == "About"
    assert [item.label for item in session.expander] == ["Weather Data Search"]
    station_list = next(widget for widget in session.selectbox
                        if widget.label == "Weather Data File List")
    assert len(station_list.options) == len(load_catalog())
    assert any(button.label == "Find nearest weather data" for button in session.button)
    assert any(button.label == "Reset search" for button in session.button)
    assert not any(button.label in {"Use station", "Reset", "Change weather station"}
                   for button in session.button)
    assert not any("Choose weather station" in markdown.value
                   for markdown in session.main.markdown)
    footer = next(markdown for markdown in session.sidebar.markdown
                  if "View Visitor Stats" in markdown.value)
    assert "c.statcounter.com/12570505/0/a197d8ba/0/" in footer.value
    assert sum(markdown.value == "---" for markdown in session.sidebar.markdown) == 2


def test_dropdown_selection_activates_station_and_reset_preserves_it(monkeypatch):
    annual = _annual_epw_bytes()
    loaded_urls = []

    def read(self, url):
        loaded_urls.append(url)
        self._read(annual)

    monkeypatch.setattr(EPWHelper, "read_epw_f", read)
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)
    original = session.session_state["weather_station_id"]
    result = next(widget for widget in session.selectbox
                  if widget.label == "Weather Data File List")
    result.select(result.options[1])
    session.run(timeout=20)

    active = session.session_state["weather_station_id"]
    assert active != original
    assert loaded_urls[-1] == load_catalog()[
        next(i for i, item in enumerate(load_catalog()) if item.station_id == active)
    ].epw_url
    assert next(widget for widget in session.selectbox
                if widget.label == "Weather Data File List").value == active

    next(button for button in session.button if button.label == "Reset search").click()
    session.run(timeout=20)
    assert not session.exception
    assert session.session_state["weather_station_id"] == active
    assert session.get("button_group")[0].value == "Near coordinates"
    assert session.number_input[0].value == 53.4
    assert session.number_input[1].value == -1.5


def test_coordinate_search_immediately_selects_nearest_weather_data(monkeypatch):
    from apps.helpers.station_picker import filter_stations

    annual = _annual_epw_bytes()
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)

    session.number_input[0].set_value(80.0)
    session.number_input[1].set_value(38.0)
    next(button for button in session.button
         if button.label == "Find nearest weather data").click()
    session.run(timeout=20)

    expected = filter_stations(latitude=80.0, longitude=38.0)[0]
    assert not session.exception
    assert session.session_state["weather_station_id"] == expected.station_id
    assert next(widget for widget in session.selectbox
                if widget.label == "Weather Data File List").value == expected.station_id


def test_browse_location_has_dependent_controls_and_immediate_recovery(monkeypatch):
    annual = _annual_epw_bytes()
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)
    original = session.session_state["weather_station_id"]

    session.get("button_group")[0].select("Browse location")
    session.run(timeout=20)
    controls = {widget.label: widget for widget in session.selectbox}
    assert not controls["Region"].disabled
    assert controls["Country"].disabled
    assert controls["State / province"].disabled

    from apps.helpers.station_picker import ALL_LOCATIONS, _region_label

    assert controls["Region"].value == ALL_LOCATIONS
    assert controls["Region"].options[0] == ALL_LOCATIONS
    region = "north_and_central_america_wmo_region_4"
    assert _region_label(region) in controls["Region"].options
    controls["Region"].set_value(region)
    session.run(timeout=20)
    controls = {widget.label: widget for widget in session.selectbox}
    assert not controls["Country"].disabled
    assert controls["Country"].value == ALL_LOCATIONS
    assert controls["Country"].options[0] == ALL_LOCATIONS
    assert controls["State / province"].disabled
    active = session.session_state["weather_station_id"]
    assert active != original
    assert next(item for item in load_catalog() if item.station_id == active).region == region
    assert len(controls["Weather Data File List"].options) == sum(
        item.region == region for item in load_catalog()
    )

    controls["Country"].set_value("USA")
    session.run(timeout=20)
    controls = {widget.label: widget for widget in session.selectbox}
    assert not controls["State / province"].disabled
    assert controls["State / province"].value == ALL_LOCATIONS
    assert controls["State / province"].options[0] == ALL_LOCATIONS

    controls["Region"].set_value(ALL_LOCATIONS)
    session.run(timeout=20)
    controls = {widget.label: widget for widget in session.selectbox}
    assert controls["Region"].value == ALL_LOCATIONS
    assert controls["Country"].disabled
    assert controls["State / province"].disabled
    assert len(controls["Weather Data File List"].options) == len(load_catalog())


@pytest.mark.parametrize("page", ["Psychrometric Analysis", "Wind Rose"])
def test_filtered_analysis_forms_render_without_invalid_callbacks(monkeypatch, page):
    annual = _annual_epw_bytes()
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)
    _menu(session).select(page)
    session.run(timeout=30)
    assert not session.exception
