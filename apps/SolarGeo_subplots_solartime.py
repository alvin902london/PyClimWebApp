"""Solar-geometry subplots with deterministic artifact rendering."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import streamlit as st

from .ClimAnalFunctions import (
    cai2, daylength2, declin_angle2, solar_altitude2, solar_azimuth2,
    time_diff2, timeshift,
)
from .helpers.artifacts import artifact_key, display_artifact, get_or_render
from .helpers.dataset_identity import dataset_identity
from .helpers.models import ChartArtifact
from .helpers.plotting import figure_to_bytes, serialized_matplotlib, subplots


@dataclass(frozen=True)
class SolarGeometryParameters:
    latitude: float
    day: int
    wall_azimuth: int
    tilt: int
    longitude: float
    timezone: float
    timeshift: float


@serialized_matplotlib
def render_solar_geometry(parameters: SolarGeometryParameters) -> ChartArtifact:
    """Calculate, mutate, and serialize one complete Matplotlib transaction."""
    latitude = math.radians(parameters.latitude)
    wall_azimuth = math.radians(parameters.wall_azimuth)
    tilt = math.radians(parameters.tilt)
    days = np.arange(1, 365)
    declinations = declin_angle2(days)
    daylength = daylength2(declinations, latitude)
    time_difference = time_diff2(
        days, False, parameters.longitude, parameters.timezone, parameters.timeshift,
    )
    hours = np.arange(1, 24)
    chosen_declination = declin_angle2(np.asarray(parameters.day))
    altitudes = solar_altitude2(parameters.day, hours, latitude, chosen_declination)
    azimuths = solar_azimuth2(
        parameters.day, hours, latitude, altitudes, chosen_declination,
    )
    incidence = cai2(wall_azimuth, tilt, altitudes, azimuths)

    figure, axes = subplots(3, 2, figsize=(15, 10), tight_layout=True)
    axes[0, 0].plot(days.tolist(), declinations.tolist(), "b-")
    axes[0, 0].set_title("Daily declination angles")
    axes[0, 0].set_xlabel("time, Julian days")
    axes[0, 0].set_ylabel("declination angle, degrees")
    axes[0, 1].plot(days.tolist(), time_difference.tolist(), "y-")
    axes[0, 1].set_title("Daily clock-solar time difference")
    axes[0, 1].set_xlabel("time, Julian days")
    axes[0, 1].set_ylabel("time difference, hours")
    axes[1, 0].plot(days.tolist(), daylength.tolist(), "y-")
    axes[1, 0].set_title("Daily solar day length")
    axes[1, 0].set_xlabel("time, Julian days")
    axes[1, 0].set_ylabel("day length, hours")
    axes[1, 1].plot(hours.tolist(), np.degrees(altitudes).tolist(), "rx-")
    axes[1, 1].set_title(f"Hourly solar altitude angles for day {parameters.day}")
    axes[1, 1].set_xlabel("time, hours")
    axes[1, 1].set_ylabel("solar altitude angle, degrees")
    axes[2, 0].plot(hours.tolist(), np.degrees(azimuths).tolist(), "g-")
    axes[2, 0].set_title(f"Hourly solar azimuth angles for day {parameters.day}")
    axes[2, 0].set_xlabel("time, hours")
    axes[2, 0].set_ylabel("solar azimuth angle, degrees")
    axes[2, 1].plot(hours.tolist(), incidence.tolist(), "mo-")
    axes[2, 1].set_title(
        f"Hourly cosine of the angle of incidence for day {parameters.day}"
    )
    axes[2, 1].set_xlabel("time, hours")
    axes[2, 1].set_ylabel("CAI")
    title = "Solar Geometry Subplots"
    return ChartArtifact(
        figure_to_bytes(figure, "jpg", dpi=300), "image/jpeg", f"{title}.jpg",
        700, 700 / 15 * 10,
    )


def app(app, epw, ui, timeshift=timeshift):
    st.write("# " + app["title"])
    with st.sidebar.form(key="SolarGeo_subplots_solartime"):
        latitude = st.number_input(
            "Latitude", -90.0, 90.0, epw.lat,
            help="Whilst these charts can be informed by climate data (global coordinates), they can also be generated independently here manually",
        )
        st.form_submit_button(label="Apply Change")
    day = st.sidebar.slider("Julian Day Number", 1, 365, 172)
    wall_azimuth = st.sidebar.slider(
        "WallAz", 0, 359, 180,
        help="This is the orientation of the wall: receiving surface",
    )
    tilt = st.sidebar.slider(
        "Tilt", 0, 179, 90,
        help="This is the tilt of the wall: receiving surface (0 is flat facing up, 179 is flat almost facing down)",
    )
    parameters = SolarGeometryParameters(
        latitude, day, wall_azimuth, tilt, epw.lng, epw.timezone, timeshift,
    )
    artifact = get_or_render(
        artifact_key("solar_geometry", dataset_identity(epw), parameters),
        lambda: render_solar_geometry(parameters),
    )
    display_artifact(artifact)
