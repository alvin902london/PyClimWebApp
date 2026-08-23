from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np

from apps.ClimAnalFunctions import (
    PerezClearness2,
    Tground,
    cai,
    cai2,
    declin_angle,
    declin_angle2,
    g,
    g2,
    igbeta2,
    solar_altitude,
    solar_altitude2,
    time_diff,
    time_diff2,
    twetrh,
    twetrh2,
)
from apps.helpers.epw_helper import EPWHelper
from apps.SolarIrradiation_Aniso import _calculate_annual_irradiation
from apps.WeatherAnalysis import (
    MONTH_DAYS,
    WeatherParameters,
    calculate,
    dataset_cache_id,
)
from apps.WindRose import WindRoseParameters, calculate_wind_rose
from tests.test_streamlit_sessions import _annual_epw_bytes


def test_scalar_and_vector_solar_functions_match():
    days = np.array([1, 80, 172, 266, 355])
    declination = declin_angle2(days)
    expected_declination = np.array([declin_angle(int(day)) for day in days])
    np.testing.assert_allclose(declination, expected_declination)

    hours = np.array([8.0, 10.0, 12.0, 14.0, 16.0])
    latitude = math.radians(53.4)
    altitude = solar_altitude2(days, hours, latitude, declination)
    expected_altitude = np.array(
        [
            solar_altitude(int(day), float(hour), latitude, float(dec))
            for day, hour, dec in zip(days, hours, declination)
        ]
    )
    np.testing.assert_allclose(altitude, expected_altitude)

    vector_time = time_diff2(days, False, -1.5, 0, -0.5)
    scalar_time = np.array(
        [time_diff(int(day), False, -1.5, 0, -0.5) for day in days]
    )
    np.testing.assert_allclose(vector_time, scalar_time)

    wall_azimuth = math.radians(180)
    tilt = math.radians(45)
    solar_azimuth = np.full(5, math.radians(170))
    vector_cai = cai2(wall_azimuth, tilt, altitude, solar_azimuth)
    scalar_cai = np.array(
        [cai(wall_azimuth, tilt, float(alt), float(az)) for alt, az in zip(altitude, solar_azimuth)]
    )
    np.testing.assert_allclose(vector_cai, scalar_cai)


def test_numpy_error_policy_is_not_mutated():
    previous = np.geterr().copy()
    zeros = np.zeros(4)
    PerezClearness2(zeros, zeros, zeros)
    igbeta2(zeros, zeros, zeros, zeros, zeros, 0.0, False, False, 0.2)
    assert np.geterr() == previous


def test_vector_psychrometrics_match_legacy_tolerances():
    temperatures = np.array([-8.0, 5.0, 20.0, 35.0])
    humidity = np.array([30.0, 50.0, 70.0, 90.0])
    expected_g = np.array([g(t, rh) for t, rh in zip(temperatures, humidity)])
    np.testing.assert_allclose(g2(temperatures, humidity), expected_g, atol=1e-5)
    expected_wet = np.array([twetrh(t, rh, False) for t, rh in zip(temperatures, humidity)])
    np.testing.assert_allclose(twetrh2(temperatures, humidity, False), expected_wet)


def test_annual_irradiation_result_is_stable_and_read_only():
    radiation = np.zeros(8760)
    result = _calculate_annual_irradiation(
        radiation,
        radiation,
        53.4,
        -1.5,
        0.0,
        -0.5,
        False,
        False,
        0.2,
    )
    assert result.shape == (360,)
    assert not result.flags.writeable
    np.testing.assert_array_equal(result, np.zeros(360))


def test_vector_wind_rose_bins_match_expected_counts():
    result = calculate_wind_rose(
        np.array([0.0, 1.9, 3.2, 3.8]),
        np.array([0.0, 89.0, 180.0, 359.0]),
        np.array([-2.1, 5.9, 5.1, 10.0]),
        WindRoseParameters(sectors=8),
    )
    # Calm north is intentionally suppressed by the legacy chart semantics.
    assert result.speed_counts.sum() == 3
    assert result.speed_counts[1, 1] == 1
    assert result.speed_counts[3, 4] == 1
    assert result.speed_counts[3, 7] == 1
    assert not result.speed_counts.flags.writeable


def test_ground_temperature_matches_legacy_month_depth_loops():
    epw = object.__new__(EPWHelper)
    epw._read(_annual_epw_bytes())
    parameters = WeatherParameters(15.5, 18.0, 1.21, 1960, 840)
    result = calculate(epw, parameters)
    temperature = epw.dataframe["Dry Bulb Temperature"].to_numpy()
    daily_mean = temperature.reshape(365, 24).mean(axis=1)
    annual_mean = float(np.mean(temperature))
    amplitude = 0.5 * (float(np.max(daily_mean)) - float(np.min(daily_mean)))
    minimum_day = daily_mean.tolist().index(min(daily_mean)) + 1
    month_midpoints = np.cumsum(MONTH_DAYS) - MONTH_DAYS / 2
    expected = np.array([
        [Tground(annual_mean, amplitude, day, minimum_day, depth,
                 parameters.conductivity, parameters.density, parameters.specific_heat)
         for depth in range(21)]
        for day in month_midpoints
    ])
    np.testing.assert_allclose(result.ground_temperature, expected, atol=1e-12)


def test_custom_weather_cache_identity_depends_on_analysed_values():
    first = object.__new__(EPWHelper)
    second = object.__new__(EPWHelper)
    first._read(_annual_epw_bytes())
    second._read(_annual_epw_bytes())
    second.dataframe.loc[0, "Dry Bulb Temperature"] += 1
    assert dataset_cache_id(first) != dataset_cache_id(second)


def test_empty_dataset_station_id_falls_back_to_content_hash():
    epw = object.__new__(EPWHelper)
    epw._read(_annual_epw_bytes())
    frame = epw.dataframe
    epw.dataset = SimpleNamespace(
        station_id=None,
        dry_bulb_temperature=frame["Dry Bulb Temperature"].to_numpy(copy=False),
        relative_humidity=frame["Relative Humidity"].to_numpy(copy=False),
        global_horizontal_radiation=frame["Global Horizontal Radiation"].to_numpy(copy=False),
        diffuse_horizontal_radiation=frame["Diffuse Horizontal Radiation"].to_numpy(copy=False),
        wind_speed=frame["Wind Speed"].to_numpy(copy=False),
    )
    assert dataset_cache_id(epw).startswith("custom:")
