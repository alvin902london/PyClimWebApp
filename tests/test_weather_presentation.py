from __future__ import annotations

import numpy as np

from apps import WeatherAnalysis
from apps.WeatherAnalysis import CHARTS, WeatherParameters, WeatherResult
from apps.helpers.artifacts import artifact_key


def _result() -> WeatherResult:
    hours = np.linspace(1, 100, 8760)
    return WeatherResult(
        1000.0, 0.4, 500.0, 1200.0, 300.0,
        hours / 4 - 10, np.linspace(20, 90, 8760), np.linspace(0, 12, 8760),
        hours, hours / 2, np.linspace(1, 20, 365),
        np.arange(12, dtype=float), np.arange(12, dtype=float) / 2,
        np.tile(np.linspace(5, 15, 21), (12, 1)),
        np.linspace(7, 4, 365), np.linspace(17, 21, 365),
    )


def test_weather_chart_order_and_independent_artifact_keys():
    assert CHARTS == (
        "Ground temperature", "Temperature distribution", "Wind distribution",
        "Illuminance availability", "Monthly degree days", "Violin plots",
        "Solar availability", "Daylight availability",
    )
    parameters = WeatherParameters(15.5, 18.0, 1.21, 1960, 840)
    keys = {
        artifact_key("weather-analysis", "station", (parameters, chart))
        for chart in CHARTS
    }
    assert len(keys) == 8


def test_weather_render_restores_titles_axes_and_dimensions(monkeypatch):
    captured = []

    def inspect_figure(figure, image_format, dpi):
        captured.append((
            figure.axes[0].get_title(),
            figure.axes[0].get_xlabel(),
            figure.axes[0].get_ylabel(),
            image_format,
            dpi,
        ))
        figure.clear()
        return b"jpeg"

    monkeypatch.setattr(WeatherAnalysis, "figure_to_bytes", inspect_figure)
    result = _result()
    parameters = WeatherParameters(15.5, 18.0, 1.21, 1960, 840)
    artifacts = [WeatherAnalysis.render(result, parameters, chart) for chart in CHARTS]

    assert [item.filename for item in artifacts] == [
        "Ground temperature profile.jpg",
        "temperature frequency histogram.jpg",
        "wind speed frequency histogram.jpg",
        "inverse cumulative illuminance frequency histogram.jpg",
        "Monthly degree-days.jpg",
        "Violin Plots.jpg",
        "Solar Availability Surface Plot.jpg",
        "Daylight Availability Surface Plot.jpg",
    ]
    assert [(item.display_width, item.display_height) for item in artifacts] == [
        (700, 350), (700, 350), (700, 350), (700, 350),
        (700, 350), (700, 350), (800, 400), (800, 400),
    ]
    assert [item[0] for item in captured] == [
        "Ground temperature profile",
        "temperature frequency histogram",
        "wind speed frequency histogram",
        "inverse cumulative illuminance frequency histogram",
        "Monthly degree-days",
        "Temperature Violin Plot",
        "Solar Availability Surface Plot",
        "Daylight Availability Surface Plot",
    ]
    assert all(image_format == "jpg" and dpi == 300
               for *_, image_format, dpi in captured)
