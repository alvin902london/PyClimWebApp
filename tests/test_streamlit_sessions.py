from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from apps.helpers.epw_helper import EPWHelper
from test_app import _catalog, _epw_bytes


def test_ten_streamlit_session_states_remain_independent(monkeypatch):
    """Exercise independent reruns without sharing AppTest's global test runtime.

    Real rendering concurrency is covered by test_plotting_concurrency. Streamlit's
    in-process AppTest harness owns a process-global Runtime and is not safe to run
    concurrently from multiple Python threads.
    """
    monkeypatch.setattr(EPWHelper, "_get_db", staticmethod(_catalog))
    monkeypatch.setattr(
        EPWHelper, "_download_epw", staticmethod(lambda _url: _epw_bytes())
    )

    app_path = Path(__file__).parents[1] / "app.py"
    sessions = [AppTest.from_file(app_path).run(timeout=20) for _ in range(10)]
    selections = [
        "Sun Path and Shading Analysis" if index % 2 else "About"
        for index in range(len(sessions))
    ]
    for session, selection in zip(sessions, selections):
        session.selectbox[1].select(selection)

    completed = [session.run(timeout=30) for session in sessions]

    for session, selection in zip(completed, selections):
        assert not session.exception
        assert session.selectbox[1].value["title"] == selection
