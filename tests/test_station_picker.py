from __future__ import annotations

import inspect
import json

import pytest

from apps.helpers import station_picker
from apps.helpers.catalog import load_catalog


def test_dropdown_results_are_server_filtered_without_map_cap():
    candidates = station_picker.filter_stations()
    assert candidates == load_catalog()
    assert len(candidates) > 100

    record = load_catalog()[500]
    matches = station_picker.filter_stations(
        query=record.title, region=record.region, country=record.country,
    )
    assert record in matches
    assert all(
        item.region == record.region and item.country == record.country
        for item in matches
    )

    assert len(station_picker.filter_stations(limit=100)) == 100
    with pytest.raises(ValueError):
        station_picker.filter_stations(limit=0)


def test_text_hierarchy_coordinates_and_no_result_filtering():
    record = next(item for item in load_catalog() if item.state)
    assert record in station_picker.filter_stations(
        query=record.title, region=record.region, country=record.country,
        state=record.state,
    )
    nearest = station_picker.filter_stations(
        latitude=record.latitude, longitude=record.longitude,
    )
    assert nearest[0] == record
    assert station_picker.filter_stations(query="no-such-pyclim-station-xyz") == ()


def test_hierarchy_choices_are_dependent():
    record = next(item for item in load_catalog() if item.state)
    regions, countries, states = station_picker.hierarchy_choices(
        record.region, record.country
    )
    assert record.region in regions
    assert record.country in countries
    assert record.state in states
    assert all(
        item.region == record.region for item in load_catalog()
        if item.country in countries
    )
    assert all(
        item.region == record.region and item.country == record.country
        for item in load_catalog() if item.state in states
    )


def test_hierarchy_and_station_labels_restore_human_readable_names():
    usa = next(item for item in load_catalog() if item.country == "USA" and item.state)
    assert station_picker._region_label(
        "north_and_central_america_wmo_region_4"
    ) == "North and Central America WMO Region 4"
    assert station_picker._code_label("USA", station_picker.COUNTRY_NAMES) == (
        "USA (United States)"
    )
    assert "United States" in station_picker._label(usa)
    assert station_picker.STATE_NAMES[usa.state] in station_picker._label(usa)
    assert station_picker.ALL_LOCATIONS == "All"


def test_map_payload_contains_all_matches_compactly_and_includes_active_station():
    matches = station_picker.filter_stations(
        latitude=station_picker.DEFAULT_LATITUDE,
        longitude=station_picker.DEFAULT_LONGITUDE,
    )
    active = matches[150]
    candidates = station_picker.map_candidates(matches, active)
    browser_fields = [item.map_record() for item in (*candidates, active)]
    payload = json.dumps(browser_fields, separators=(",", ":")).encode()

    assert len(candidates) == len(matches) - 1
    assert len(browser_fields) == len(matches)
    assert active not in candidates
    assert len(payload) < 350_000
    assert b"epw_url" not in payload and b"zip_url" not in payload


def test_full_deck_spec_is_semantically_compacted_below_300kb(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        station_picker.st, "pydeck_chart",
        lambda deck, **kwargs: captured.update(deck=deck, kwargs=kwargs),
    )
    records = load_catalog()
    station_picker._map(records[1:], records[0])
    compact = captured["deck"].to_json()
    specification = json.loads(compact)

    assert len(compact.encode()) < 300_000
    assert "epw_url" not in compact and "zip_url" not in compact
    station_count = sum(
        len(layer.get("data", [])) for layer in specification["layers"]
    )
    assert station_count == 3_034


def test_permanent_sidebar_has_required_controls_and_map_configuration():
    search_source = inspect.getsource(station_picker._render_search)
    coordinate_source = inspect.getsource(station_picker._coordinate_search)
    location_source = inspect.getsource(station_picker._location_search)
    renderer_source = inspect.getsource(station_picker.render_sidebar_station_picker)
    map_source = inspect.getsource(station_picker._map)

    assert "Weather Data Search" in search_source
    assert "Search by distance from target site" in coordinate_source
    assert "Search hierarchically by region" in location_source
    assert "expanded=False" in search_source
    assert "Reset search" in search_source
    assert 'width="stretch"' in inspect.getsource(
        station_picker._search_mode_control
    )
    assert "flex-wrap: nowrap" in station_picker.SEARCH_MODE_CSS
    assert "padding-inline: 0.35rem" in station_picker.SEARCH_MODE_CSS
    assert "cursor: grab" in station_picker.SEARCH_MODE_CSS
    assert "cursor: grabbing" in station_picker.SEARCH_MODE_CSS
    assert '.deck-tooltip[style*="display: block"]' in station_picker.SEARCH_MODE_CSS
    assert "cursor: pointer" in station_picker.SEARCH_MODE_CSS
    assert "[220, 20, 20, 255]" in map_source
    assert "[0, 82, 255, 255]" in map_source
    assert "Find nearest weather data" in coordinate_source
    for label in ("Region", "Country", "State / province"):
        assert label in location_source
    assert "Weather Data File List" in renderer_source
    assert "height=500" in renderer_source
    assert "on_change=_activate_dropdown" in renderer_source
    assert "ZoomWidget" in map_source
    assert "station-candidates" in map_source
    assert "active-station" in map_source
    assert "auto_highlight=False" in map_source
    assert 'f"{MAP_KEY}:{active.station_id}"' in map_source
    assert station_picker.CARTO_VOYAGER.endswith("voyager-gl-style/style.json")
    assert not hasattr(station_picker, "station_picker_dialog")
    assert not hasattr(station_picker, "embedded_station_picker")


def test_mapbox_streets_is_opt_in_with_token_and_carto_is_fallback(monkeypatch):
    monkeypatch.delenv("PYCLIM_MAPBOX_TOKEN", raising=False)
    monkeypatch.delenv("MAPBOX_API_KEY", raising=False)
    assert station_picker._basemap_kwargs() == {
        "map_provider": "carto", "map_style": station_picker.CARTO_VOYAGER,
    }

    monkeypatch.setenv("PYCLIM_MAPBOX_TOKEN", "pk.test-token")
    assert station_picker._basemap_kwargs() == {
        "map_provider": "mapbox", "map_style": station_picker.MAPBOX_STREETS,
        "api_keys": {"mapbox": "pk.test-token"},
    }


def test_selection_is_immediate_and_reset_preserves_active_station(monkeypatch):
    first, second = load_catalog()[:2]
    state = {
        "weather_station_id": first.station_id,
        station_picker.RESULT_KEY: second.station_id,
        station_picker.SEARCH_MODE_KEY: station_picker.BROWSE_LOCATION,
        station_picker.REGION_KEY: second.region,
    }
    monkeypatch.setattr(station_picker.st, "session_state", state)

    station_picker._activate_dropdown()
    assert state["weather_station_id"] == second.station_id

    station_picker._reset_search()
    assert state["weather_station_id"] == second.station_id
    assert state[station_picker.SEARCH_MODE_KEY] == station_picker.NEAR_COORDINATES
    assert state[station_picker.LATITUDE_KEY] == station_picker.DEFAULT_LATITUDE
    assert state[station_picker.LONGITUDE_KEY] == station_picker.DEFAULT_LONGITUDE
    assert station_picker.REGION_KEY not in state


def test_map_event_parsing_accepts_only_rendered_candidates():
    first, second = load_catalog()[:2]
    event = {"selection": {"objects": {"station-candidates": [
        {"station_id": second.station_id, "title": second.title},
    ]}}}
    assert station_picker.station_id_from_map_event(event, (first, second)) == second.station_id
    assert station_picker.station_id_from_map_event(event, (first,)) is None
