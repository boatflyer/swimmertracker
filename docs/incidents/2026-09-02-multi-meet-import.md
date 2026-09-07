# Multi-meet import saturation incident — 2026-09-02

## Summary

At approximately 18:26–18:31 CDT on September 2, 2026, a 25-file meet-results batch caused the Swimresults application to become temporarily unavailable and consume sustained CPU. The web process did not crash, restart, run out of memory, or get killed. It remained alive but returned multiple HTTP 500 responses because concurrent import requests contended for the single SQLite writer lock.

The initiating event was two overlapping submissions of the same 25-file confirmation form. The first request began at 18:28:03 and completed imports for files 1–21. A second request began 81 seconds later, at 18:29:24, and imported all 25 files. The first request then failed when it tried to create the planned meet for file 22 while the second request held the SQLite writer lock.

The review form's generic pending-state protection expires after 60 seconds and re-enables its submit button even if the request is still running. Because a 25-file import takes longer than 60 seconds, the browser allowed the same form to be submitted again. The server has no idempotency key or per-club import lock to reject or join a duplicate submission.

## User-visible impact

- The application appeared to have crashed, but the process stayed running.
- Meet pages, the import confirmation page, the admin dashboard, and diagnostics returned HTTP 500 responses during the contention window.
- Waitress logged a queued request, indicating that available request threads were beginning to back up.
- The first confirmation request failed after partially completing 21 files. The second confirmation request completed all 25 files.
- The import history contains 46 completed records for this 25-file batch: 21 duplicate records from the overlapping partial request plus the 25 records from the successful request.
- Exact result duplicates are constrained by the results primary key and written with `INSERT OR REPLACE`, so the repeated result writes replaced matching rows instead of creating duplicate canonical result rows. Import-history duplication remains, and the batch performed substantial redundant work.

## Timeline

All times are America/Chicago (CDT).

| Time | Event |
| --- | --- |
| 18:21:43–18:21:46 | The service was deliberately stopped and started before the incident. This was the last service start; there were no subsequent restarts. |
| 18:26:42 | All 25 uploaded files were saved under one batch prefix for club `rise`. The files totaled 53,909,156 bytes (51.41 MiB / 53.91 MB). |
| 18:27:19 | Audit log recorded `Prepared 25 meet file(s) for review.` Initial preview generation took about 36 seconds after the files were saved. |
| 18:28:03 | First `/club/rise/upload/confirm` request began. Its request timestamp is shared by its import-run records. |
| 18:29:03 | The browser's 60-second pending timer would have expired and re-enabled the confirmation button while the first request was still running. |
| 18:29:24 | Second confirmation request began for the same batch, 81 seconds after the first request. |
| 18:29:34–18:29:57 | Requests began failing with `sqlite3.OperationalError: database is locked`. Affected paths included `/club/rise/meets`, `/club/rise/upload/confirm`, `/admin/diagnostics`, and `/admin/`. |
| 18:29:36 | The first confirmation request failed at `create_planned_meet()` while moving from file 21 to file 22. It had already committed 21 files. |
| 18:29:40 | Crash auditing also failed once because its database connection encountered the same lock. |
| 18:29:50 | Waitress logged `Task queue depth is 1`. |
| 18:31:00 | The second confirmation request recorded `Imported 25 meet file(s).` The database file's modification time also ended at 18:31:00. |
| 18:35 onward | The service was responsive and idle again. A local health check returned HTTP 200. |

## Evidence

### Service and host state

- `swimresults-web.service` remained active with the same main PID throughout the incident.
- systemd reported `NRestarts=0` and `Result=success` after the event.
- The host has 2 logical CPUs.
- The service accumulated about 258 seconds of CPU time after its 18:21:46 start. Historical per-second CPU samples were not available, but the accumulated CPU time and request timings are consistent with sustained CPU-bound parsing/import work.
- Peak memory was 268,849,152 bytes (about 256.4 MiB), below the service's 768 MiB memory limit.
- The kernel journal contained no OOM-kill, killed-process, segfault, or hung-task event in the incident window.
- Caddy did not log an upstream crash or timeout associated with the incident. Its only nearby messages were unrelated TLS certificate-maintenance warnings.

### Uploaded batch

- File count: 25
- Total bytes: 53,909,156
- Total size: 51.41 MiB / 53.91 MB
- Composition: 21 HY3 files and 4 Meet Manager MDB files
- Saved timestamp: 18:26:42
- Preview audit timestamp: 18:27:19

### Duplicate confirmation requests

The database records two distinct request timestamps for the same source hashes:

| Confirmation request timestamp | Completed import records | File ordinals | Reported result writes |
| --- | ---: | --- | ---: |
| 18:28:03 | 21 | 1–21 | 1,956 |
| 18:29:24 | 25 | 1–25 | 2,594 |

All of the first request's 21 source hashes also appear in the second request. The import-run IDs interleave, proving that the requests were executing concurrently rather than one being a later independent batch.

### Lock failures

Normal tenant connections call `install_club_namespace()`, which starts `BEGIN IMMEDIATE` on every newly opened request database connection. SQLite permits only one writer. While the overlapping import requests were repeatedly writing and committing records, new request connections waited for the configured 5-second busy timeout and then raised `database is locked`.

