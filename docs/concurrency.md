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
  APIs. A process-wide re-entrant lock covers each complete create–mutate–serialize
  transaction, not Streamlit controls or climate calculations.
- NumPy error handling is scoped with `numpy.errstate`.
- Annual irradiation calculation runs only on a final-artifact cache miss and is
  protected by a bounded semaphore. Set
  `PYCLIM_MAX_HEAVY_ANALYSES` to tune the default limit of at most two concurrent
  heavy calculations per process.
- EPW ZIPs are downloaded first into bounded buffers over approved HTTPS, safely
  extracted in memory, and cached for seven days. Parsed climate arrays are
  immutable and held in a bounded 24-hour cache; mutable parser objects are not shared.

Final artifacts for every chart family are disk-cached with a renderer-version
key, so cache hits bypass Matplotlib. Sun Path, Solar Geometry, and both
Psychrometric figures also bypass their calculations on a warm hit. A process
pool is deliberately avoided because duplicating Matplotlib and NumPy is
unsuitable for the 1 GB target.

## Verification

- Calculation tests verify scalar/vector stability and that NumPy's global error
  policy is unchanged.
- EPW tests cover single-decode in-memory parsing, BOM and Windows-1252 headers,
  nine-column projection, invalid input, disallowed hosts, and oversized responses.
- A threaded rendering test creates 64 distinct images across eight workers and
  proves plotting transactions do not overlap or cross-contaminate output.
- Ten independent Streamlit `AppTest` sessions exercise separate selections and
  reruns. Streamlit's in-process test Runtime is itself process-global, so these
  session tests run sequentially; application rendering concurrency is tested at
  the plotting boundary instead.
