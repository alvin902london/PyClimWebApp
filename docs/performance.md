# Bandwidth and memory performance

PyClim targets one Streamlit 1.61.1 process behind nginx on a 2 GB Lightsail
instance. Set `PYCLIM_PERF_LOG=1` to emit JSON events for catalog, download,
parse, calculation/render stages, chart bytes, station candidate counts, rerun
duration, RSS/peak RSS, and disk-cache size/count. Process gauges are rate-limited
to one sample per 30 seconds.

## Reproducible baseline

Measurements before the bandwidth pass (2026-08-23):

| Scenario | Baseline |
| --- | ---: |
| Ordinary analysis rerun | 380–385 KB before HTTP assets |
| Recurring station map | 238 KB |
| Repeated single session | approximately 246 MB RSS |
| Ten retained test sessions | approximately 279 MB RSS |
| Weather figures constructed per rerun | 8 |

## Local result

The station catalog and map are now absent from ordinary reruns. The on-demand
picker serializes no more than 100 URL-free records. Deterministic candidate JSON
is 8,757 bytes (2,690 bytes gzip), and a real browser picker update was 28,632
uncompressed WebSocket bytes, both below the 50 KB picker budget.

A warm local Chromium run against Streamlit directly (without nginx compression)
recorded 4,975 WebSocket bytes and 21,685 media bytes for a chart change. The
same browser transferred only 97,720 media bytes across 30 alternating chart
reruns because content-addressed images were reused. The measured server RSS was
209,682,432 bytes after five reruns and 199,131,136 bytes after thirty (no growth).
This models roughly 5 MB of application messages for 1,000 comparable reruns,
plus one-time chart media, comfortably below the 200 MB transfer objective.

All eight Weather Analysis artifacts were measured independently:

| Chart | Bytes |
| --- | ---: |
| Ground temperature | 44,880 |
| Temperature distribution | 69,749 |
| Wind distribution | 47,636 |
| Illuminance availability | 46,763 |
| Monthly degree days | 73,924 |
| Violin plots | 118,978 |
| Solar availability | 74,337 |
| Daylight availability | 95,759 |

The largest is 119 KB, below both the 500 KB hard target and 250 KB preference.
Weather shared calculation took 1.31 ms on the development machine; only the
selected figure is constructed, and final artifacts are cached by station,
committed parameters, selected chart, and renderer version.

A ten-context local Chromium stress run left the Streamlit process at 205 MB RSS.
Its browser-side p95 latency exceeded the one-second production target while ten
Chromium contexts competed on the development host, so production concurrency
latency remains a required Lightsail gate rather than a claimed pass.

## Running measurements

Install Playwright and Chromium, start the app, and run:

```sh
PYCLIM_BENCHMARK_URL=http://localhost:8502 \
PYCLIM_BENCHMARK_PID=$(pgrep -f 'streamlit run app.py') \
python benchmarks/browser_performance.py
```

The suite uses the current `Page:` control and reports encoded HTTP content
lengths, received/sent WebSocket frames, media transfer, station-picker size,
reconnect latency, thirty repeated reruns, RSS growth, and ten-session p95.
Run it through nginx on Lightsail: direct Streamlit measurements do not exercise
WebSocket compression or immutable nginx cache headers.

## Production acceptance gate

Before public traffic, append the Lightsail results here and verify:

- ordinary application messages below 40 KB uncompressed (15 KB compressed target);
- picker messages below 50 KB and no more than 100 candidates;
- no repeated media body for an identical content-addressed chart;
- 30-rerun RSS growth no greater than 10 MB after rerun five;
- ten cached sessions below 500 MB steady RSS and p95 below one second;
- peak RSS below 1.2 GB cached and 1.5 GB uncached;
- nginx byte totals model below 200 MB for 1,000 representative reruns.

## Cache configuration

`PYCLIM_CACHE_DIR` selects the concurrency-safe disk cache. The default
`PYCLIM_DISK_CACHE_MB` is 256 for the trial. Downloads expire after seven days;
immutable parsed datasets are shared for 24 hours with at most 16 entries.
The systemd unit creates `/var/cache/pyclim`, warns at 1.5 GB, and enforces a
1.8 GB process limit.
