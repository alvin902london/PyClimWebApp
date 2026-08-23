#!/usr/bin/env python3
"""Playwright benchmark for encoded HTTP, WebSocket, media, and reconnect cost.

Run against an already-started app with::

    PYCLIM_BENCHMARK_URL=https://host python benchmarks/browser_performance.py
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import time
from collections import defaultdict
from urllib.parse import urlparse

from playwright.async_api import async_playwright

URL = os.getenv("PYCLIM_BENCHMARK_URL", "http://localhost:8502")
SESSIONS = int(os.getenv("PYCLIM_BENCHMARK_SESSIONS", "10"))
RERUNS = int(os.getenv("PYCLIM_BENCHMARK_RERUNS", "30"))
SERVER_PID = int(os.getenv("PYCLIM_BENCHMARK_PID", "0")) or None


async def measure(browser, index: int) -> dict:
    context = await browser.new_context()
    page = await context.new_page()
    http_bytes = defaultdict(int)
    websocket_received = websocket_sent = 0

    async def response_size(response):
        path = urlparse(response.url).path
        category = ("media" if path.startswith("/media/") else
                    "static" if any(response.url.endswith(s) for s in (".js", ".css", ".woff2"))
                    else "app")
        try:
            # Behind nginx this is the encoded wire payload. Missing/chunked
            # lengths stay visible as zero instead of being confused with the
            # decoded response body size.
            length = int((await response.all_headers()).get("content-length", 0))
            http_bytes[category] += length
        except (ValueError, TypeError):
            pass

    def websocket(socket):
        def received(payload):
            nonlocal websocket_received
            websocket_received += len(payload if isinstance(payload, bytes) else payload.encode())

        def sent(payload):
            nonlocal websocket_sent
            websocket_sent += len(payload if isinstance(payload, bytes) else payload.encode())

        socket.on("framereceived", received)
        socket.on("framesent", sent)

    page.on("response", response_size)
    page.on("websocket", websocket)
    started = time.perf_counter()
    await page.goto(URL, wait_until="domcontentloaded")
    await page.get_by_text("Page:", exact=True).wait_for()
    await page.get_by_text("THE TEAM:", exact=True).wait_for()
    ready_ms = (time.perf_counter() - started) * 1000

    before_navigation = websocket_received
    interaction_started = time.perf_counter()
    page_control = page.get_by_role("combobox", name="Page:")
    await page_control.click()
    await page.get_by_role("option", name="Weather Analysis").click()
    await page.get_by_text("Download figure", exact=True).wait_for(timeout=60_000)
    interaction_ms = (time.perf_counter() - interaction_started) * 1000
    navigation_ws_bytes = websocket_received - before_navigation

    before_chart = websocket_received
    before_media = http_bytes["media"]
    chart_started = time.perf_counter()
    old_src = await page.locator('[data-testid="stImage"] img').get_attribute("src")
    await page.get_by_text("Temperature distribution", exact=True).click()
    await page.wait_for_function(
        "oldSrc => document.querySelector('[data-testid=stImage] img')?.src !== oldSrc",
        arg=old_src,
        timeout=60_000,
    )
    await page.locator('[data-testid="stImage"] img').evaluate("image => image.decode()")
    chart_rerun_ms = (time.perf_counter() - chart_started) * 1000
    chart_ws_bytes = websocket_received - before_chart
    chart_media_bytes = http_bytes["media"] - before_media

    rss_after_five = rss_after_final = None
    repeated_media_before = http_bytes["media"]
    if index == 0 and RERUNS:
        process = None
        if SERVER_PID:
            import psutil
            process = psutil.Process(SERVER_PID)
        for rerun in range(RERUNS):
            target = "Ground temperature" if rerun % 2 == 0 else "Temperature distribution"
            previous_src = await page.locator('[data-testid="stImage"] img').get_attribute("src")
            await page.get_by_text(target, exact=True).click()
            await page.wait_for_function(
                "oldSrc => document.querySelector('[data-testid=stImage] img')?.src !== oldSrc",
                arg=previous_src, timeout=60_000,
            )
            await page.locator('[data-testid="stImage"] img').evaluate("image => image.decode()")
            if process and rerun == 4:
                rss_after_five = process.memory_info().rss
            if process and rerun == RERUNS - 1:
                rss_after_final = process.memory_info().rss
    repeated_media_bytes = http_bytes["media"] - repeated_media_before

    before_picker = websocket_received
    await page.get_by_text("Change weather station", exact=True).click()
    await page.get_by_text("Change weather station", exact=True).last.wait_for()
    await page.get_by_text("Cancel", exact=True).click()
    picker_ws_bytes = websocket_received - before_picker

    before_reconnect = websocket_received
    reconnect_started = time.perf_counter()
    await page.reload(wait_until="domcontentloaded")
    await page.get_by_text("Page:", exact=True).wait_for()
    reconnect_ms = (time.perf_counter() - reconnect_started) * 1000
    reconnect_ws_bytes = websocket_received - before_reconnect
    await context.close()
    return {
        "session": index, "ready_ms": ready_ms, "interaction_ms": interaction_ms,
        "chart_rerun_ms": chart_rerun_ms, "chart_websocket_bytes": chart_ws_bytes,
        "chart_media_bytes": chart_media_bytes, "picker_websocket_bytes": picker_ws_bytes,
        "repeated_reruns": RERUNS if index == 0 else 0,
        "repeated_media_bytes": repeated_media_bytes,
        "rss_after_five_reruns": rss_after_five,
        "rss_after_final_rerun": rss_after_final,
        "rss_growth_bytes": (rss_after_final - rss_after_five
                             if rss_after_final is not None and rss_after_five is not None else None),
        "reconnect_ms": reconnect_ms, "http_encoded_bytes": dict(http_bytes),
        "websocket_received_bytes": websocket_received,
        "websocket_sent_bytes": websocket_sent,
        "navigation_websocket_bytes": navigation_ws_bytes,
        "reconnect_websocket_bytes": reconnect_ws_bytes,
    }


def percentile(values: list[float], percentile_value: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * percentile_value))]


async def main() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        results = await asyncio.gather(*(measure(browser, i) for i in range(SESSIONS)))
        await browser.close()
    print(json.dumps({
        "url": URL, "sessions": results,
        "ready_p95_ms": percentile([item["ready_ms"] for item in results], .95),
        "interaction_p95_ms": percentile([item["interaction_ms"] for item in results], .95),
        "chart_rerun_p95_ms": percentile([item["chart_rerun_ms"] for item in results], .95),
        "reconnect_p95_ms": percentile([item["reconnect_ms"] for item in results], .95),
        "interaction_median_ms": statistics.median(item["interaction_ms"] for item in results),
    }, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
