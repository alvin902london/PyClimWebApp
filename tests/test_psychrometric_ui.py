from pathlib import Path

from matplotlib.colors import to_hex
from streamlit.testing.v1 import AppTest

from apps.helpers.epw_helper import EPWHelper
from apps.helpers.ui_helper import UIHelper
from apps.psychros import MONTHLY_COLOURS
from tests.test_streamlit_sessions import _annual_epw_bytes, _menu


def test_original_monthly_palette_is_preserved():
    assert MONTHLY_COLOURS == (
        "firebrick", "salmon", "darkorange", "orange", "gold", "yellow",
        "yellowgreen", "green", "olive", "cyan", "skyblue", "blue",
    )


def test_submitted_picker_colour_reaches_chart_rendering(monkeypatch):
    annual = _annual_epw_bytes()
    monkeypatch.setattr(EPWHelper, "read_epw_f", lambda self, _url: self._read(annual))
    rendered_colours = []

    def capture_figure(self, figure, *args):
        rendered_colours.append([
            to_hex(facecolour)
            for collection in figure.axes[0].collections
            for facecolour in collection.get_facecolors()[:1]
        ])
        figure.clear()

    monkeypatch.setattr(UIHelper, "display_figure", capture_figure)
    session = AppTest.from_file(Path(__file__).parents[1] / "app.py").run(timeout=20)
    _menu(session).select("Psychrometric Analysis")
    session.run(timeout=30)

    rendered_colours.clear()
    session.color_picker[0].set_value("#D020D0")
    next(button for button in session.button if button.label == "Apply changes").click()
    session.run(timeout=30)

    assert not session.exception
    assert len(rendered_colours) == 2
    assert {to_hex(colour) for colour in MONTHLY_COLOURS}.issubset(rendered_colours[0])
    assert rendered_colours[1] == ["#d020d0"]
