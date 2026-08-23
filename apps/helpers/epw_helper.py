"""Safe, compact EPW download, parsing, and time filtering."""

from __future__ import annotations

import csv
import hashlib
import io
import operator
import zipfile
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd
import streamlit as st

from .cache import disk_cache, keyed_singleflight
from .catalog import by_epw_url
from .models import CatalogRecord, EPWDataset, TimeFilter
from .perf import timed

EPW_MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024
EPW_MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
EPW_DOWNLOAD_TIMEOUT_SECONDS = 30
EPW_DOWNLOAD_TTL_SECONDS = 7 * 24 * 60 * 60
EPW_ALLOWED_HOSTS = frozenset({
    "energyplus-weather.s3.amazonaws.com", "github.com", "raw.githubusercontent.com",
})

EPW_COLUMNS = (
    "Month", "Day", "Hour", "Dry Bulb Temperature", "Relative Humidity",
    "Global Horizontal Radiation", "Diffuse Horizontal Radiation",
    "Wind Direction", "Wind Speed",
)
EPW_USECOLS = (1, 2, 3, 6, 8, 13, 15, 20, 21)
EPW_ALL_COLUMNS = (
    "Year", "Month", "Day", "Hour", "Minute",
    "Data Source and Uncertainty Flags", "Dry Bulb Temperature",
    "Dew Point Temperature", "Relative Humidity", "Atmospheric Station Pressure",
    "Extraterrestrial Horizontal Radiation", "Extraterrestrial Direct Normal Radiation",
    "Horizontal Infrared Radiation Intensity", "Global Horizontal Radiation",
    "Direct Normal Radiation", "Diffuse Horizontal Radiation",
    "Global Horizontal Illuminance", "Direct Normal Illuminance",
    "Diffuse Horizontal Illuminance", "Zenith Luminance", "Wind Direction",
    "Wind Speed", "Total Sky Cover",
    "Opaque Sky Cover (used if Horizontal IR Intensity missing)", "Visibility",
    "Ceiling Height", "Present Weather Observation", "Present Weather Codes",
    "Precipitable Water", "Aerosol Optical Depth", "Snow Depth",
    "Days Since Last Snowfall", "Albedo", "Liquid Precipitation Depth",
    "Liquid Precipitation Quantity",
)


class EPWError(ValueError):
    """Raised when weather data cannot be downloaded or parsed safely."""