The import confirmation request itself also uses `BEGIN IMMEDIATE` when creating a planned meet. That is where the first duplicate request failed on file 22. Other pages failed earlier during database connection setup, before they could perform their normal reads.

The error-handling path compounded the symptoms: crash auditing needs the same database, and rendering the 500 template invokes authentication context that also opens the tenant database. Consequently, the system could fail both while recording and while displaying the original error.

### Database integrity and final state

- `PRAGMA quick_check` returned `ok` after the incident.
- The database remained in WAL mode.
- The second request successfully completed all 25 files.
- The incident left 21 redundant completed import-history records.
- Planned-meet and result-link uniqueness rules prevented straightforward duplicate meet links, and exact result-key collisions were replaced rather than appended.
- This investigation did not modify or clean up any production data.

## Root cause

The root cause was the lack of idempotency and concurrency control for a long-running, synchronous multi-file import. A client-side 60-second pending timeout re-enabled the confirmation button before the first request completed, and a second submission of the same batch was accepted by the server. Both requests then performed CPU-heavy parsing and database writes for the same files at the same time.

SQLite writer contention was the direct cause of the HTTP 500 responses. CPU saturation was caused by doing the same parsing/import work concurrently, with additional amplification because confirmation calls `preview_meet_file()` and then invokes the importer, causing each file to be parsed again during the same request. The files had also already been parsed once to build the initial review screen.

The 5 MB/s upload throttle does not protect against this failure mode. It controls how quickly request bytes enter the application; it does not limit CPU or database work after the files have arrived.

## Contributing factors

1. The confirmation UI re-enables every pending form after 60 seconds, regardless of whether its network request is still active.
2. The server accepts duplicate confirmation requests for the same saved files and has no batch idempotency token.
3. All files are parsed and imported synchronously inside a web request.
4. Confirmation parses each file for preview data and then parses it again in the actual importer.
5. The import commits file-by-file, so a failed batch leaves earlier files committed and safe retries repeat already-completed work.
6. Every tenant database connection obtains a write lock for namespace/table initialization, so even read-oriented pages fail during prolonged writer activity.
7. The generic 5-second SQLite busy timeout turns contention into HTTP 500 errors instead of a controlled busy response or retry.
8. Error reporting and the 500 page depend on the same locked database.
9. Raising the accepted batch size to 100 files / 100 MB permits workloads much larger than this synchronous request architecture can safely process.

## Prevention recommendations

### Immediate operational mitigation

- Until application safeguards exist, import smaller batches, preferably 5–10 files at a time, and wait for the result page before submitting again.
- Do not retry a confirmation merely because the button becomes active or the page appears idle; verify import history first.
- If the application becomes unresponsive during an import, avoid repeatedly refreshing database-backed pages, since each request waits on the same lock and consumes a worker thread.
- Treat 100 files / 100 MB as a transport ceiling, not a demonstrated safe processing batch size.

### Highest-priority application changes

1. Add a server-generated batch ID and an idempotency key to confirmation. Enforce uniqueness in the database so a repeated POST returns the existing batch status instead of starting another import.
2. Add a per-club import mutex or job claim so only one results import can write for a club at a time.
3. Move multi-file imports to a background job. The confirmation request should enqueue work and return a progress page rather than occupy a Waitress thread for minutes.
4. Keep the submit action disabled until the actual request completes. Do not use the generic 60-second reset for import confirmation. Client protection is helpful, but server idempotency is still required.
5. Make progress durable per file. A retry should skip source hashes already completed for that batch rather than processing them again.

### Performance and lock-resilience changes

- Parse each file once per workflow and reuse a validated preview artifact for confirmation, or perform both validation and import in the background worker.
- Keep SQLite write transactions short and explicit, ideally one bounded transaction per file.
- Stop running persistent schema/table initialization under `BEGIN IMMEDIATE` for every request. Perform durable namespace initialization during migration/provisioning or once at controlled startup; request-local temporary aliases should not require a global writer lock.
- Return a controlled 409/423/503 response with retry guidance when an import is already active or SQLite remains busy, instead of an unhandled 500.
- Add bounded retry with jitter for short lock conflicts, after removing the architectural long-lock/continuous-writer condition.
- Make the emergency error page and minimum authentication/error context render without opening the tenant database.
- Consider a database designed for concurrent writers if imports and interactive traffic must execute concurrently at larger scale. SQLite can remain viable if imports are serialized and transactions stay short.

### Capacity controls and monitoring

- Add an import-specific safety limit based on file count, expanded MDB size, swimmer/result row count, and estimated work—not only compressed/uploaded bytes.
- Load-test at least the advertised maximum, including duplicate submit, refresh, navigation, and concurrent-user scenarios.
- Record batch ID, request start/end, current file number, parse duration, import duration, lock wait, and final state in structured logs.
- Alert on sustained CPU, SQLite busy errors, Waitress queue depth, and imports exceeding the UI pending threshold.
- Track a single authoritative batch state such as `queued`, `running`, `completed`, or `failed`, including the last completed file, so operators and users can safely recover.

## Conclusion

This was an application-level saturation and lock-contention incident, not a process crash or memory failure. The 25-file batch was ultimately imported, but the same first 21 files were processed twice because a second confirmation request overlapped the first. Preventing duplicate execution on the server and moving large imports out of synchronous web requests are the most important corrective actions.
