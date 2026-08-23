# Private Lightsail trial runbook

The repository is ready for a private 2 GB production-like trial. Creating the
instance and budget alarms changes a real AWS account and requires the account's
confirmed free-trial eligibility, deployment region, SSH/network policy, MFA
enrollment, and budget notification address. Complete those account-owner choices
before running this checklist.

1. Sign in as the account owner, enable MFA, and confirm that the chosen 2 GB
   bundle visibly carries the expected trial eligibility notice before launch.
2. Create separate monthly budget alerts at $1 and $10 to the approved address.
3. Launch one Linux instance in the approved region with public HTTP/HTTPS closed
   until nginx, TLS, and the application health check pass. Restrict SSH to the
   operator source range.
4. Copy the repository release to the host and run `sudo bash -x deploy.sh`.
   The deploy script includes the bundled `data/catalog.json.gz`, application
   modules, Streamlit compression setting, nginx access log, log rotation, and
   systemd unit.
5. Start the service and verify `systemctl show streamlit` reports
   `MemoryHigh=1572864000` and `MemoryMax=1887436800`; confirm the cache is
   `/var/cache/pyclim` with a 256 MB configured limit.
6. Run the browser benchmark through nginx for the private test window. Keep
   `PYCLIM_PERF_LOG=1`, save its JSON output, and record peak RSS from the service.
7. Sum `bytes_sent` in `/var/log/nginx/pyclim_access.json` by `uri_category` and
   connection. Confirm WebSocket responses say `Cache-Control: no-store`, media
   responses say `Cache-Control: public, immutable`, and log rotation occurs.
8. Compare results with `docs/performance.md`. Do not open public traffic unless
   every production acceptance gate passes. Do not add a CDN for the initial
   trial; reconsider only from measured nginx transfer totals.
