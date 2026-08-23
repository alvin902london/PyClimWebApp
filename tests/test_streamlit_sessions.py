from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from apps.helpers.epw_helper import EPWHelper
from test_app import _catalog, _epw_bytes


def _menu(session):
    return next(widget for widget in session.selectbox if widget.label == "Page:")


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
    monkeypatch.setattr(EPWHelper, "_get_db", staticmethod(_catalog))
    monkeypatch.setattr(
        EPWHelper, "read_epw_f", lambda self, _url: self._read(_epw_bytes())
    )

    app_path = Path(__file__).parents[1] / "app.py"
    sessions = [AppTest.from_file(app_path).run(timeout=20) for _ in range(10)]
    selections = [
        "Sun Path and Shading Analysis" if index % 2 else "Home / About"
        for index in range(len(sessions))
    ]
    for session, selection in zip(sessions, selections):
        _menu(session).select(selection)

    completed = [session.run(timeout=30) for session in sessions]

    for session, selection in zip(completed, selections):
        assert not session.exception
        menu = _menu(session)
        expected_title = "About" if selection == "Home / About" else selection
        assert menu.value["title"] == expected_title


def test_weather_analysis_renders_only_selected_chart(monkeypatch):
    annual = _annual_epw_bytes()
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)
    menu = _menu(session)
    menu.select("Weather Analysis")
    session.run(timeout=20)
    assert not session.exception
    assert len(session.get("imgs")) <= 1


@pytest.mark.parametrize("page", ["Psychrometric Analysis", "Wind Rose"])
def test_filtered_analysis_forms_render_without_invalid_callbacks(monkeypatch, page):
    annual = _annual_epw_bytes()
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    app_path = Path(__file__).parents[1] / "app.py"
    session = AppTest.from_file(app_path).run(timeout=20)
    _menu(session).select(page)
    session.run(timeout=30)
    assert not session.exception
