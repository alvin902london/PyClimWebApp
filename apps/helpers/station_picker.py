"""Bandwidth-bounded, session-safe weather-station selection UI."""

from __future__ import annotations

import inspect
import json
import os
from functools import lru_cache

import pydeck as pdk
import streamlit as st

from .catalog import by_station_id, load_catalog, map_records_by_station_id, sort_by_distance
from .location_names import COUNTRY_NAMES, STATE_NAMES
from .models import CatalogRecord
from .perf import emit, timed

DEFAULT_LATITUDE = 53.4
DEFAULT_LONGITUDE = -1.5
CARTO_VOYAGER = "https://basemaps.cartocdn.com/gl/voyager-gl-style/style.json"
MAPBOX_STREETS = "mapbox://styles/mapbox/streets-v11"

SEARCH_MODE_KEY = "station_picker_search_mode"
LATITUDE_KEY = "station_picker_latitude"
LONGITUDE_KEY = "station_picker_longitude"
APPLIED_LATITUDE_KEY = "station_picker_applied_latitude"
APPLIED_LONGITUDE_KEY = "station_picker_applied_longitude"
REGION_KEY = "station_picker_region"
COUNTRY_KEY = "station_picker_country"
STATE_KEY = "station_picker_state"
RESULT_KEY = "station_picker_result"
MAP_KEY = "station_picker_map"
ALL_LOCATIONS = "All"

NEAR_COORDINATES = "Near coordinates"
BROWSE_LOCATION = "Browse location"

SEARCH_MODE_CSS = """
<style>
div[data-testid="stButtonGroup"] [aria-label="Search mode"] {
    flex-wrap: nowrap !important;
}
div[data-testid="stButtonGroup"] [aria-label="Search mode"] > button {
    flex: 1 1 0 !important;
    min-width: 0 !important;
    padding-inline: 0.35rem !important;
    font-size: 0.875rem !important;
}
div[data-testid="stDeckGlJsonChart"] {
    cursor: grab;
}
div[data-testid="stDeckGlJsonChart"] div[style*="cursor: grab"],
div[data-testid="stDeckGlJsonChart"] canvas {
    cursor: grab !important;
}
div[data-testid="stDeckGlJsonChart"] div[style*="cursor: grabbing"] {
    cursor: grabbing !important;
}
div[data-testid="stDeckGlJsonChart"]:has(.deck-tooltip[style*="display: block"])
    div[style*="cursor:"],
div[data-testid="stDeckGlJsonChart"]:has(.deck-tooltip[style*="display: block"])
    canvas {
    cursor: pointer !important;
}
</style>
"""


@lru_cache(maxsize=32)
def _widget_parameters(widget) -> frozenset[str]:
    return frozenset(inspect.signature(widget).parameters)


def _stretch_kwargs(widget) -> dict:
    """Use the current width API while retaining Streamlit 1.37 test support."""
    if "width" in _widget_parameters(widget):
        return {"width": "stretch"}
    return {"use_container_width": True}


def _basemap_kwargs() -> dict:
    """Use Mapbox Streets when a dev/deployment token is configured."""
    token = (
        os.getenv("PYCLIM_MAPBOX_TOKEN", "").strip()
        or os.getenv("MAPBOX_API_KEY", "").strip()
    )
    if token:
        return {
            "map_provider": "mapbox", "map_style": MAPBOX_STREETS,
            "api_keys": {"mapbox": token},
        }
    return {"map_provider": "carto", "map_style": CARTO_VOYAGER}


@lru_cache(maxsize=1)
def default_station() -> CatalogRecord:
    return sort_by_distance(load_catalog(), DEFAULT_LATITUDE, DEFAULT_LONGITUDE)[0]


def selected_station() -> CatalogRecord:
    records = by_station_id()
    station_id = st.session_state.get("weather_station_id")
    if station_id not in records:
        station_id = default_station().station_id
        st.session_state["weather_station_id"] = station_id
    return records[station_id]


def _normalise(value: str) -> str:
    return " ".join(value.casefold().split())


@lru_cache(maxsize=1)
def _searchable_text() -> dict[str, str]:
    return {
        record.station_id: _normalise(" ".join(filter(None, (
            record.title, record.country, record.state, record.region,
        ))))
        for record in load_catalog()
    }


