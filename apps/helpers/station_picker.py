"""Bandwidth-bounded, session-safe weather-station selection UI."""

from __future__ import annotations

from functools import lru_cache

import pydeck as pdk
import streamlit as st

from .catalog import by_station_id, load_catalog, sort_by_distance
from .models import CatalogRecord
from .perf import emit, timed

MAX_CANDIDATES = 100
DEFAULT_LATITUDE = 53.4
DEFAULT_LONGITUDE = -1.5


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


def filter_stations(
    *,
    query: str = "",
    region: str | None = None,
    country: str | None = None,
    state: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    limit: int = MAX_CANDIDATES,
) -> tuple[CatalogRecord, ...]:
    """Filter the shared catalog on the server and return a hard-capped result."""
    if limit < 1 or limit > MAX_CANDIDATES:
        raise ValueError(f"limit must be between 1 and {MAX_CANDIDATES}")
    needle = _normalise(query)
    records = tuple(
        record for record in load_catalog()
        if (not region or record.region == region)
        and (not country or record.country == country)
        and (not state or record.state == state)
        and (
            not needle
            or needle in _normalise(
                " ".join(filter(None, (
                    record.title, record.country, record.state, record.region,
                )))
            )
        )
    )
    if latitude is not None and longitude is not None:
        records = sort_by_distance(records, latitude, longitude)
    return records[:limit]


def _label(record: CatalogRecord) -> str:
    location = ", ".join(filter(None, (record.state, record.country)))
    return f"{record.title} ({location})" if location else record.title


def commit_pending_station() -> None:
    pending = st.session_state.get("station_picker_pending_id")
    if pending in by_station_id():
        st.session_state["weather_station_id"] = pending
    st.session_state.pop("station_picker_pending_id", None)


def cancel_pending_station() -> None:
    st.session_state.pop("station_picker_pending_id", None)


def station_id_from_map_event(event: dict, candidates: tuple[CatalogRecord, ...]) -> str | None:
    objects = event.get("selection", {}).get("objects", {})
    selected = objects.get("station-candidates", [])
    if not selected:
        return None
    selected_id = selected[0].get("station_id")
    return selected_id if selected_id in {item.station_id for item in candidates} else None


def _map(candidates: tuple[CatalogRecord, ...]) -> None:
    if not candidates:
        return
    candidate_by_id = {item.station_id: item for item in candidates}
    pending_id = st.session_state.get("station_picker_pending_id")
    if pending_id not in candidate_by_id:
        pending_id = candidates[0].station_id
        st.session_state["station_picker_pending_id"] = pending_id
    pending = candidate_by_id[pending_id]

    def select_from_map() -> None:
        event = st.session_state.get("station_picker_map") or {}
        station_id = station_id_from_map_event(event, candidates)
        if station_id:
            st.session_state["station_picker_pending_id"] = station_id
            st.session_state["station_picker_result"] = station_id

    candidate_layer = pdk.Layer(
        "ScatterplotLayer", [item.map_record() for item in candidates],
        id="station-candidates", pickable=True, auto_highlight=True,
        radius_min_pixels=4, radius_max_pixels=10,
        get_position="[lon, lat]", get_fill_color=[200, 27, 27],
    )
    pending_layer = pdk.Layer(
        "ScatterplotLayer", [pending.map_record()], id="pending-station",
        pickable=False, radius_min_pixels=7, radius_max_pixels=13,
        get_position="[lon, lat]", get_fill_color=[16, 12, 200],
    )
    deck = pdk.Deck(
        layers=[candidate_layer, pending_layer], map_provider="carto",
        map_style=pdk.map_styles.CARTO_LIGHT,
        initial_view_state=pdk.ViewState(
            latitude=pending.latitude, longitude=pending.longitude, zoom=3,
            min_zoom=1, max_zoom=18,
        ),
        tooltip={"html": "<b>{title}</b><br>{lat}, {lon}"},
    )
    with timed("station_picker_map", candidate_count=len(candidates)):
        st.pydeck_chart(
            deck, height=300, key="station_picker_map",
            on_select=select_from_map, selection_mode="single-object",
        )


@st.dialog("Change weather station", width="large", on_dismiss="ignore")
def station_picker_dialog() -> None:
    mode = st.pills(
        "Search method", ("Text / hierarchy", "Nearest coordinates"),
        default="Text / hierarchy", key="station_picker_mode",
    )
    query = st.text_input(
        "Station, city, country, or region", key="station_picker_query",
        placeholder="Start typing to narrow the catalog",
    )
    region = country = state = None
    latitude = longitude = None
    catalog = load_catalog()
    if mode == "Nearest coordinates":
        col1, col2 = st.columns(2)
        latitude = col1.number_input(
            "Latitude", -90.0, 90.0, DEFAULT_LATITUDE, 0.1,
            key="station_picker_latitude",
        )
        longitude = col2.number_input(
            "Longitude", -180.0, 180.0, DEFAULT_LONGITUDE, 0.1,
            key="station_picker_longitude",
        )
    else:
        regions = sorted({item.region for item in catalog})
        region_choice = st.selectbox("Region", ("All", *regions), key="station_picker_region")
        region = None if region_choice == "All" else region_choice
        countries = sorted({item.country for item in catalog if not region or item.region == region})
        country_choice = st.selectbox("Country", ("All", *countries), key="station_picker_country")
        country = None if country_choice == "All" else country_choice
        states = sorted({item.state for item in catalog if item.state and (not region or item.region == region) and (not country or item.country == country)})
        state_choice = st.selectbox("State / province", ("All", *states), key="station_picker_state")
        state = None if state_choice == "All" else state_choice

    candidates = filter_stations(
        query=query, region=region, country=country, state=state,
        latitude=latitude, longitude=longitude,
    )
    emit("station_candidates", 0, candidate_count=len(candidates))
    if not candidates:
        st.info("No matching stations. Broaden the search to continue.")
    else:
        candidate_by_id = {item.station_id: item for item in candidates}
        pending = st.session_state.get("station_picker_pending_id")
        index = next((i for i, item in enumerate(candidates) if item.station_id == pending), 0)
        chosen_id = st.selectbox(
            f"Results ({len(candidates)} of at most {MAX_CANDIDATES})",
            tuple(candidate_by_id), index=index,
            format_func=lambda station_id: _label(candidate_by_id[station_id]),
            key="station_picker_result",
        )
        st.session_state["station_picker_pending_id"] = chosen_id
        _map(candidates)

    use_col, cancel_col = st.columns(2)
    if use_col.button("Use station", type="primary", disabled=not candidates):
        commit_pending_station()
        st.rerun()
    if cancel_col.button("Cancel"):
        cancel_pending_station()
        st.rerun()


def station_summary() -> CatalogRecord:
    """Render only the committed station during ordinary app reruns."""
    record = selected_station()
    st.sidebar.markdown("#### Weather station")
    st.sidebar.write(_label(record))
    st.sidebar.caption(
        f"{record.latitude:.3f}, {record.longitude:.3f} · {record.region}"
    )
    if st.sidebar.button("Change weather station", key="change_weather_station"):
        st.session_state["station_picker_pending_id"] = record.station_id
        station_picker_dialog()
    return record
