##########################################################################################
# PyClim was developed by Prof. Darren Robinson (University of Sheffield, 2019).         #
# PyClim produces a range of graphs and statistics to support the analysis of climate    #
# data, to support architectural / engineering / technology students to develop their    #
# early-stage bioclimatic design concepts.                                               #
##########################################################################################

# This module creates a series of graphics / statistics: 1) temporal solar irradiance /
# maps, 2) violin plots of key synoptic variables, 3) Monthly degree-day bar charts,
# 4) inverse illuminance cumulative distribution function: determines light switch-off hours,
# 5) wind speed / temperature frequency histograms, 6) ground temperature profile.

# imports the basic libraries
import math

import numpy as np
import streamlit as st

from .ClimAnalFunctions import (LumEff2, Tground, declin_angle2, solar_altitude2,
                                sunrise_time2, time_diff2, timeshift)
from .helpers.plotting import subplots

pi = math.pi


def app(app, epw, ui, timeshift=timeshift):
    st.write("# " + app["title"])

    globaleff = False
    daynum_list = []
    # temp_list = []
    dailymeantemp_list = []
    # rh_list = []
    # global_list = []
    # diffuse_list = []
    # winspeed_list= []
    # windir_list = []
    temp_matrix = []
    winspeed_matrix = []
    tground_matrix = []
    depth_list = []
    Colour_list = []
    # Month_list=[]
    daytempprofile = []
    Diurnal_matrix = []
    rh_matrix = []
    SRtime_list = []
    SStime_list = []
    day_list = []
    dec_list = []
    illuminance_list = []

    MonthlyHDD_list = []
    MonthlyCDD_list = []

    with st.sidebar.form(key="weather_analysis_controls"):
        HDDbase = st.slider(
            "Heating Degree-day Base Temperature", 10.0, 18.0, 15.5, 0.5,
            help="Temperature below which heating is needed",
        )
        CDDbase = st.slider(
            "Cooling Degree-day Base Temperature", 14.0, 22.0, 18.0, 0.5,
            help="Temperature above which cooling is needed",
        )
        # Tground parameters
        Conductivity = st.number_input(
            "Soil Conductivity (W/(m.K))",
            0.1,
            3.0,
            1.21,
            help="Soil conductivity (W/(m.K)): ground temperature profile",
        )
        Density = st.number_input(
            "Soil Density (kg/m\u00b3)",
            1000,
            3000,
            1960,
            help="Soil density (kg/m\u00b3): ground temperature profile",
        )
        Cp = st.number_input(
            "Soil Specific Heat Capacity (J/(kg.K))",
            500,
            2000,
            840,
            help="Soil specific heat capacity (J/(kg.K)): ground temperature profile",
        )

        st.form_submit_button(label="Apply Changes")

    TotalHDD = 0
    TotalCDD = 0
    Rho = 1.2  # kg/m3
    WindKineticEnergy = 0
    AnnualIgh = 0
    DiffuseFraction = 0

    lat = epw.lat * pi / 180

    temp = epw.dataframe["Dry Bulb Temperature"].to_numpy(dtype=float)
    rh_values = epw.dataframe["Relative Humidity"].to_numpy(dtype=float)
    global_values = epw.dataframe["Global Horizontal Radiation"].to_numpy(dtype=float)
    diffuse_values = epw.dataframe["Diffuse Horizontal Radiation"].to_numpy(dtype=float)
    wind_values = epw.dataframe["Wind Speed"].to_numpy(dtype=float)
    temp_list, rh_list = temp.tolist(), rh_values.tolist()
    global_list, diffuse_list, winspeed_list = (
        global_values.tolist(), diffuse_values.tolist(), wind_values.tolist()
    )
    # windir_list = epw.dataframe['Wind Direction'].values.tolist()

    daynum_list = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    AnnualIgh = float(np.sum(global_values) / 1000)
    DiffuseFraction = float(np.sum(diffuse_values) / np.sum(global_values))
    annualmeantemp = float(np.mean(temp))
    WindKineticEnergy = float(np.sum(0.5 * Rho * wind_values**3 / 1000))

    hourly_temperature = temp.reshape(365, 24)
    daily_mean = hourly_temperature.mean(axis=1)
    daily_range = np.ptp(hourly_temperature, axis=1)
    days = np.arange(1, 366)
    declinations = declin_angle2(days)
    time_offsets = time_diff2(days, True, epw.lng, epw.timezone, timeshift)
    sunset, sunrise = sunrise_time2(declinations, lat, days)
    SStime_list = np.minimum(24, sunset + time_offsets).tolist()
    SRtime_list = np.maximum(1, sunrise + time_offsets).tolist()
    day_list, dec_list = days.tolist(), declinations.tolist()
    dailymeantemp_list = daily_mean.tolist()

    boundaries = np.cumsum([0] + daynum_list)
    hour_boundaries = boundaries * 24
    temp_matrix = [temp[hour_boundaries[i]:hour_boundaries[i + 1]].tolist() for i in range(12)]
    winspeed_matrix = [wind_values[hour_boundaries[i]:hour_boundaries[i + 1]].tolist() for i in range(12)]
    rh_matrix = [rh_values[hour_boundaries[i]:hour_boundaries[i + 1]].tolist() for i in range(12)]
    Diurnal_matrix = [daily_range[boundaries[i]:boundaries[i + 1]].tolist() for i in range(12)]

    heating = np.maximum(HDDbase - daily_mean, 0)
    cooling = np.maximum(daily_mean - CDDbase, 0)
    MonthlyHDD_list = [float(np.sum(heating[boundaries[i]:boundaries[i + 1]])) for i in range(12)]
    MonthlyCDD_list = [float(np.sum(cooling[boundaries[i]:boundaries[i + 1]])) for i in range(12)]
    TotalHDD, TotalCDD = float(np.sum(heating)), float(np.sum(cooling))

    repeated_days = np.repeat(days, 24)
    repeated_declinations = np.repeat(declinations, 24)
    clock_hours = np.tile(np.arange(1, 25), 365) + np.repeat(time_offsets, 24)
    solar_altitudes = solar_altitude2(repeated_days, clock_hours, lat, repeated_declinations)
    valid = (solar_altitudes > 0) & (global_values > 0) & (diffuse_values > 0)
    illuminance = np.zeros(8760)
    with np.errstate(divide="ignore", invalid="ignore"):
        ibn = np.zeros(8760)
        ibn[valid] = (global_values[valid] - diffuse_values[valid]) / np.sin(solar_altitudes[valid])
        efficacy = LumEff2(False, repeated_days[valid], solar_altitudes[valid],
                           diffuse_values[valid], ibn[valid])
    illuminance[valid] = diffuse_values[valid] * efficacy
    illuminance_list = (illuminance * 1e-3).tolist()

    # This part calculates ground temperature profiles.
    maxmeandaytemp = max(dailymeantemp_list)
    minmeandaytemp = min(dailymeantemp_list)
    t_offset = dailymeantemp_list.index(minmeandaytemp) + 1
    amplitude = 0.5 * (maxmeandaytemp - minmeandaytemp)

    cum_monthmeandaynum = 0
    for i in range(1, 13):
        tground_matrix.append([])
        cum_monthmeandaynum = cum_monthmeandaynum + daynum_list[i - 1]
        for depth in range(0, 21):
            # need to populate a 2D list here with temps for month and depth
            # t_mean,t_swing,t_month,t_ref,depth
            tground_matrix[i - 1].append(
                Tground(
                    annualmeantemp,
                    amplitude,
                    cum_monthmeandaynum - daynum_list[i - 1] / 2,
                    t_offset,
                    depth,
                    Conductivity,
                    Density,
                    Cp,
                )
            )
            if i == 1:
                depth_list.append(depth)

    # PRINT SUMMARY STATISTICS
    st.write(
        "Annual global horizontal solar irradiation: {0:1.2f}".format(AnnualIgh)
        + ", kWh/m\u00b2"
    )
    st.write("Annual solar diffuse fraction: {0:1.3f}".format(DiffuseFraction))
    st.write(
        "Total annual wind kinetic energy flux: {0:1.2f}".format(WindKineticEnergy)
        + ", kWh/m\u00b2"
    )
    st.write("Total annual heating degree-days: {0:1.0f}".format(TotalHDD))
    st.write("Total annual cooling degree-days: {0:1.0f}".format(TotalCDD))

    selected_chart = st.pills(
        "Chart",
        ["Ground temperature", "Temperature distribution", "Wind distribution",
         "Illuminance availability", "Monthly degree days", "Violin plots",
         "Solar availability", "Daylight availability"],
        default="Ground temperature",
        key="weather_analysis_chart",
    )

    Colour_list = [
        "firebrick",
        "salmon",
        "darkorange",
        "orange",
        "gold",
        "yellow",
        "yellowgreen",
        "green",
        "olive",
        "cyan",
        "skyblue",
        "blue",
    ]
    Month_list = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]

    fig_ground, ax_ground = subplots(1, 1, figsize=(12, 6), tight_layout=True)

    for month in range(1, 13):
        ax_ground.plot(
            tground_matrix[month - 1], depth_list, lw=2, c=Colour_list[11 - (month - 1)]
        )
    fig_title = "Ground temperature profile"
    ax_ground.set_title(fig_title)
    ax_ground.set_xlabel("temperature, " + "$^o$C")
    ax_ground.set_ylabel("depth below surface, m")

    ax_ground.axis(ymin=20.0, ymax=0.0)
    ax_ground.legend(Month_list)

    if selected_chart == "Ground temperature":
        ui.display_figure(fig_ground, fig_title, "jpg", 700, 350)

    # this plots histograms:
    fig_temp_hist, ax_temp_hist = subplots(1, 1, figsize=(12, 6), tight_layout=True)
    # plots a standard frequency distribution

    xrange = int(max(temp_list)) - int(min(temp_list))
    ax_temp_hist.hist(
        temp_list, xrange, alpha=0.3, histtype="step", color="darkgray", lw=3
    )

    # creates a y2 axis for the cumulative distribution
    ax_temp_hist2 = ax_temp_hist.twinx()
    ax_temp_hist2.hist(
        temp_list,
        bins=xrange,
        cumulative=True,
        alpha=1,
        histtype="step",
        color="red",
        lw=3,
    )
    ax_temp_hist2.hist(
        temp_list,
        bins=xrange,
        cumulative=-1,
        alpha=1,
        histtype="step",
        color="blue",
        lw=3,
    )

    fig_title = "temperature frequency histogram"
    ax_temp_hist.set_title(fig_title)
    ax_temp_hist.set_xlabel("temperature bins," + "$^o$C")
    ax_temp_hist.set_ylabel("counts [grey]")
    ax_temp_hist2.set_ylabel("cumulative counts [red / blue]")

    if selected_chart == "Temperature distribution":
        ui.display_figure(fig_temp_hist, fig_title, "jpg", 700, 350)

    fig_wind_hist, ax_wind_hist = subplots(1, 1, figsize=(12, 6), tight_layout=True)
    # plots a standard frequency distribution
    xrange = int(max(winspeed_list) - int(min(winspeed_list)))
    ax_wind_hist.hist(
        winspeed_list, xrange, alpha=0.3, histtype="step", color="darkgray", lw=3
    )
    # creates a y2 axis for the cumulative distribution
    ax_wind_hist2 = ax_wind_hist.twinx()
    ax_wind_hist2.hist(
        winspeed_list,
        bins=xrange,
        cumulative=True,
        alpha=1,
        histtype="step",
        color="red",
        lw=3,
    )
    # ax_wind_hist2.hist(winspeed_list, bins = xrange, cumulative=-1, alpha=1, histtype='step', color='blue', lw=3)

    fig_title = "wind speed frequency histogram"
    ax_wind_hist.set_title(fig_title)
    ax_wind_hist.set_xlabel("wind speed bins, m/s")
    ax_wind_hist.set_ylabel("counts [grey]")
    ax_wind_hist2.set_ylabel("cumulative counts [red]")

    if selected_chart == "Wind distribution":
        ui.display_figure(fig_wind_hist, fig_title, "jpg", 700, 350)

    # plots a decrementing illuminance histogram
    fig_illuminance, ax_illuminance = subplots(
        1, 1, figsize=(12, 6), tight_layout=True
    )
    xrange = int((max(illuminance_list) - int(min(illuminance_list))))
    ax_illuminance.hist(
        illuminance_list,
        xrange,
        alpha=1,
        histtype="stepfilled",
        color="red",
        cumulative=-1,
        range=[1, max(illuminance_list)],
    )
    fig_title = "inverse cumulative illuminance frequency histogram"
    ax_illuminance.set_title(fig_title)
    ax_illuminance.set_xlabel("illuminance bins, klux")
    ax_illuminance.set_ylabel("cumulative counts")

    if selected_chart == "Illuminance availability":
        ui.display_figure(fig_illuminance, fig_title, "jpg", 700, 350)
    # plots a degree-day histograms

    fig_monthly_degree, ax_monthly_degree = subplots(
        1, 1, figsize=(12, 6), tight_layout=True
    )
    xlist = np.linspace(1, 12, 12)
    y1 = ax_monthly_degree.bar(xlist, MonthlyHDD_list, alpha=1, color="red")
    y2 = ax_monthly_degree.bar(xlist, MonthlyCDD_list, alpha=1, color="blue")

    fig_title = "Monthly degree-days"
    ax_monthly_degree.set_title(fig_title)
    ax_monthly_degree.set_xlabel("Time, months")
    ax_monthly_degree.set_ylabel("Monthly degree days")
    ax_monthly_degree.legend((y1[0], y2[0]), ("Heating", "Cooling"), loc="best")

    if selected_chart == "Monthly degree days":
        ui.display_figure(fig_monthly_degree, fig_title, "jpg", 700, 350)

    # this plots violin plots:
    fig_violin, axes = subplots(2, 2, figsize=(12, 6), tight_layout=True)

    temp_data_to_plot = [
        temp_matrix[0],
        temp_matrix[1],
        temp_matrix[2],
        temp_matrix[3],
        temp_matrix[4],
        temp_matrix[5],
        temp_matrix[6],
        temp_matrix[7],
        temp_matrix[8],
        temp_matrix[9],
        temp_matrix[10],
        temp_matrix[11],
    ]
    axes[0, 0].violinplot(temp_data_to_plot)
    axes[0, 0].set_title("Temperature Violin Plot")
    axes[0, 0].set_xlabel("Time, months")
    axes[0, 0].set_ylabel("Temperature, " + "$^o$C")

    rh_data_to_plot = [
        rh_matrix[0],
        rh_matrix[1],
        rh_matrix[2],
        rh_matrix[3],
        rh_matrix[4],
        rh_matrix[5],
        rh_matrix[6],
        rh_matrix[7],
        rh_matrix[8],
        rh_matrix[9],
        rh_matrix[10],
        rh_matrix[11],
    ]
    axes[0, 1].violinplot(rh_data_to_plot)
    axes[0, 1].set_title("Relative Humidity Violin Plot")
    axes[0, 1].set_xlabel("Time, months")
    axes[0, 1].set_ylabel("Relative Humidity, %")

    diurnal_data_to_plot = [
        Diurnal_matrix[0],
        Diurnal_matrix[1],
        Diurnal_matrix[2],
        Diurnal_matrix[3],
        Diurnal_matrix[4],
        Diurnal_matrix[5],
        Diurnal_matrix[6],
        Diurnal_matrix[7],
        Diurnal_matrix[8],
        Diurnal_matrix[9],
        Diurnal_matrix[10],
        Diurnal_matrix[11],
    ]
    axes[1, 0].violinplot(diurnal_data_to_plot)
    axes[1, 0].set_title("Diurnal Temperature Violin Plot")
    axes[1, 0].set_xlabel("Time, months")
    axes[1, 0].set_ylabel("Temperature, " + "$^o$C")

    winspeed_data_to_plot = [
        winspeed_matrix[0],
        winspeed_matrix[1],
        winspeed_matrix[2],
        winspeed_matrix[3],
        winspeed_matrix[4],
        winspeed_matrix[5],
        winspeed_matrix[6],
        winspeed_matrix[7],
        winspeed_matrix[8],
        winspeed_matrix[9],
        winspeed_matrix[10],
        winspeed_matrix[11],
    ]
    axes[1, 1].violinplot(winspeed_data_to_plot)
    axes[1, 1].set_title("Wind Speed Violin Plot")
    axes[1, 1].set_xlabel("Time, months")
    axes[1, 1].set_ylabel("Wind Speed, m/s")

    fig_title = "Violin Plots"

    if selected_chart == "Violin plots":
        ui.display_figure(fig_violin, fig_title, "jpg", 700, 350)

    # This creates a 2D solar availability surface plot
    # NOTE: the chart is asymmetric because of the hour-centred convention.
    xlist = np.linspace(0, 23, 24)
    ylist = np.linspace(1, 365, 365)
    X, Y = np.meshgrid(xlist, ylist)
    fig_solar, ax_solar = subplots(1, 1, figsize=(12, 6), tight_layout=True)
    # this part converts the list into an array and reshapes it, to match the x,y dimensions
    Z = np.array(global_list)
    Z = Z.reshape(365, 24)
    cp = ax_solar.contourf(
        Y, X, Z, 16, cmap="jet"
    )  #'plasma', 'jet' and 'viridis' are also good cmaps
    fig_solar.colorbar(
        cp, label="Global horizontal solar irradiance, W/m\u00b2"
    )  # Adds a colorbar

    fig_title = "Solar Availability Surface Plot"
    ax_solar.set_title(fig_title)
    ax_solar.set_xlabel("Time, days")
    ax_solar.set_ylabel("Time, hours")

    ax_solar.plot(day_list, SRtime_list, c="red")
    ax_solar.plot(day_list, SStime_list, c="red")

    if selected_chart == "Solar availability":
        ui.display_figure(fig_solar, fig_title, "jpg", 800, 400)

    # This creates a 2D daylight availability surface plot
    # NOTE: the chart is asymmetric because of the hour-centred convention.
    xlist = np.linspace(0, 23, 24)
    ylist = np.linspace(1, 365, 365)
    X, Y = np.meshgrid(xlist, ylist)
    fig_daylight, ax_daylight = subplots(1, 1, figsize=(12, 6), tight_layout=True)
    # this part converts the list into an array and reshapes it, to match the x,y dimensions
    Z = np.array(illuminance_list)
    Z = Z.reshape(365, 24)
    cp = ax_daylight.contourf(
        Y, X, Z, 16, cmap="jet"
    )  #'plasma', 'jet' and 'viridis' are also good cmaps
    if not globaleff:
        fig_daylight.colorbar(
            cp, label="diffuse horizontal illuminance, kLux"
        )  # Adds a colorbar
    else:
        fig_daylight.colorbar(
            cp, label="global horizontal illuminance, kLux"
        )  # Adds a colorbar
    fig_title = "Daylight Availability Surface Plot"
    ax_daylight.set_title(fig_title)
    ax_daylight.set_xlabel("Time, days")
    ax_daylight.set_ylabel("Time, hours")

    ax_daylight.plot(day_list, SRtime_list, c="red")
    ax_daylight.plot(day_list, SStime_list, c="red")

    if selected_chart == "Daylight availability":
        ui.display_figure(fig_daylight, fig_title, "jpg", 800, 400)
