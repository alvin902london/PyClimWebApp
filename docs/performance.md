# Performance overhaul

PyClim targets a single Streamlit 1.61.1 process on a 1–2 core, 1 GB server.
Set `PYCLIM_PERF_LOG=1` for structured JSON log events covering catalog load,
download, parse, chart render, and total rerun time. The optional Playwright suite
in `benchmarks/browser_performance.py` records page readiness, interaction
latency, HTTP transfer size, WebSocket bytes, and ten-session p95 latency.

## Reproducible baseline

Measurements captured before this refactor on the target profile:

| Scenario | Baseline |
| --- | ---: |
| Initial load | ~3.9 s |
| Map specification | ~1.06 MB |
| Weather Analysis server time | ~1.3 s |
| Weather Analysis markup | ~6.4 MB |
| Other charts | ~0.2–1.0 s |

## Implemented measurements and payload checks

The catalog snapshot contains 3,034 stations and is 145 KB gzip-compressed. The
complete compact Deck specification is 283 KB in the deterministic payload check,
down from 1.06 MB. It contains station ID, concise title, latitude, and longitude;
EPW and ZIP URLs never reach the browser. Chart figures are serialized once at
150 DPI, displayed as bytes, and reused by the no-rerun download button instead
of appearing twice in base64 HTML.

Local verification on 2026-08-23 with Python 3.12.11 recorded a 1.44 s cold
process/import start and 89–107 ms warm About reruns. A real 8,760-row EnergyPlus
ZIP took 1.235 s for cold download, validation, extraction, and parsing, then
0.3 ms from the parsed cache. The representative annual-irradiation artifact was
62 KB and Wind Rose was 119 KB. These are development-machine checks; the
deployed browser benchmark remains the authority for target-host p95 latency.

Run the verification suite under the declared runtime:

```sh
python -m pytest -q
python scripts/refresh_catalog.py --source master.geojson
python benchmarks/browser_performance.py
```

Production latency numbers depend on host CPU and network and should be appended
from the browser benchmark on the deployed 1 GB host. Acceptance budgets are:
navigation under 200 ms, cached data/charts under 500 ms, normal uncached work
under 1.5 s, payloads under 750 KB (charts target 500 KB), and ten cached sessions
with p95 below one second.

## Cache configuration

`PYCLIM_CACHE_DIR` selects the concurrency-safe disk cache directory;
`PYCLIM_DISK_CACHE_MB` defaults to 512. Downloads expire after seven days,
parsed immutable datasets after 24 hours with at most 16 entries. The systemd
unit uses `CacheDirectory=pyclim`, which creates `/var/cache/pyclim` safely.
