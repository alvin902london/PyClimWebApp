# Concurrency design

PyClimWebApp remains a Streamlit application. A framework rewrite is not needed
to make the present workload safe: most failures came from shared process state,
not from Streamlit's session model.

Streamlit is pinned to 1.61.1 because it contains the WebSocket session reconnect
fix and passed the application's real-browser reconnect checks. Version 1.62.0
could leave a reconnected browser permanently on the loading skeleton without
starting a script run; retest this pin when a later Streamlit release addresses
that regression.

## What was unsafe

- `matplotlib.pyplot` maintains process-global figure and current-axis state.
  Concurrent Streamlit reruns could therefore mutate or render another session's
  figure. Matplotlib's own documentation also states that it is not thread-safe.
- `numpy.seterr` changed a process-global numerical error policy from within
  calculation functions.
- EPW downloads used shared external I/O without size, timeout, or destination
  controls, and parsing went through temporary files.
- The annual irradiation analysis is CPU-heavy and could be recomputed for
  identical inputs by many sessions.

## Implemented model

- Figures are built through Matplotlib's object-oriented `Figure` and Agg canvas
  APIs. A process-wide re-entrant lock covers every remaining plotting transaction
  and image serialization. Calculations do not use pyplot's global registry.
- NumPy error handling is scoped with `numpy.errstate`.
- Annual irradiation calculation is separated from rendering, cached by immutable
  inputs, and protected by a bounded semaphore. Set
  `PYCLIM_MAX_HEAVY_ANALYSES` to tune the default limit of at most two concurrent
  heavy calculations per process.
- EPW content is downloaded into bounded in-memory buffers over HTTPS from an
  allowlist and parsed independently per request. Catalog and selected-file bytes
  are cached; mutable EPW parser objects are not shared.

This model prioritizes correctness. The legacy analyses currently serialize each
complete analysis transaction within one Python process because their calculation
and plot mutation are interleaved. The most expensive annual irradiation feature
has already been split so its cached calculation runs outside the plot lock. As
the other modules are separated into pure calculation and rendering functions,
their calculations and session controls can overlap too.

If demand later makes plot latency unacceptable, the next step is a small process
pool or job worker for pure calculation/render requests—not a full web-framework
rewrite. Multiple deployed Streamlit worker processes can also increase
throughput because each process owns its own Matplotlib lock and cache.

## Verification

- Calculation tests verify scalar/vector stability and that NumPy's global error
  policy is unchanged.
- EPW tests cover independent in-memory parsing, invalid input, disallowed hosts,
  and oversized responses.
- A threaded rendering test creates 64 distinct images across eight workers and
  proves plotting transactions do not overlap or cross-contaminate output.
- Ten independent Streamlit `AppTest` sessions exercise separate selections and
  reruns. Streamlit's in-process test Runtime is itself process-global, so these
  session tests run sequentially; application rendering concurrency is tested at
  the plotting boundary instead.
