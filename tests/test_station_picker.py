from __future__ import annotations

import json

import pytest

from apps.helpers import station_picker
from apps.helpers.catalog import load_catalog


def test_candidate_results_are_server_filtered_and_hard_capped():
    candidates = station_picker.filter_stations()
    assert len(candidates) == station_picker.MAX_CANDIDATES
    with pytest.raises(ValueError):
        station_picker.filter_stations(limit=101)

    record = load_catalog()[500]
    matches = station_picker.filter_stations(
        query=record.title, region=record.region, country=record.country,
    )
    assert record in matches
    assert all(item.region == record.region and item.country == record.country for item in matches)


def test_candidate_browser_payload_stays_below_budget():
    candidates = station_picker.filter_stations()
    browser_fields = [item.map_record() for item in candidates]
    payload = json.dumps(browser_fields, separators=(",", ":")).encode()
    assert len(browser_fields) <= 100
    assert len(payload) < 50_000
    assert b"epw_url" not in payload and b"zip_url" not in payload


def test_commit_and_cancel_keep_committed_station_isolated(monkeypatch):
    first, second = load_catalog()[:2]
    state = {"weather_station_id": first.station_id,
             "station_picker_pending_id": second.station_id}
    monkeypatch.setattr(station_picker.st, "session_state", state)
    station_picker.cancel_pending_station()
    assert state["weather_station_id"] == first.station_id
    assert "station_picker_pending_id" not in state

    state["station_picker_pending_id"] = second.station_id
    station_picker.commit_pending_station()
    assert state["weather_station_id"] == second.station_id
    assert "station_picker_pending_id" not in state


def test_map_click_changes_only_the_pending_station():
    first, second = load_catalog()[:2]
    event = {"selection": {"objects": {"station-candidates": [
        {"station_id": second.station_id, "title": second.title},
    ]}}}
    assert station_picker.station_id_from_map_event(event, (first, second)) == second.station_id
    assert station_picker.station_id_from_map_event(event, (first,)) is None
