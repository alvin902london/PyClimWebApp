from __future__ import annotations

import math

import numpy as np

from apps.ClimAnalFunctions import (
    PerezClearness2,
    cai,
    cai2,
    declin_angle,
    declin_angle2,
    igbeta2,
    solar_altitude,
    solar_altitude2,
    time_diff,
    time_diff2,
)
from apps.SolarIrradiation_Aniso import _calculate_annual_irradiation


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
