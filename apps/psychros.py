"""Cached psychrometric chart renderers."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import streamlit as st

from .ClimAnalFunctions import g, g2, g_dry_wet, g_dry_wet2, tsat, twetrh2
from .helpers.artifacts import artifact_key, display_artifact, get_or_render
from .helpers.dataset_identity import dataset_identity
from .helpers.models import ChartArtifact
from .helpers.plotting import figure_to_bytes, serialized_matplotlib, subplots

MONTHLY_COLOURS = (
    "firebrick", "salmon", "darkorange", "orange", "gold", "yellow",
    "yellowgreen", "green", "olive", "cyan", "skyblue", "blue",
)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
RAW_TITLE = "Hourly climate data plotted on a psychrometric chart (raw weather data, not transformed)"
COOLED_TITLE = "Hourly climate data plotted on a psychrometric chart (data transformed to emulate direct evaporative cooling)"


@dataclass(frozen=True)
class PsychrometricParameters:
    plot_monthly: bool
    filter_applied: bool
    colour: str
    day_counts: tuple[int, ...]
    hour_range: int


@dataclass(frozen=True)
class EvaporativeCoolingParameters:
    lower_limit_temperature: float
    efficiency: float
    colour: str


def _psychrometric_grid(axis) -> None:
    """Draw the identical shared RH, moisture, DBT, and WBT grid."""
    temperature_x, moisture_y = [], []
    for humidity in range(10, 110, 10):
        for temperature in range(-10, 61):
            temperature_x.append(temperature)
            moisture_y.append(g(temperature, humidity))
        axis.plot(temperature_x, moisture_y, lw=1, color="darkgray")
        temperature_x.clear()
        moisture_y.clear()
    moisture = 0
    while moisture <= 0.03:
        moisture += 0.005
        temperature_x.extend((tsat(moisture), 60))
        moisture_y.extend((moisture, moisture))
        axis.plot(temperature_x, moisture_y, lw=1, color="darkgray")
        temperature_x.clear()
        moisture_y.clear()
    for temperature in range(-10, 60, 5):
        saturated = min(0.3, g_dry_wet(temperature, temperature))
        temperature_x.extend((temperature, temperature))
        moisture_y.extend((0, saturated))
        axis.plot(temperature_x, moisture_y, lw=1, color="darkgray")
        temperature_x.clear()
        moisture_y.clear()
    for wet_bulb in range(-10, 40, 5):
        for dry_bulb in range(-10, 61):
            moisture = g_dry_wet(dry_bulb, wet_bulb)
            if dry_bulb >= wet_bulb:
                temperature_x.append(dry_bulb)
                moisture_y.append(moisture)
        axis.plot(temperature_x, moisture_y, lw=1, color="darkgray")
        temperature_x.clear()
        moisture_y.clear()


def _finish_chart(figure, axis, title: str, *, legend: bool = False) -> ChartArtifact:
    axis.axis(ymin=0, ymax=0.03)
    axis.axis(xmin=-10, xmax=60)
    axis.set_xlabel("Dry bulb temperature, $^o$C")
    axis.set_ylabel("Moisture content, kg/kg (dry air)")
    axis.axvline(x=60, color="lightgrey")
    axis.set_title(title, loc="center")
    if legend:
        axis.legend(loc="upper left", frameon=False)
    safe = "".join(c if c.isalnum() or c in "-_. " else "_" for c in title).strip()
    return ChartArtifact(
        figure_to_bytes(figure, "jpg", dpi=300), "image/jpeg", safe + ".jpg",
        700, 700 / 3 * 2,
    )


@serialized_matplotlib
def render_psychrometric_raw(
    temperature, relative_humidity, parameters: PsychrometricParameters,
) -> ChartArtifact:
    dry = np.asarray(temperature, dtype=float)
    climate_moisture = g2(dry, np.asarray(relative_humidity, dtype=float))
    figure, axis = subplots(1, 1, figsize=(12, 8), tight_layout=True)
    _psychrometric_grid(axis)
    if not parameters.plot_monthly:
        axis.scatter(dry.tolist(), climate_moisture, c="red", alpha=0.5, s=5)
    else:
        cumulative_hour = 0
        for month in range(1, 13):
            monthly_moisture, monthly_temperature = [], []
            for _day in range(parameters.day_counts[month - 1]):
                for _hour in range(1, parameters.hour_range):
                    monthly_moisture.append(climate_moisture[cumulative_hour])
                    monthly_temperature.append(dry[cumulative_hour])
                    cumulative_hour += 1
            axis.scatter(
                monthly_temperature, monthly_moisture,
                c=(parameters.colour if parameters.filter_applied
                   else MONTHLY_COLOURS[11 - month]),
                label="" if parameters.filter_applied else MONTHS[month - 1],
                s=6, alpha=0.9,
            )
    return _finish_chart(
        figure, axis, RAW_TITLE, legend=not parameters.filter_applied,
    )


@serialized_matplotlib
def render_psychrometric_cooled(
    temperature, relative_humidity, parameters: EvaporativeCoolingParameters,
) -> ChartArtifact:
    dry = np.asarray(temperature, dtype=float)
    humidity = np.asarray(relative_humidity, dtype=float)
    climate_moisture = g2(dry, humidity)
    figure, axis = subplots(1, 1, figsize=(12, 8), tight_layout=True)
    _psychrometric_grid(axis)
    wet = twetrh2(dry, humidity, False)
    # MartinezLimit was and remains enabled in the original implementation.
    lower_limit = 29 + climate_moisture / -0.0055
    cooled = dry - parameters.efficiency * (dry - wet)
    shifted_temperature = np.where(dry >= lower_limit, cooled, dry)
    shifted_moisture = np.where(
        dry >= lower_limit,
        g_dry_wet2(shifted_temperature, wet), climate_moisture,
    )
    axis.scatter(
        shifted_temperature.tolist(), shifted_moisture.tolist(),
        c=parameters.colour, alpha=0.5, s=5,
    )
    return _finish_chart(figure, axis, COOLED_TITLE)


def _filter_grouping(epw, filter_applied: bool) -> tuple[tuple[int, ...], int]:
    day_counts = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    hour_range = 25
    if filter_applied:
        day_counts = [
            len(epw.dataframe.loc[epw.dataframe["Month"] == month, "Day"].unique())
            for month in range(1, 13)
        ]
        selected = epw.time_filter
        hour_range = (
            selected.end_hour - selected.start_hour + 2
            if selected.end_hour >= selected.start_hour
            else (24 - selected.start_hour) + (selected.end_hour - 1) + 2
        )
    return tuple(day_counts), hour_range


def app(app, epw, ui):
    st.write("# " + app["title"])
    epw.ensure_dataframe()
    minimum_temperature = float(epw.dataframe["Dry Bulb Temperature"].min())
    ui.time_filter(app["file_title"])
    plot_monthly = st.sidebar.checkbox(
        "Plot Monthly", value=True,
        help="If FALSE then there is no distinction between data points for different months",
    )
    plot_evaporative = st.sidebar.checkbox(
        "PlotEvapCool", value=True,
        help="Efficiency of the evaporative cooling process",
    )
    colour = st.sidebar.color_picker(
        "Colour Picker", value="#0C791A",
        help="By default when applying filters, all data should be plotted in the same colour",
    )
    with st.sidebar.form(key="psychros"):
        lower_limit = st.number_input(
            "LLdbt", min_value=minimum_temperature, value=25.0, step=0.5,
            help="Temperature above which data points are shifted to mimic evaporative cooling",
        )
        st.form_submit_button(label="Apply Change")
    efficiency = st.sidebar.slider(
        "EvapCoolEff", 0.0, 1.0, 0.7,
        help="If TRUE then a separate plot is produced with evaporative cooling mimicked",
    )

    temperature = epw.dataframe["Dry Bulb Temperature"].to_numpy(copy=False)
    humidity = epw.dataframe["Relative Humidity"].to_numpy(copy=False)
    filter_applied = ui.is_filter_applied(app["file_title"])
    day_counts, hour_range = _filter_grouping(epw, filter_applied)
    raw_parameters = PsychrometricParameters(
        plot_monthly, filter_applied, colour, day_counts, hour_range,
    )
    identity = dataset_identity(epw)
    display_artifact(get_or_render(
        artifact_key("psychrometric_raw", identity, (raw_parameters, epw.time_filter)),
        lambda: render_psychrometric_raw(temperature, humidity, raw_parameters),
    ))
    if plot_evaporative:
        cooled_parameters = EvaporativeCoolingParameters(lower_limit, efficiency, colour)
        display_artifact(get_or_render(
            artifact_key("psychrometric_cooled", identity, (cooled_parameters, epw.time_filter)),
            lambda: render_psychrometric_cooled(
                temperature, humidity, cooled_parameters,
            ),
        ))
