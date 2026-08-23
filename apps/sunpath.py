"""Stereographic sun path and shading-protractor artifact renderer."""

from __future__ import annotations

import math
from dataclasses import dataclass

import streamlit as st

from .ClimAnalFunctions import (
    declin_angle, solar_altitude, solar_azimuth, sunrise_time, time_diff,
)
from .helpers.artifacts import artifact_key, display_artifact, get_or_render
from .helpers.dataset_identity import dataset_identity
from .helpers.models import ChartArtifact
from .helpers.plotting import figure_to_bytes, serialized_matplotlib, subplots

PI = math.pi
SUNPATH_DAYS = (355, 325, 294, 264, 233, 202, 172, 141, 111, 80, 52, 21)
COLOURS = ("firebrick", "darkorange", "orange", "gold", "green", "cyan", "blue")
MONTHS = ("Dec", "Nov/Jan", "Oct/Feb", "Sep/Mar", "Aug/Apr", "Jul/May", "Jun")


@dataclass(frozen=True)
class SunPathParameters:
    latitude: float
    azimuth_increment: int
    horizontal_protractor: bool
    vertical_protractor: bool
    clock_time: bool
    wall_azimuth: int


@serialized_matplotlib
def render_sun_path(parameters: SunPathParameters) -> ChartArtifact:
    latitude = math.radians(parameters.latitude)
    hemisphere = "S" if latitude < 0 else "N"
    figure, axis = subplots(1, 1, figsize=(9, 9), tight_layout=True)

    for circle in range(90, 0, -10):
        circles_x, circles_y, spokes_x, spokes_y = [], [], [], []
        for orientation in range(0, 360 + parameters.azimuth_increment,
                                 parameters.azimuth_increment):
            circles_x.append(circle * math.sin(math.radians(orientation)))
            circles_y.append(circle * math.cos(math.radians(orientation)))
            if circle == 80:
                spokes_x.extend((90 * math.sin(math.radians(orientation)), 0.0))
                spokes_y.extend((90 * math.cos(math.radians(orientation)), 0.0))
            if circle == 90 and orientation < 360:
                axis.text(
                    95 * math.sin(math.radians(orientation)),
                    95 * math.cos(math.radians(orientation)),
                    str(orientation) + "$^o$", c="darkgray",
                    horizontalalignment="center", fontsize=8,
                )
        if circle < 90:
            axis.text(
                (circle + 1) * math.sin(math.radians(5)),
                (circle + 1) * math.cos(math.radians(orientation)),
                str(90 - circle) + "$^o$", c="darkgray",
                horizontalalignment="center", fontsize=8,
            )
        axis.plot(circles_x, circles_y, lw=1, color="darkgray")
        axis.plot(spokes_x, spokes_y, lw=1, color="darkgray")

    for month in range(1, 8):
        altitudes, azimuths, path_x, path_y = [], [], [], []
        position = 0
        day = SUNPATH_DAYS[month - 1]
        declination = declin_angle(day)
        sunset, sunrise = sunrise_time(declination, latitude, day)
        if sunset < 24:
            altitudes.append(math.degrees(solar_altitude(day, sunrise, latitude, declination)))
            azimuths.append(solar_azimuth(day, sunrise, latitude, math.radians(altitudes[0]), declination))
            path_x.append((90 - altitudes[0]) * math.sin(azimuths[0]))
            path_y.append((90 - altitudes[0]) * math.cos(azimuths[0]))
            for hour in range(math.ceil(sunrise), int(sunrise) + 2 * (12 - int(sunrise))):
                position += 1
                altitudes.append(math.degrees(solar_altitude(day, hour, latitude, declination)))
                azimuths.append(solar_azimuth(
                    day, hour, latitude, math.radians(altitudes[position]), declination,
                ))
                path_x.append((90 - altitudes[position]) * math.sin(azimuths[position]))
                path_y.append((90 - altitudes[position]) * math.cos(azimuths[position]))
            altitudes.append(math.degrees(solar_altitude(day, sunset, latitude, declination)))
            azimuths.append(solar_azimuth(
                day, sunset, latitude,
                solar_altitude(day, sunset, latitude, declination) * PI / 180,
                declination,
            ))
            path_x.append(90 * math.sin(azimuths[position + 1]))
            path_y.append(90 * math.cos(azimuths[position + 1]))
        else:
            for hour in range(25):
                altitudes.append(math.degrees(solar_altitude(day, hour, latitude, declination)))
                azimuths.append(solar_azimuth(
                    day, hour, latitude, math.radians(altitudes[position]), declination,
                ))
                path_x.append((90 - altitudes[position]) * math.sin(azimuths[position]))
                path_y.append((90 - altitudes[position]) * math.cos(azimuths[position]))
                position += 1
        axis.plot(
            path_x, path_y, c=COLOURS[7 - month], label=MONTHS[month - 1], marker="o",
        )

    for hour in range(25):
        curve_x, curve_y = [], []
        for day in range(1, 366):
            summer_day = 172 if hemisphere == "N" else 355
            if solar_altitude(summer_day, hour, latitude, declin_angle(summer_day)) > 0:
                equation = time_diff(day, True, 0, 0, 0) if parameters.clock_time else 0
                declination = declin_angle(day)
                altitude = solar_altitude(day, hour + equation, latitude, declination)
                if altitude > 0:
                    azimuth = solar_azimuth(day, hour + equation, latitude, altitude, declination)
                    curve_x.append((90 - math.degrees(altitude)) * math.sin(azimuth))
                    curve_y.append((90 - math.degrees(altitude)) * math.cos(azimuth))
        axis.plot(curve_x, curve_y, c="darkblue")

    if parameters.horizontal_protractor:
        for theta in range(10, 90, 10):
            protractor_x, protractor_y = [], []
            for orientation in range(parameters.wall_azimuth - 90,
                                     parameters.wall_azimuth + 100, 10):
                adjusted = math.degrees(math.atan(
                    math.tan(math.radians(theta))
                    * math.cos(math.radians(abs(orientation - parameters.wall_azimuth)))
                ))
                protractor_x.append((90 - adjusted) * math.sin(math.radians(orientation)))
                protractor_y.append((90 - adjusted) * math.cos(math.radians(orientation)))
            axis.plot(protractor_x, protractor_y, c="darkorange", lw=2, linestyle=":")
    if parameters.vertical_protractor:
        for orientation in range(parameters.wall_azimuth - 90,
                                 parameters.wall_azimuth + 100, 10):
            axis.plot(
                (90 * math.sin(math.radians(orientation)), 0.0),
                (90 * math.cos(math.radians(orientation)), 0.0),
                c="darkorange", lw=2, linestyle=":",
            )

    title = (
        "Stereographic sunpath diagram, for latitude: "
        + str(int(math.degrees(abs(latitude)))) + "$^o$" + hemisphere
    )
    axis.set_title(title, loc="center")
    axis.legend(loc="lower left", frameon=False)
    axis.axis("off")
    safe = "".join(c if c.isalnum() or c in "-_. " else "_" for c in title).strip()
    return ChartArtifact(
        figure_to_bytes(figure, "jpg", dpi=300), "image/jpeg", safe + ".jpg", 700, 700,
    )


def app(app, epw, ui):
    st.write("# " + app["title"])
    with st.sidebar.form(key="sunpath_lat"):
        latitude = st.number_input("Latitude", -90.0, 90.0, epw.lat)
        st.form_submit_button(label="Apply Change")
    azimuth_increment = st.sidebar.slider("Azimuth Increment", 1, 45, 10)
    horizontal = st.sidebar.checkbox("Horizontal Protractor", value=False)
    vertical = st.sidebar.checkbox("Vertical Protractor", value=False)
    clock_time = st.sidebar.checkbox("Clock Time", value=False)
    with st.sidebar.form(key="sunpath_wallaz"):
        wall_azimuth = st.number_input("Wall Azimuth", 0, 359, 185)
        st.form_submit_button(label="Apply Change")
    parameters = SunPathParameters(
        latitude, azimuth_increment, horizontal, vertical, clock_time, wall_azimuth,
    )
    artifact = get_or_render(
        artifact_key("sun_path", dataset_identity(epw), parameters),
        lambda: render_sun_path(parameters),
    )
    display_artifact(artifact)
