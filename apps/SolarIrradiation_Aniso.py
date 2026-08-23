##########################################################################################
# PyClim was developed by Prof. Darren Robinson (University of Sheffield, 2019).         #
# PyClim produces a range of graphs and statistics to support the analysis of climate    #
# data, to support architectural / engineering / technology students to develop their    #
# early-stage bioclimatic design concepts.                                               #
##########################################################################################

# This module creates solar irradiation surface plots, either for an isotropic or for an
# anisotropic sky.
# A prior version also calculated a quotient of the two, to demonstrate the importance of
# modelling anisotropy.

# imports the basic libraries
import math
from dataclasses import dataclass

import numpy as np
import streamlit as st

from .ClimAnalFunctions import (cai2, declin_angle2, groundref, igbeta2,
                                solar_altitude2, solar_azimuth2, time_diff2,
                                timeshift)
from .helpers.capacity import AnalysisCapacityError, heavy_analysis_slot
from .helpers.artifacts import artifact_key, display_artifact, get_or_render
from .helpers.models import ChartArtifact
from .helpers.plotting import figure_to_bytes, serialized_matplotlib, subplots
from .helpers.perf import timed

pi = math.pi


@dataclass(frozen=True)
class AnnualIrradiationParameters:
    timeshift: float
    isotropic: bool
    diffuse_only: bool
    ground_reflectance: float

##########################################################################################
# THIS SURFACE PLOT CALCULATION WOULD PROBABLY BE 'MUCH' QUICKER USING A GLOBAL RADIANCE
# DISTRIBUTION MODEL. THE DISTRIBUTION ONLY NEEDS TO BE CALCULATED ONCE. ONLY THE PATCH
# VIEW FACTORS NEED TO BE RE-CALCULATED. THIS WILL NEED A MECHANISM TO ESTIMATE THE VIEW
# FACTOR FOR CUTS THROUGH PATCHES FROM A PROGRESSIVELY TILTED PLANE.
##########################################################################################


def app(app, epw, ui, timeshift=timeshift, groundref=groundref):
    st.write("# " + app["title"])

    with st.sidebar.form("annual_irradiation_controls"):
        DiffuseOnly = st.checkbox(
            "DiffuseOnly", value=False,
            help="If TRUE then only diffuse irradiation is calculated; otherwise direct is also included",
        )
        isotropic = st.checkbox(
            "isotropic", value=False,
            help="If TRUE then simpler calculations are used for an isotropic sky",
        )
        groundref = st.number_input("groundref", 0.0, 1.0, groundref, 0.5)
        timeshift = st.slider(
            "Timeshift", -0.5, 0.5, timeshift, 0.5,
            help="This is to handle timing conventions relating to climate data collection",
        )
        st.form_submit_button("Apply changes")

    try:
        annualirrad_list = calculate_annual_irradiation(
            epw.dataframe["Global Horizontal Radiation"].to_numpy(),
            epw.dataframe["Diffuse Horizontal Radiation"].to_numpy(),
            epw.lat,
            epw.lng,
            epw.timezone,
            timeshift,
            isotropic,
            DiffuseOnly,
            groundref,
        )
    except AnalysisCapacityError as exc:
        st.warning(str(exc))
        return

    parameters = AnnualIrradiationParameters(timeshift, isotropic, DiffuseOnly, groundref)
    station_id = getattr(getattr(epw, "dataset", None), "station_id", epw.file_name.get("station_id", epw.file_name["file_url"]))
    artifact = get_or_render(
        artifact_key("annual_irradiation", station_id, parameters),
        lambda: render_annual_irradiation(annualirrad_list, isotropic),
    )
    display_artifact(artifact)


@st.cache_data(ttl=60 * 60, max_entries=128, show_spinner=False)
def calculate_annual_irradiation(
    global_list,
    diffuse_list,
    latitude,
    longitude,
    timezone,
    timeshift,
    isotropic,
    diffuse_only,
    ground_reflectance,
):
    """Calculate the annual irradiation grid without touching Matplotlib."""

    with heavy_analysis_slot(), timed("calculation", analysis="annual_irradiation"):
        return _calculate_annual_irradiation(
            global_list, diffuse_list, latitude, longitude, timezone, timeshift,
            isotropic, diffuse_only, ground_reflectance,
        )


def _calculate_annual_irradiation(
    global_list,
    diffuse_list,
    latitude,
    longitude,
    timezone,
    timeshift,
    isotropic,
    diffuse_only,
    ground_reflectance,
):
    lat = latitude * pi / 180
    day_list = np.array(range(1, 366))
    dec_list = declin_angle2(day_list)
    timediff_list = time_diff2(day_list, False, longitude, timezone, timeshift)
    day_list_repeat = np.repeat(day_list, 24)
    dec_list_repeat = np.repeat(dec_list, 24)
    hours = np.tile(np.array(range(1, 25)), 365)
    timediff_list_repeat = np.repeat(timediff_list, 24)
    jhour_x_time = np.add(hours, timediff_list_repeat)
    solalt_list = solar_altitude2(day_list_repeat, jhour_x_time, lat, dec_list_repeat)
    solaz_list = solar_azimuth2(
        day_list_repeat, jhour_x_time, lat, solalt_list, dec_list_repeat
    )

    tilt = 0
    wallaz = 0
    counter = 1
    annualirrad_list = np.empty(360)
    for i in range(360):
        cai_list = cai2(wallaz * pi / 180, tilt * pi / 180, solalt_list, solaz_list)
        igbeta_list = igbeta2(
            day_list_repeat,
            cai_list,
            global_list,
            diffuse_list,
            solalt_list,
            tilt * pi / 180,
            isotropic,
            diffuse_only,
            ground_reflectance,
        )
        annualirrad_list[i] = np.sum(igbeta_list)
        tilt = tilt + 10 if ((counter % 36) == 0) else tilt
        wallaz = wallaz + 10 if wallaz < 350 else 0
        counter += 1
    annualirrad_list.setflags(write=False)
    return annualirrad_list


@serialized_matplotlib
def render_annual_irradiation(annualirrad_list, isotropic):
    """Render a precomputed irradiation grid inside the Matplotlib lock."""

    xlist = np.linspace(0, 350, 36)
    ylist = np.linspace(0, 90, 10)
    x_grid, y_grid = np.meshgrid(xlist, ylist)
    values = np.asarray(annualirrad_list).reshape(10, 36) * 10**-6
    fig, ax = subplots(1, 1, figsize=(16, 8), tight_layout=True)
    contours = ax.contourf(x_grid, y_grid, values, 16, cmap="plasma", alpha=1.0)
    fig.colorbar(contours, label="Solar irradiation, MWh/m\u00b2")
    fig_title = (
        "Annual Solar Irradiation Surface Plot: Isotropic Sky"
        if isotropic
        else "Annual Solar Irradiation Surface Plot"
    )
    ax.set_title(fig_title)
    ax.set_xlabel("Collector azimuth, deg")
    ax.set_ylabel("Collector tilt, deg")
    return ChartArtifact(
        image_bytes=figure_to_bytes(fig, "jpg", dpi=150),
        mime_type="image/jpeg",
        filename=fig_title + ".jpg",
        display_width=800,
        display_height=400,
    )