@lru_cache(maxsize=256)
def filter_stations(
    *, query: str = "", region: str | None = None,
    country: str | None = None, state: str | None = None,
    latitude: float | None = None, longitude: float | None = None,
    limit: int | None = None,
) -> tuple[CatalogRecord, ...]:
    """Filter the catalog on the server, optionally limiting returned records."""
    if limit is not None and limit < 1:
        raise ValueError("limit must be at least 1")
    needle = _normalise(query)
    records = tuple(
        record for record in load_catalog()
        if (not region or record.region == region)
        and (not country or record.country == country)
        and (not state or record.state == state)
        and (
            not needle
            or needle in _searchable_text()[record.station_id]
        )
    )
    if latitude is not None and longitude is not None:
        records = sort_by_distance(records, latitude, longitude)
    return records if limit is None else records[:limit]


@lru_cache(maxsize=128)
def hierarchy_choices(
    region: str | None = None, country: str | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Return dependent region, country, and state choices from the catalog."""
    catalog = load_catalog()
    regions = tuple(sorted({item.region for item in catalog}))
    countries = tuple(sorted({
        item.country for item in catalog if not region or item.region == region
    }))
    states = tuple(sorted({
        item.state for item in catalog
        if item.state and (not region or item.region == region)
        and (not country or item.country == country)
    }))
    return regions, countries, states


def _region_label(value: str) -> str:
    words = value.split("_")
    return " ".join(
        "WMO" if word == "wmo"
        else word if word == "and"
        else word.capitalize()
        for word in words
    )


def _code_label(value: str, names: dict[str, str]) -> str:
    name = names.get(value)
    return f"{value} ({name})" if name else value


@lru_cache(maxsize=4096)
def _label(record: CatalogRecord) -> str:
    state = STATE_NAMES.get(record.state, record.state) if record.state else None
    country = COUNTRY_NAMES.get(record.country, record.country)
    location = ", ".join(filter(None, (state, country)))
    return f"{record.title} ({location})" if location else record.title


def map_candidates(
    matches: tuple[CatalogRecord, ...], active: CatalogRecord,
) -> tuple[CatalogRecord, ...]:
    """Show every matching station except the separately rendered active marker."""
    return tuple(
        item for item in matches if item.station_id != active.station_id
    )


def station_id_from_map_event(
    event: dict, candidates: tuple[CatalogRecord, ...],
) -> str | None:
    objects = event.get("selection", {}).get("objects", {})
    selected = objects.get("station-candidates", [])
    if not selected:
        return None
    selected_id = selected[0].get("station_id")
    valid_ids = {item.station_id for item in candidates}
    return selected_id if selected_id in valid_ids else None


def _activate(station_id: str) -> bool:
    if station_id not in by_station_id():
        return False
    changed = st.session_state.get("weather_station_id") != station_id
    st.session_state["weather_station_id"] = station_id
    st.session_state[RESULT_KEY] = station_id
    return changed


def _activate_dropdown() -> None:
    station_id = st.session_state.get(RESULT_KEY)
    if station_id in by_station_id():
        _activate(station_id)


def _reset_search() -> None:
    """Restore coordinate defaults and the unfiltered catalog, not the station."""
    for key in (
        SEARCH_MODE_KEY, LATITUDE_KEY, LONGITUDE_KEY,
        APPLIED_LATITUDE_KEY, APPLIED_LONGITUDE_KEY,
        REGION_KEY, COUNTRY_KEY, STATE_KEY,
    ):
        st.session_state.pop(key, None)
    st.session_state[SEARCH_MODE_KEY] = NEAR_COORDINATES
    st.session_state[LATITUDE_KEY] = DEFAULT_LATITUDE
    st.session_state[LONGITUDE_KEY] = DEFAULT_LONGITUDE
    st.session_state[APPLIED_LATITUDE_KEY] = DEFAULT_LATITUDE
    st.session_state[APPLIED_LONGITUDE_KEY] = DEFAULT_LONGITUDE


def _region_changed() -> None:
    st.session_state.pop(COUNTRY_KEY, None)
    st.session_state.pop(STATE_KEY, None)


def _country_changed() -> None:
    st.session_state.pop(STATE_KEY, None)


def _search_mode_control() -> str:
    options = (NEAR_COORDINATES, BROWSE_LOCATION)
    st.session_state.setdefault(SEARCH_MODE_KEY, NEAR_COORDINATES)
    segmented_control = getattr(st, "segmented_control", None)
    if segmented_control is not None:
        html = getattr(st, "html", None)
        if html is not None:
            html(SEARCH_MODE_CSS)
        else:
            st.markdown(SEARCH_MODE_CSS, unsafe_allow_html=True)
        return segmented_control(
            "Search mode", options, key=SEARCH_MODE_KEY,
            selection_mode="single", label_visibility="collapsed",
            width="stretch",
        ) or NEAR_COORDINATES
    # Streamlit < 1.40 compatibility for local/offline test environments.
    return st.radio(
        "Search mode", options, key=SEARCH_MODE_KEY, horizontal=True,
        label_visibility="collapsed",
    )


def _coordinate_search() -> tuple[CatalogRecord, ...]:
    st.caption("Search by distance from target site")
    st.session_state.setdefault(LATITUDE_KEY, DEFAULT_LATITUDE)
    st.session_state.setdefault(LONGITUDE_KEY, DEFAULT_LONGITUDE)
    st.session_state.setdefault(APPLIED_LATITUDE_KEY, DEFAULT_LATITUDE)
    st.session_state.setdefault(APPLIED_LONGITUDE_KEY, DEFAULT_LONGITUDE)
    with st.form("station_picker_coordinate_form", border=False):
        st.number_input(
            "Latitude", min_value=-90.0, max_value=90.0,
            step=0.1, key=LATITUDE_KEY,
        )
        st.number_input(
            "Longitude", min_value=-180.0, max_value=180.0,
            step=0.1, key=LONGITUDE_KEY,
        )
        submitted = st.form_submit_button(
            "Find nearest weather data", type="primary",
            **_stretch_kwargs(st.form_submit_button),
        )
    if submitted:
        st.session_state[APPLIED_LATITUDE_KEY] = float(
            st.session_state[LATITUDE_KEY]
        )
        st.session_state[APPLIED_LONGITUDE_KEY] = float(
            st.session_state[LONGITUDE_KEY]
        )
    matches = filter_stations(
        latitude=float(st.session_state[APPLIED_LATITUDE_KEY]),
        longitude=float(st.session_state[APPLIED_LONGITUDE_KEY]),
    )
    if submitted and matches:
        _activate(matches[0].station_id)
    return matches


def _valid_widget_value(key: str, choices: tuple[str, ...]) -> str | None:
    value = st.session_state.get(key)
    if value not in choices:
        st.session_state.pop(key, None)
        return None
    return value


def _location_search() -> tuple[CatalogRecord, ...]:
    st.caption("Search hierarchically by region")
    regions, _, _ = hierarchy_choices()
    region_options = (ALL_LOCATIONS, *regions)
    region_choice = _valid_widget_value(REGION_KEY, region_options)
    st.selectbox(
        "Region", region_options, key=REGION_KEY,
        on_change=_region_changed,
        format_func=_region_label,
    )
    region_choice = st.session_state.get(REGION_KEY, ALL_LOCATIONS)
    region = None if region_choice == ALL_LOCATIONS else region_choice

    countries = hierarchy_choices(region)[1] if region else ()
    country_options = (ALL_LOCATIONS, *countries) if region else ()
    _valid_widget_value(COUNTRY_KEY, country_options)
    st.selectbox(
        "Country", country_options, key=COUNTRY_KEY,
        placeholder="Select a region first", disabled=not region,
        on_change=_country_changed,
        format_func=lambda value: _code_label(value, COUNTRY_NAMES),
    )
    country_choice = st.session_state.get(COUNTRY_KEY, ALL_LOCATIONS)
    country = None if country_choice == ALL_LOCATIONS else country_choice

    states = hierarchy_choices(region, country)[2] if country else ()
    state_options = (ALL_LOCATIONS, *states) if country and states else ()
    _valid_widget_value(STATE_KEY, state_options)
    st.selectbox(
        "State / province", state_options, key=STATE_KEY,
        placeholder=("No states / provinces" if country and not states
                     else "Select a country first"),
        disabled=not country or not states,
        format_func=lambda value: _code_label(value, STATE_NAMES),
    )
    state_choice = st.session_state.get(STATE_KEY, ALL_LOCATIONS)
    state = None if state_choice == ALL_LOCATIONS else state_choice
    return filter_stations(region=region, country=country, state=state)


def _render_search() -> tuple[CatalogRecord, ...]:
    with st.expander("Weather Data Search", expanded=False):
        mode = _search_mode_control()
        matches = (
            _coordinate_search() if mode == NEAR_COORDINATES
            else _location_search()
        )
        st.button(
            "Reset search", key="station_picker_reset_search",
            on_click=_reset_search, **_stretch_kwargs(st.button),
        )
    return matches


def _map(
    candidates: tuple[CatalogRecord, ...], active: CatalogRecord,
    height: int = 500,
) -> None:
    # Streamlit intentionally fades unselected objects to 40% opacity after a
    # pydeck selection. Give each active station a fresh widget identity so the
    # click is consumed by the app, then its visual selection state is cleared.
    map_widget_key = f"{MAP_KEY}:{active.station_id}"

    def select_from_map() -> None:
        event = st.session_state.get(map_widget_key) or {}
        station_id = station_id_from_map_event(event, candidates)
        if station_id:
            _activate(station_id)

    map_records = map_records_by_station_id()
    candidate_layer = pdk.Layer(
        "ScatterplotLayer", [map_records[item.station_id] for item in candidates],
        id="station-candidates", pickable=True, auto_highlight=False,
        radius_min_pixels=4, radius_max_pixels=10,
        get_position="[lon, lat]", get_fill_color=[220, 20, 20, 255],
        get_line_color=[120, 0, 0, 255], stroked=True,
        line_width_min_pixels=1, opacity=1.0,
    )
    active_layer = pdk.Layer(
        "ScatterplotLayer", [map_records[active.station_id]], id="active-station",
        pickable=True, radius_min_pixels=7, radius_max_pixels=13,
        get_position="[lon, lat]", get_fill_color=[0, 82, 255, 255],
        get_line_color=[0, 35, 130, 255], stroked=True,
        line_width_min_pixels=2, opacity=1.0,
    )
    deck_kwargs = {}
    if hasattr(pdk, "Widget"):
        deck_kwargs["widgets"] = [pdk.Widget("ZoomWidget", placement="top-left")]
    deck = pdk.Deck(
        layers=[candidate_layer, active_layer],
        initial_view_state=pdk.ViewState(
            latitude=active.latitude, longitude=active.longitude, zoom=3,
            min_zoom=1, max_zoom=18,
        ),
        tooltip={"html": "<b>{title}</b><br>Latitude: {lat}<br>Longitude: {lon}"},
        **_basemap_kwargs(),
        **deck_kwargs,
    )
    pretty_to_json = deck.to_json

    def compact_to_json() -> str:
        pretty = pretty_to_json()
        specification = json.loads(pretty)
        compact = json.dumps(specification, ensure_ascii=False, separators=(",", ":"))
        assert json.loads(compact) == specification
        return compact

    deck.to_json = compact_to_json
    chart_kwargs = _stretch_kwargs(st.pydeck_chart)
    chart_parameters = _widget_parameters(st.pydeck_chart)
    if "height" in chart_parameters:
        chart_kwargs["height"] = height
    if "on_select" in chart_parameters:
        chart_kwargs.update({
            "key": map_widget_key, "on_select": select_from_map,
            "selection_mode": "single-object",
        })
    with timed("station_picker_map", candidate_count=len(candidates)):
        st.pydeck_chart(deck, **chart_kwargs)


def render_sidebar_station_picker() -> CatalogRecord:
    """Render the one permanent picker and return its immediately active station."""
    with st.sidebar:
        matches = _render_search()
        active = selected_station()
        match_ids = {item.station_id for item in matches}
        if matches and active.station_id not in match_ids:
            _activate(matches[0].station_id)
            active = matches[0]

        if matches:
            if st.session_state.get(RESULT_KEY) != active.station_id:
                st.session_state[RESULT_KEY] = active.station_id
            records_by_id = {item.station_id: item for item in matches}
            st.selectbox(
                "Weather Data File List", tuple(records_by_id), key=RESULT_KEY,
                format_func=lambda station_id: _label(records_by_id[station_id]),
                on_change=_activate_dropdown,
                help="All matching weather stations (keyword search enabled).",
            )
            st.caption(f"{len(matches):,} stations found")
        else:
            st.session_state.pop(RESULT_KEY, None)
            st.selectbox(
                "Weather Data File List", (), index=None, disabled=True,
                placeholder="No matching stations",
                help="Reset or broaden the location search to recover.",
            )
            st.caption("0 stations found")
            st.info(
                "No stations match this location. Reset the search or choose a broader "
                "region; the active station remains selected."
            )

        active = selected_station()
        candidates = map_candidates(matches, active)
        emit("station_candidates", 0, candidate_count=len(candidates))
        _map(candidates, active, height=500)
        st.caption("🔴 Available weather data   🔵 Selected weather data")
    return active
