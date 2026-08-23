# Streamlit tests
# https://docs.streamlit.io/develop/api-reference/app-testing

import os

import streamlit.testing.v1

from apps.helpers.epw_helper import EPWHelper


def _epw_bytes() -> bytes:
    lines = ["LOCATION,Test City,State,GBR,Test,000000,53.4,-1.5,0,100"]
    for hour in range(1, 25):
        row = [0.0] * 35
        row[0:6] = [2020, 1, 1, hour, 60, "A"]
        row[6], row[8], row[9] = 10.0, 60.0, 101325.0
        row[13], row[15], row[20], row[21] = 250.0, 100.0, 180.0, 3.0
        lines.append(",".join(map(str, row)))
    return ("\n".join(lines) + "\n").encode()


def test_app(monkeypatch, path: str | None = None, timeout: int | None = None):
    monkeypatch.setattr(
        EPWHelper, "read_epw_f", lambda self, _url: self._read(_epw_bytes())
    )
    path = path or os.getenv("STREAMLIT_APP_PATH", "app.py")
    timeout = int(timeout or os.getenv('STREAMLIT_TEST_TIMEOUT', "60"))

    app_test = streamlit.testing.v1.AppTest.from_file(path)

    app_test.run(timeout=timeout)

    assert not app_test.exception
