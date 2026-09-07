# Cancelled upload artifact paths — 2026-09-06

A cancelled parsed submission can be uploaded again under a new retained filename while keeping the same normalized artifact. `replace_source_swimmers` persisted the artifact athlete’s old source path, but result matching queried the current job path. Confirmation therefore committed identity decisions and a completed run with zero times.

The repository now binds evidence to the current import source. The regression uploads, parses, cancels, removes the original source, uploads again, confirms, reopens SQLite and checks the exact time in results and swimmer history. Duplicate delivery remains idempotent.

Local recovery used a private SQLite backup and a rehearsal copy before stopping the server and replaying only affected, approved jobs through the ordinary worker. Sixteen imports wrote 6,225 result rows; normal duplicate handling left 6,506 visible FMC rows, up from 621. All prior result-source rows and the other club’s 231 rows survived. One deleted job and two external jobs with no selected swimmers were left unchanged. Live athlete API checks verified a time from each recovered meet, using the existing 0.005-second duplicate tolerance for MDB/HY3 precision differences. No schema change was required.

Saved review now omits the redundant completion banner and reprocess button, stays read-only and has no unsaved-exit warning. Separate post-confirmation summaries and legacy aggregate snapshots remain available. Chromium checks found no CSP violations on the inspected local pages; the unspecified remaining UI report stays open in the backlog.
