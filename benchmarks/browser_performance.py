#!/usr/bin/env python3
"""Optional Playwright benchmark for payload, readiness, and concurrent sessions.

Install with ``pip install playwright && playwright install chromium`` then run
against an already-started app: ``python benchmarks/browser_performance.py``.
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import time

from playwright.async_api import async_playwright

URL = os.getenv("PYCLIM_BENCHMARK_URL", "http://localhost:8501")
SESSIONS = int(os.getenv("PYCLIM_BENCHMARK_SESSIONS", "10"))


async def measure(browser, index: int) -> dict:
    context = await browser.new_context()
    page = await context.new_page()
    transferred = 0
    websocket_bytes = 0
    page.on("response", lambda response: None)

    async def response_size(response):
        nonlocal transferred
        try:
            transferred += int((await response.all_headers()).get("content-length", 0))
        except Exception:
            pass

    def websocket(socket):
        def received(payload):
            nonlocal websocket_bytes
            websocket_bytes += len(payload) if isinstance(payload, bytes) else len(payload.encode())
        socket.on("framereceived", received)

    page.on("response", response_size)
    page.on("websocket", websocket)
    started = time.perf_counter()
    await page.goto(URL, wait_until="domcontentloaded")
    await page.get_by_text("Analysis Tools:").wait_for()
    ready_ms = (time.perf_counter() - started) * 1000
    interaction_started = time.perf_counter()
    await page.get_by_text("About", exact=True).click()
    await page.get_by_text("THE TEAM:").wait_for()
    interaction_ms = (time.perf_counter() - interaction_started) * 1000
    await context.close()
    return {"session": index, "ready_ms": ready_ms, "interaction_ms": interaction_ms,
            "transferred_bytes": transferred, "websocket_bytes": websocket_bytes}


async def main() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        results = await asyncio.gather(*(measure(browser, i) for i in range(SESSIONS)))
        await browser.close()
    latencies = sorted(item["ready_ms"] for item in results)
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * .95))]
    print(json.dumps({"url": URL, "sessions": results, "ready_p95_ms": p95,
                      "interaction_median_ms": statistics.median(
                          item["interaction_ms"] for item in results)}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
