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

The permanent picker retains all 3,034 stations in its dropdown and map. PyDeck's
semantically identical compact JSON specification is 282,136 bytes before
WebSocket compression, down from roughly 484 KB, and contains no catalogue or
ZIP URLs. Labels, searchable text, hierarchy indexes, map records, and bounded
filter results are reused across reruns instead of being rebuilt.

A warm local Chromium run against Streamlit directly (without nginx compression)
on 2026-08-23 recorded 7,440 WebSocket bytes for Weather navigation and 244,269
bytes of display-sized media for all eight charts. The picker update was 29,059
WebSocket bytes. Across 30 About-to-Weather reruns, media response accounting was
769,114 bytes total; the measured server RSS was 236,126,208 bytes after five
reruns and 233,390,080 bytes after thirty (a 2.7 MB decrease). Full 300-DPI JPG
download artifacts total 2,051,386 bytes, remain deferred until clicked, and are
well below the live site's 6.62 MB duplicated WebSocket delivery.

All eight Weather Analysis artifacts were measured independently:

| Chart | Bytes |
| --- | ---: |
| Ground temperature | 233,596 |
| Temperature distribution | 180,809 |
| Wind distribution | 156,807 |
| Illuminance availability | 124,584 |
| Monthly degree days | 149,378 |
| Violin plots | 306,926 |
| Solar availability | 460,688 |
| Daylight availability | 438,598 |

The largest is 461 KB. Weather statistics are calculated once, while each of the
eight figures has an independent artifact key and bypasses Matplotlib on a cache
hit. A cached ten-context Chromium run completed without deadlock; Weather p95
was 3.13 seconds on the development host. Starting ten contexts against an empty
disk cache also completed without duplicate-render deadlock; Weather p95 was
5.70 seconds and post-run RSS was approximately 599 MB. Production latency
remains a Lightsail gate rather than a claimed pass.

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

The suite uses the current `Analysis Tools:` control and reports encoded HTTP
content lengths, received/sent WebSocket frames, all-eight-chart media transfer,
station-picker size, reconnect latency, thirty repeated reruns, RSS growth, and
ten-session p95.
Run it through nginx on Lightsail: direct Streamlit measurements do not exercise
WebSocket compression or immutable nginx cache headers.

## Production acceptance gate

Before public traffic, append the Lightsail results here and verify:

- ordinary application messages below 40 KB uncompressed (15 KB compressed target);
- the full 3,034-station picker specification below 300 KB before WebSocket
  compression, with no catalogue URLs in browser records;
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