def _decode_epw_text(data: bytes) -> str:
    """Decode UTF-8 (including BOM) and legacy Windows-1252 EPWs once."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def _validate_remote_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in EPW_ALLOWED_HOSTS:
        raise EPWError("Weather data must come from an approved HTTPS source.")


def _download_limited(url: str, max_bytes: int = EPW_MAX_DOWNLOAD_BYTES) -> bytes:
    _validate_remote_url(url)
    request = Request(url, headers={"User-Agent": "PyClimWebApp/1.0"})
    try:
        with urlopen(request, timeout=EPW_DOWNLOAD_TIMEOUT_SECONDS) as response:
            _validate_remote_url(response.geturl())
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > max_bytes:
                raise EPWError("Weather data file exceeds the 10 MB limit.")
            chunks, downloaded = [], 0
            while chunk := response.read(64 * 1024):
                downloaded += len(chunk)
                if downloaded > max_bytes:
                    raise EPWError("Weather data file exceeds the 10 MB limit.")
                chunks.append(chunk)
            return b"".join(chunks)
    except EPWError:
        raise
    except (OSError, ValueError) as exc:
        raise EPWError("Unable to download the selected weather data.") from exc


def _extract_epw_zip(data: bytes, expected_epw_name: str) -> bytes:
    """Extract exactly the catalogue EPW member and reject bombs/traversal."""
    if len(data) > EPW_MAX_DOWNLOAD_BYTES:
        raise EPWError("Weather ZIP exceeds the 10 MB compressed size limit.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            candidates = []
            for member in archive.infolist():
                normalized = member.filename.replace("\\", "/")
                if normalized.startswith("/") or ".." in normalized.split("/"):
                    raise EPWError("Weather ZIP contains an unsafe member path.")
                if member.file_size > EPW_MAX_UNCOMPRESSED_BYTES:
                    raise EPWError("Weather EPW exceeds the 20 MB extracted size limit.")
                if normalized.rsplit("/", 1)[-1] == expected_epw_name:
                    candidates.append(member)
            if len(candidates) != 1:
                raise EPWError("Weather ZIP does not contain the expected EPW file.")
            member = candidates[0]
            if member.compress_size and member.file_size / member.compress_size > 100:
                raise EPWError("Weather ZIP has an unsafe compression ratio.")
            extracted = archive.read(member)
            if len(extracted) != member.file_size:
                raise EPWError("Weather ZIP member size does not match its metadata.")
            return extracted
    except EPWError:
        raise
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        raise EPWError("Weather ZIP is invalid.") from exc


_disk_cache = disk_cache


def _cached_download(url: str) -> bytes:
    key = "download:" + hashlib.sha256(url.encode()).hexdigest()
    cache = disk_cache()
    if cache is None:
        with timed("dataset_download", url=url):
            return _download_limited(url)
    cached = cache.get(key)
    if isinstance(cached, bytes):
        return cached
    with keyed_singleflight(key):
        cached = cache.get(key)
        if not isinstance(cached, bytes):
            with timed("dataset_download", url=url):
                cached = _download_limited(url)
            cache.set(key, cached, expire=EPW_DOWNLOAD_TTL_SECONDS)
        return cached


def download_catalog_record(record: CatalogRecord) -> bytes:
    if record.zip_url:
        try:
            zipped = _cached_download(record.zip_url)
        except EPWError:
            return _cached_download(record.epw_url)
        return _extract_epw_zip(zipped, record.epw_url.rsplit("/", 1)[-1])
    return _cached_download(record.epw_url)


def _scan_epw(text: str) -> tuple[dict[str, list[str]], int | None]:
    """Collect headers and climate offset together in one CSV pass."""
    headers: dict[str, list[str]] = {}
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=",", quotechar='"')
    for index, row in enumerate(reader):
        if row and row[0].isdigit():
            return headers, index
        if row:
            headers[row[0]] = row[1:]
    return headers, None


def _parse_epw(data: bytes) -> tuple[dict[str, list[str]], float, float, float, pd.DataFrame]:
    if not data:
        raise EPWError("The selected weather data file is empty.")
    try:
        text = _decode_epw_text(data)
        headers, first_climate_row = _scan_epw(text)
        if "LOCATION" not in headers or len(headers["LOCATION"]) < 8:
            raise EPWError("The weather data file has an invalid LOCATION header.")
        if first_climate_row is None:
            raise EPWError("The weather data file contains no climate observations.")
        location = headers["LOCATION"]
        frame = pd.read_csv(
            io.StringIO(text), skiprows=first_climate_row, header=None,
            names=EPW_ALL_COLUMNS, usecols=EPW_USECOLS,
        ).loc[:, EPW_COLUMNS]
        if frame.empty:
            raise EPWError("The weather data file contains no climate observations.")
        return headers, float(location[5]), float(location[6]), float(location[7]), frame
    except EPWError:
        raise
    except (UnicodeError, ValueError, IndexError, KeyError, pd.errors.ParserError) as exc:
        raise EPWError("The selected weather data file is invalid.") from exc


def dataset_to_dataframe(dataset: EPWDataset) -> pd.DataFrame:
    """Materialize a compatibility view only for DataFrame-based analyses."""
    return pd.DataFrame({
        "Month": dataset.month, "Day": dataset.day, "Hour": dataset.hour,
        "Dry Bulb Temperature": dataset.dry_bulb_temperature,
        "Relative Humidity": dataset.relative_humidity,
        "Global Horizontal Radiation": dataset.global_horizontal_radiation,
        "Diffuse Horizontal Radiation": dataset.diffuse_horizontal_radiation,
        "Wind Direction": dataset.wind_direction, "Wind Speed": dataset.wind_speed,
    }, copy=False)


@st.cache_resource(ttl=24 * 60 * 60, max_entries=16, show_spinner=False)
def load_epw_dataset(record: CatalogRecord) -> EPWDataset:
    """Share one immutable parsed dataset across sessions without copies."""
    raw = download_catalog_record(record)
    with timed("dataset_parse", station_id=record.station_id):
        headers, latitude, longitude, timezone, frame = _parse_epw(raw)
        return EPWDataset(
            station_id=record.station_id,
            metadata={key: tuple(value) for key, value in headers.items()},
            latitude=latitude, longitude=longitude, timezone=timezone,
            month=frame["Month"].to_numpy(copy=True), day=frame["Day"].to_numpy(copy=True),
            hour=frame["Hour"].to_numpy(copy=True),
            dry_bulb_temperature=frame["Dry Bulb Temperature"].to_numpy(copy=True),
            relative_humidity=frame["Relative Humidity"].to_numpy(copy=True),
            global_horizontal_radiation=frame["Global Horizontal Radiation"].to_numpy(copy=True),
            diffuse_horizontal_radiation=frame["Diffuse Horizontal Radiation"].to_numpy(copy=True),
            wind_direction=frame["Wind Direction"].to_numpy(copy=True),
            wind_speed=frame["Wind Speed"].to_numpy(copy=True),
        )


class EPWHelper:
    """Page-scoped view over an immutable shared EPW dataset."""

    def __init__(self):
        self.headers = {}
        self.dataframe = pd.DataFrame()
        self.dataset: EPWDataset | None = None
        self.lat = self.lng = self.timezone = None
        self.file_name = {}

    def read_epw_f(self, url: str) -> None:
        record = by_epw_url().get(url)
        if record is None:
            self._read(self._download_epw(url))
            return
        self.dataset = load_epw_dataset(record)
        self.headers = dict(self.dataset.metadata)
        self.lat, self.lng, self.timezone = (
            self.dataset.latitude, self.dataset.longitude, self.dataset.timezone,
        )
        self.dataframe = pd.DataFrame()

    @staticmethod
    def _download_epw(url: str) -> bytes:
        return _download_limited(url)

    def _read(self, data: bytes) -> None:
        self.headers, self.lat, self.lng, self.timezone, self.dataframe = _parse_epw(data)
        self.dataset = None

    def ensure_dataframe(self) -> pd.DataFrame:
        if self.dataframe.empty and self.dataset is not None:
            self.dataframe = dataset_to_dataframe(self.dataset)
        return self.dataframe

    def df_filter(self, file_title: str) -> None:
        values = {
            "start_month": 1, "start_day": 1, "end_month": 12,
            "end_day": 31, "start_hour": 1, "end_hour": 24,
        }
        for name in values:
            key = f"{file_title}_{name}"
            if key in st.session_state:
                selected = st.session_state[key]
                values[name] = selected["value"] if name.endswith("month") else selected
        self.time_filter = TimeFilter(**values)

        if self.dataset is not None:
            date = self.dataset.month * 32 + self.dataset.day
            start_date = self.time_filter.start_month * 32 + self.time_filter.start_day
            end_date = self.time_filter.end_month * 32 + self.time_filter.end_day
            date_mask = (
                (date >= start_date) & (date <= end_date)
                if end_date >= start_date else (date >= start_date) | (date <= end_date)
            )
            hour_mask = (
                (self.dataset.hour >= self.time_filter.start_hour)
                & (self.dataset.hour <= self.time_filter.end_hour)
                if self.time_filter.end_hour >= self.time_filter.start_hour
                else (self.dataset.hour >= self.time_filter.start_hour)
                | (self.dataset.hour <= self.time_filter.end_hour)
            )
            self.filter_mask = np.asarray(date_mask & hour_mask)
            self.filter_mask.setflags(write=False)
            if file_title == "psychros":
                self.ensure_dataframe()
                self.dataframe = self.dataframe.loc[self.filter_mask]
            return

        direction = (values["end_month"] > values["start_month"]) | (
            values["end_month"] == values["start_month"]
            and values["end_day"] >= values["start_day"]
        )
        ranges = (
            (self.dataframe["Month"] > values["start_month"]) | (
                (self.dataframe["Month"] == values["start_month"])
                & (self.dataframe["Day"] >= values["start_day"])
            ),
            (self.dataframe["Month"] < values["end_month"]) | (
                (self.dataframe["Month"] == values["end_month"])
                & (self.dataframe["Day"] <= values["end_day"])
            ),
        )
        self._df_filter_pipeline(direction, ranges)
        direction = values["end_hour"] >= values["start_hour"]
        ranges = (
            self.dataframe["Hour"] >= values["start_hour"],
            self.dataframe["Hour"] <= values["end_hour"],
        )
        self._df_filter_pipeline(direction, ranges)

    def _df_filter_pipeline(self, ordered: bool, ranges) -> None:
        combine = operator.__and__ if ordered else operator.__or__
        self.dataframe = self.dataframe.loc[combine(ranges[0], ranges[1])]
