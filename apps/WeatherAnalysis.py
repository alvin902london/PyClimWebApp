"""Weather summary calculation and on-demand chart rendering."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

import numpy as np
import streamlit as st

from .ClimAnalFunctions import (
    LumEff2,
    Tground,
    declin_angle2,
    solar_altitude2,
    sunrise_time2,
    time_diff2,
    timeshift,
)
from .helpers.artifacts import artifact_key, display_artifact, get_or_render
from .helpers.catalog import by_station_id
from .helpers.epw_helper import load_epw_dataset
from .helpers.models import ChartArtifact
from .helpers.plotting import figure_to_bytes, subplots

CHARTS = (
    "Ground temperature", "Temperature distribution", "Wind distribution",
    "Illuminance availability", "Monthly degree days", "Violin plots",
    "Solar availability", "Daylight availability",
)
MONTH_DAYS = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
COLOURS = ("firebrick", "salmon", "darkorange", "orange", "gold", "yellow",
           "yellowgreen", "green", "olive", "cyan", "skyblue", "blue")


def _readonly(values: np.ndarray) -> np.ndarray:
    values = np.ascontiguousarray(values)
    values.setflags(write=False)
    return values


@dataclass(frozen=True)
class WeatherParameters:
    heating_base: float
    cooling_base: float
    conductivity: float
    density: int
    specific_heat: int


@dataclass(frozen=True)
class WeatherResult:
    annual_irradiation: float
    diffuse_fraction: float
    wind_energy: float
    total_hdd: float
    total_cdd: float
    temperature: np.ndarray
    relative_humidity: np.ndarray
    wind_speed: np.ndarray
    global_radiation: np.ndarray
    illuminance: np.ndarray
    daily_range: np.ndarray
    monthly_hdd: np.ndarray
    monthly_cdd: np.ndarray
    ground_temperature: np.ndarray
    sunrise: np.ndarray
    sunset: np.ndarray


def _climate_arrays(epw) -> tuple[np.ndarray, ...]:
    dataset = getattr(epw, "dataset", None)
    if dataset is not None:
        return (dataset.dry_bulb_temperature, dataset.relative_humidity,
                dataset.global_horizontal_radiation, dataset.diffuse_horizontal_radiation,
                dataset.wind_speed)
    frame = epw.dataframe
    return tuple(frame[column].to_numpy(dtype=float, copy=False) for column in (
        "Dry Bulb Temperature", "Relative Humidity", "Global Horizontal Radiation",
        "Diffuse Horizontal Radiation", "Wind Speed",
    ))


def dataset_cache_id(epw) -> str:
    """Identify the bytes actually analysed, preventing custom/test cache poisoning."""
    dataset = getattr(epw, "dataset", None)
    station_id = getattr(dataset, "station_id", None)
    if station_id:
        return station_id
    # Catalog datasets take the constant-time path above. This fallback is
    # intentionally value-based because custom DataFrames can be mutated; an
    # object-identity memo could then return a stale artifact key.
    digest = hashlib.sha256()
    digest.update(repr((epw.lat, epw.lng, epw.timezone)).encode())
    for values in _climate_arrays(epw):
        contiguous = np.ascontiguousarray(values)
        digest.update(contiguous.dtype.str.encode())
        digest.update(",".join(map(str, contiguous.shape)).encode())
        digest.update(contiguous.tobytes())
    return "custom:" + digest.hexdigest()[:20]


def calculate(epw, parameters: WeatherParameters, *, solar_timeshift=timeshift) -> WeatherResult:
    """Calculate all shared annual statistics without Streamlit or Matplotlib."""
    temperature, humidity, global_rad, diffuse_rad, wind = _climate_arrays(epw)
    if temperature.size != 8760:
        raise ValueError("Weather Analysis requires a non-leap full-year EPW (8,760 hours).")
    daily_mean = temperature.reshape(365, 24).mean(axis=1)
    daily_range = np.ptp(temperature.reshape(365, 24), axis=1)
    boundaries = np.concatenate(([0], np.cumsum(MONTH_DAYS)))
    heating = np.maximum(parameters.heating_base - daily_mean, 0)
    cooling = np.maximum(daily_mean - parameters.cooling_base, 0)
    monthly_hdd = np.add.reduceat(heating, boundaries[:-1])
    monthly_cdd = np.add.reduceat(cooling, boundaries[:-1])

    days = np.arange(1, 366)
    latitude = epw.lat * math.pi / 180
    declinations = declin_angle2(days)
    offsets = time_diff2(days, True, epw.lng, epw.timezone, solar_timeshift)
    sunset, sunrise = sunrise_time2(declinations, latitude, days)
    sunset, sunrise = np.minimum(24, sunset + offsets), np.maximum(1, sunrise + offsets)
    repeated_days = np.repeat(days, 24)
    repeated_declinations = np.repeat(declinations, 24)
    clock_hours = np.tile(np.arange(1, 25), 365) + np.repeat(offsets, 24)
    altitudes = solar_altitude2(repeated_days, clock_hours, latitude, repeated_declinations)
    valid = (altitudes > 0) & (global_rad > 0) & (diffuse_rad > 0)
    illuminance = np.zeros_like(global_rad, dtype=float)
    ibn = np.zeros_like(global_rad, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ibn[valid] = (global_rad[valid] - diffuse_rad[valid]) / np.sin(altitudes[valid])
        efficacy = LumEff2(False, repeated_days[valid], altitudes[valid],
                           diffuse_rad[valid], ibn[valid])
    illuminance[valid] = diffuse_rad[valid] * efficacy * 1e-3

    annual_mean = float(np.mean(temperature))
    amplitude = 0.5 * float(np.ptp(daily_mean))
    minimum_day = int(np.argmin(daily_mean)) + 1
    month_midpoints = np.cumsum(MONTH_DAYS) - MONTH_DAYS / 2
    ground = np.array([[Tground(
        annual_mean, amplitude, day, minimum_day, depth,
        parameters.conductivity, parameters.density, parameters.specific_heat,
    ) for depth in range(21)] for day in month_midpoints])
    total_global = float(np.sum(global_rad))
    return WeatherResult(
        total_global / 1000, float(np.sum(diffuse_rad) / total_global),
        float(np.sum(0.5 * 1.2 * wind ** 3 / 1000)), float(np.sum(heating)),
        float(np.sum(cooling)), _readonly(temperature), _readonly(humidity),
        _readonly(wind), _readonly(global_rad), _readonly(illuminance),
        _readonly(daily_range), _readonly(monthly_hdd), _readonly(monthly_cdd),
        _readonly(ground), _readonly(sunrise), _readonly(sunset),
    )


@st.cache_resource(ttl=24 * 60 * 60, max_entries=16, show_spinner=False)
def calculate_station(station_id: str, parameters: WeatherParameters,
                      solar_timeshift=timeshift) -> WeatherResult:
    """Share immutable annual statistics while users switch selected charts."""
    dataset = load_epw_dataset(by_station_id()[station_id])

    class DatasetView:
        pass

    view = DatasetView()
    view.dataset = dataset
    view.lat, view.lng, view.timezone = (
        dataset.latitude, dataset.longitude, dataset.timezone,
    )
    return calculate(view, parameters, solar_timeshift=solar_timeshift)


def _histogram(title: str, values: np.ndarray, xlabel: str, *, inverse=False):
    figure, axis = subplots(1, 1, figsize=(12, 6), tight_layout=True)
    bins = max(1, int(np.max(values)) - int(np.min(values)))
    if inverse:
        axis.hist(values, bins, histtype="stepfilled", color="red", cumulative=-1,
                  range=[1, max(1, float(np.max(values)))])
        axis.set_ylabel("cumulative counts")
    else:
        axis.hist(values, bins, alpha=.3, histtype="step", color="darkgray", lw=3)
        twin = axis.twinx()
        twin.hist(values, bins=bins, cumulative=True, histtype="step", color="red", lw=3)
        if "temperature" in title:
            twin.hist(values, bins=bins, cumulative=-1, histtype="step", color="blue", lw=3)
        twin.set_ylabel("cumulative counts")
        axis.set_ylabel("counts")
    axis.set(title=title, xlabel=xlabel)
    return figure


def render(result: WeatherResult, parameters: WeatherParameters, chart: str) -> ChartArtifact:
    """Construct and serialize exactly one selected Matplotlib figure."""
    width, height = ((800, 400) if chart in {"Solar availability", "Daylight availability"}
                     else (700, 350))
    if chart == "Ground temperature":
        figure, axis = subplots(1, 1, figsize=(12, 6), tight_layout=True)
        for month in range(12):
            axis.plot(result.ground_temperature[month], np.arange(21), lw=2,
                      c=COLOURS[11 - month])
        title = "Ground temperature profile"
        axis.set(title=title, xlabel="temperature, $^o$C", ylabel="depth below surface, m")
        axis.axis(ymin=20, ymax=0)
        axis.legend(MONTHS)
    elif chart == "Temperature distribution":
        title = "temperature frequency histogram"
        figure = _histogram(title, result.temperature, "temperature bins, $^o$C")
    elif chart == "Wind distribution":
        title = "wind speed frequency histogram"
        figure = _histogram(title, result.wind_speed, "wind speed bins, m/s")
    elif chart == "Illuminance availability":
        title = "inverse cumulative illuminance frequency histogram"
        figure = _histogram(title, result.illuminance, "illuminance bins, klux", inverse=True)
    elif chart == "Monthly degree days":
        title = "Monthly degree-days"
        figure, axis = subplots(1, 1, figsize=(12, 6), tight_layout=True)
        x = np.arange(1, 13)
        heating, cooling = axis.bar(x, result.monthly_hdd, color="red"), axis.bar(x, result.monthly_cdd, color="blue")
        axis.set(title=title, xlabel="Time, months", ylabel="Monthly degree days")
        axis.legend((heating[0], cooling[0]), ("Heating", "Cooling"), loc="best")
    elif chart == "Violin plots":
        title = "Violin Plots"
        figure, axes = subplots(2, 2, figsize=(12, 6), tight_layout=True)
        hours = np.concatenate(([0], np.cumsum(MONTH_DAYS) * 24))
        days = np.concatenate(([0], np.cumsum(MONTH_DAYS)))
        series = ((result.temperature, "Temperature", "Temperature, $^o$C", hours),
                  (result.relative_humidity, "Relative Humidity", "Relative Humidity, %", hours),
                  (result.daily_range, "Diurnal Temperature", "Temperature, $^o$C", days),
                  (result.wind_speed, "Wind Speed", "Wind Speed, m/s", hours))
        for axis, (values, name, ylabel, bounds) in zip(axes.flat, series):
            axis.violinplot([values[bounds[i]:bounds[i + 1]] for i in range(12)])
            axis.set(title=f"{name} Violin Plot", xlabel="Time, months", ylabel=ylabel)
    else:
        daylight = chart == "Daylight availability"
        title = "Daylight Availability Surface Plot" if daylight else "Solar Availability Surface Plot"
        values = result.illuminance if daylight else result.global_radiation
        label = ("diffuse horizontal illuminance, kLux" if daylight
                 else "Global horizontal solar irradiance, W/m²")
        figure, axis = subplots(1, 1, figsize=(12, 6), tight_layout=True)
        filled = axis.contourf(np.arange(1, 366), np.arange(24),
                               values.reshape(365, 24).T, 16, cmap="jet")
        figure.colorbar(filled, label=label)
        axis.set(title=title, xlabel="Time, days", ylabel="Time, hours")
        axis.plot(np.arange(1, 366), result.sunrise, c="red")
        axis.plot(np.arange(1, 366), result.sunset, c="red")
    image = figure_to_bytes(figure, "jpg", dpi=150)
    filename = "".join(c if c.isalnum() or c in "-_. " else "_" for c in title).strip()
    return ChartArtifact(image, "image/jpeg", f"{filename}.jpg", width, height)


def app(app, epw, ui, timeshift=timeshift):
    st.write("# " + app["title"])
    with st.sidebar.form(key="weather_analysis_controls"):
        parameters = WeatherParameters(
            st.slider("Heating Degree-day Base Temperature", 10.0, 18.0, 15.5, .5),
            st.slider("Cooling Degree-day Base Temperature", 14.0, 22.0, 18.0, .5),
            st.number_input("Soil Conductivity (W/(m.K))", .1, 3.0, 1.21),
            st.number_input("Soil Density (kg/m³)", 1000, 3000, 1960),
            st.number_input("Soil Specific Heat Capacity (J/(kg.K))", 500, 2000, 840),
        )
        st.form_submit_button(label="Apply Changes")
    try:
        if getattr(epw, "dataset", None) is not None:
            result = calculate_station(epw.dataset.station_id, parameters, timeshift)
        else:  # Compatibility for local/custom test EPWs outside the catalog.
            result = calculate(epw, parameters, solar_timeshift=timeshift)
    except ValueError as exc:
        st.error(str(exc))
        return
    st.write(f"Annual global horizontal solar irradiation: {result.annual_irradiation:1.2f}, kWh/m²")
    st.write(f"Annual solar diffuse fraction: {result.diffuse_fraction:1.3f}")
    st.write(f"Total annual wind kinetic energy flux: {result.wind_energy:1.2f}, kWh/m²")
    st.write(f"Total annual heating degree-days: {result.total_hdd:1.0f}")
    st.write(f"Total annual cooling degree-days: {result.total_cdd:1.0f}")
    chart = st.pills("Chart", CHARTS, default=CHARTS[0], key="weather_analysis_chart")
    key = artifact_key("weather-analysis", dataset_cache_id(epw), (parameters, chart))
    display_artifact(get_or_render(key, lambda: render(result, parameters, chart)))
