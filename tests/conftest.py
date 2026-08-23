from __future__ import annotations

import pytest


def make_epw_bytes(hours: int = 48) -> bytes:
    lines = ["LOCATION,Test City,State,GBR,Test,000000,53.4,-1.5,0,100"]
    for index in range(hours):
        day = index // 24 + 1
        hour = index % 24 + 1
        row = [0.0] * 35
        row[0:6] = [2020, 1, day, hour, 60, "A"]
        row[6] = 10.0 + index / 24
        row[7] = 5.0
        row[8] = 60.0
        row[9] = 101325.0
        row[13] = 250.0
        row[14] = 150.0
        row[15] = 100.0
        row[20] = float((index * 15) % 360)
        row[21] = 3.0
        lines.append(",".join(map(str, row)))
    return ("\n".join(lines) + "\n").encode()


@pytest.fixture
def epw_bytes() -> bytes:
    return make_epw_bytes()
