#!/usr/bin/env python3
"""Validate and atomically regenerate the bundled EnergyPlus catalog."""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

SOURCE = "https://raw.githubusercontent.com/NREL/EnergyPlus/develop/weather/master.geojson"
LINK = re.compile(r"href=['\"]?([^'\" >]+)")
ALLOWED_HOST = "energyplus-weather.s3.amazonaws.com"


def station_id(epw_url: str) -> str:
    # 48 bits is ample for this catalog and encodes to eight browser-friendly chars.
    return base64.urlsafe_b64encode(hashlib.sha256(epw_url.encode("utf-8")).digest()[:6]).decode()


def _url(value: str) -> str:
    match = LINK.search(value or "")
    if not match:
        raise ValueError("Catalog entry has no downloadable URL")
    url = match.group(1)
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != ALLOWED_HOST:
        raise ValueError(f"Unapproved catalog URL: {url}")
    return url


def build(source: dict) -> list[dict]:
    records: list[dict] = []
    seen: set[str] = set()
    for feature in source.get("features", []):
        properties = feature.get("properties", {})
        coordinates = feature.get("geometry", {}).get("coordinates", [])
        if len(coordinates) != 2:
            raise ValueError("Catalog coordinate must be a longitude/latitude pair")
        epw_url = _url(properties.get("epw", ""))
        sid = station_id(epw_url)
        if sid in seen:
            raise ValueError(f"Duplicate station ID: {sid}")
        seen.add(sid)
        parts = urlparse(epw_url).path.strip("/").split("/")
        if len(parts) < 4:
            raise ValueError(f"Unexpected EnergyPlus path: {epw_url}")
        region, country = parts[0], parts[1]
        state = parts[2] if len(parts) >= 5 else None
        title = " ".join(re.split(r"_|\.", properties.get("title", parts[-1])))
        records.append({
            "station_id": sid, "region": region, "country": country,
            "state": state, "title": title, "epw_url": epw_url,
            "zip_url": _url(properties["all"]) if properties.get("all") else None,
            "longitude": float(coordinates[0]), "latitude": float(coordinates[1]),
        })
    return sorted(records, key=lambda item: (item["region"], item["country"],
                                             item["state"] or "", item["title"],
                                             item["station_id"]))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", help="Local master.geojson; downloads when omitted")
    parser.add_argument("--output", default="data/catalog.json.gz")
    args = parser.parse_args()
    if args.source:
        source = json.loads(Path(args.source).read_text())
    else:
        request = Request(SOURCE, headers={"User-Agent": "PyClim catalog refresh"})
        with urlopen(request, timeout=30) as response:
            source = json.load(response)
    payload = json.dumps(build(source), ensure_ascii=False, separators=(",", ":"),
                         sort_keys=True).encode("utf-8")
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=target.parent, prefix=target.name + ".")
    try:
        with os.fdopen(fd, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as zipped:
            zipped.write(payload)
        os.replace(temporary, target)
        target.chmod(0o644)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    print(f"Wrote {len(source.get('features', []))} stations to {target}")


if __name__ == "__main__":
    main()
