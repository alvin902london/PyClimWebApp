##########################################################################################
# PyClim was developed by Prof. Darren Robinson (University of Sheffield, 2019).         #
# PyClim produces a range of graphs and statistics to support the analysis of climate    #
# data, for architectural / engineering / technology students to develop their           #
# early-stage bioclimatic design concepts.                                               #
##########################################################################################

from dataclasses import dataclass

import numpy as np

# THIS MODULE SIMPLY CREATES A POLAR WIND ROSE PLOT.
import streamlit as st

from .helpers.artifacts import artifact_key, display_artifact, get_or_render
from .helpers.models import ChartArtifact
from .helpers.plotting import figure_to_bytes, serialized_matplotlib, subplots


@dataclass(frozen=True)
class WindRoseParameters:
    sectors: int = 16
    lower_percentile: int = 10
    upper_percentile: int = 80
    plot_temperature: bool = True
    temperature_interval: float = 2.5


@dataclass(frozen=True)
class WindRoseResult:
    speed_counts: np.ndarray
    temperature_counts: np.ndarray
    wind_speed: np.ndarray
    temperature: np.ndarray
    min_temperature: int
    max_temperature: int

    def __post_init__(self):
        for name in ("speed_counts", "temperature_counts", "wind_speed", "temperature"):
            value = np.ascontiguousarray(getattr(self, name))
            value.setflags(write=False)
            object.__setattr__(self, name, value)


def app(app, epw, ui):
    st.write("# " + app["title"])
    # in the future: provide the option to plot using the Beaufort scale

    ########################################################
    # The following control the format of the windrose
    ########################################################

    # This sets the number of azimuthal sectors to plot
    with st.sidebar.form("windrose_controls"):
        ui.time_filter(app["file_title"], container=st)
        numsectors = st.slider(
            "Number of sectors", 6, 32, 16,
            help="It determines the number of sectors for which data is plotted",
        )
        lower_percentile_limit = st.slider(
            "Lower Percentile Limit", 0, 50, 10,
            help="The lower threshold for the bounds of the colormap: limits impact of outliers",
        )
        upper_percentile_limit = st.slider(
            "Upper Percentile Limit", 51, 100, 80,
            help="The upper threshold for the bounds of the colormap: limits impact of outliers",
        )
        PlotTemp_status = st.radio(
            "PlotTemp", ("Temperature", "Wind Speed"),
            help="If TRUE then a temperature-dependent rose will be produced; else speed-dependent",
        )
        TempInterval = st.slider(
            "Temperature Interval", 1.0, 5.0, 2.5, 0.5,
            help="Temperature spans a much broader range than wind speed, this is a way of limiting the number of radial divisions",
        )
        st.form_submit_button(
            "Apply changes",
            on_click=ui.normalize_time_filter,
            args=(app["file_title"],),
        )
    PlotTemp = PlotTemp_status == "Temperature"

    parameters = WindRoseParameters(
        numsectors, lower_percentile_limit, upper_percentile_limit,
        PlotTemp, TempInterval,
    )
    station_id = getattr(getattr(epw, "dataset", None), "station_id", epw.file_name.get("station_id", epw.file_name["file_url"]))
    if getattr(epw, "dataset", None) is not None:
        mask = getattr(epw, "filter_mask", slice(None))
        speed = epw.dataset.wind_speed[mask]
        direction = epw.dataset.wind_direction[mask]
        temperature = epw.dataset.dry_bulb_temperature[mask]
        filter_spec = getattr(epw, "time_filter", None)
    else:
        speed = epw.dataframe["Wind Speed"].to_numpy(copy=False)
        direction = epw.dataframe["Wind Direction"].to_numpy(copy=False)
        temperature = epw.dataframe["Dry Bulb Temperature"].to_numpy(copy=False)
        filter_spec = None
    artifact = get_or_render(
        artifact_key("wind_rose", station_id, (parameters, filter_spec)),
        lambda: render_wind_rose(
            calculate_wind_rose(
                speed, direction, temperature,
                parameters,
            ),
            parameters,
        ),
    )
    display_artifact(artifact)


def calculate_wind_rose(wind_speed, wind_direction, temperature,
                        parameters: WindRoseParameters) -> WindRoseResult:
    """Pure vectorized wind-bin calculation."""
    speed = np.asarray(wind_speed, dtype=float)
    direction = np.asarray(wind_direction, dtype=float)
    temperatures = np.asarray(temperature, dtype=float)
    max_speed = int(np.max(speed))
    min_temperature, max_temperature = int(np.min(temperatures)), int(np.max(temperatures))
    sectors = np.clip((direction / (360 / parameters.sectors)).astype(int), 0, parameters.sectors)
    speed_bins = np.clip(speed.astype(int), 0, max_speed)
    temperature_bins = np.clip(temperatures.astype(int) - min_temperature,
                               0, max_temperature - min_temperature)
    speed_counts = np.zeros((max_speed + 1, parameters.sectors + 1), dtype=int)
    temperature_counts = np.zeros(
        (max_temperature - min_temperature + 1, parameters.sectors + 1), dtype=int
    )
    np.add.at(speed_counts, (speed_bins, sectors), 1)
    np.add.at(temperature_counts, (temperature_bins, sectors), 1)
    speed_counts[0, 0] = 0
    return WindRoseResult(speed_counts, temperature_counts, speed, temperatures,
                          min_temperature, max_temperature)


@serialized_matplotlib
def render_wind_rose(result: WindRoseResult,
                     parameters: WindRoseParameters) -> ChartArtifact:
    """Render a reusable artifact without Streamlit calls."""
    azimuth = np.radians(np.linspace(0, 360, parameters.sectors + 1))
    fig, ax = subplots(subplot_kw={"projection": "polar"}, tight_layout=True)
    if parameters.plot_temperature:
        radial = np.linspace(result.min_temperature, result.max_temperature + 2,
                             result.max_temperature - result.min_temperature + 1)
        colours = ax.pcolormesh(azimuth, radial, result.temperature_counts, cmap="jet")
        ax.set_title(
            f"Annual Wind Rose: with temperature in radial sectors, in multiples of {parameters.temperature_interval:1.1f} \n"
        )
        values = result.temperature
        label = "Annual hours: wind approaching from \n ith direction at jth temperature"
    else:
        radial = np.linspace(0, int(np.max(result.wind_speed)) + 1,
                             int(np.max(result.wind_speed)) + 1)
        colours = ax.pcolormesh(azimuth, radial, result.speed_counts, cmap="jet")
        ax.set_title("Annual Wind Rose: with wind speed in radial sectors \n")
        values = result.wind_speed
        label = "Annual hours: wind approaching from \n ith direction at jth speed"
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    ax.set_ylim([int(np.percentile(values, parameters.lower_percentile)),
                 int(np.percentile(values, parameters.upper_percentile))])
    fig.colorbar(colours, label=label)
    return ChartArtifact(
        figure_to_bytes(fig, "jpg", dpi=150), "image/jpeg", "Wind Rose.jpg", 700, 520
    )
