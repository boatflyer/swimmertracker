# Coach UI implementation plan

Requested September 7, 2026. Implements the coach audit, including performance priorities. Relays use the exact current roster and all-season times; course remains explicit to avoid mixing units. Preserve unrelated hosting changes and do not read .env. Tests run with SWIMRESULTS_ENV_FILE=/dev/null against temporary databases.

## Design

- Reuse native dialog lifecycle for Analysis, Quick Share and relay editing.
- Preserve supported sharing scope; block ambiguous multi-group Quick Share rather than broadening it. Describe existing season-wide (both course-season) family permissions accurately, with recipient scope preview.
- Centralize effective meet entries and meet-result navigation context; expose the existing program command.
- Improve mobile tables with shared responsive styles; let Group Times expose times instead of pinning both identity columns.
- Reuse existing roster import validation/preview paths, add a template and explicit impact preview for replacement.
- Keep public authentication lean and use full navigation across public/workspace asset boundaries. Cache reference data only; compress data responses without weakening access controls or caching private athlete data.
- Relay candidate query: exact current roster, all-season positive individual times within chosen course, earliest filtering and fastest result per swimmer/stroke. Retain bounded medley solver.

## Work checklist

- [x] Relay service/query/UI and performance regression coverage.
- [x] Native dialogs, sharing scope guards, mobile grid/tables and touch targets.
- [x] Effective entry counts, meet-result context and program editor.
- [x] Recovery, roster template/preview, onboarding and presentation details.
- [x] Auth asset boundary, reference cache and response compression.
- [x] SQLite/Flask regressions, Chromium direct/dynamic/CSP tests, measurements.
- [x] Active docs, backlog entry, audit implementation handoff.

## Completed behavior and validation

All twelve audit finding groups are addressed. A single-group family link retains the existing year/gender/age permission model across both course seasons; the UI explicitly discloses that scope. Multiple groups require an explicit Family Access choice. No schema migration was needed.

Roster replacement review uses the existing authoritative save service in a rolled-back transaction, then repeats validation on signed confirmation. It reports removals from this roster, not deletion of identities or historical results. Copy/manual editing retain their existing review forms.

Meet detail and its entry editor now share effective counts. Home explicitly labels its inexpensive saved-entry count. Meet-result context survives swimmer selection and does not expand to all meets when a swimmer has no matching swims; clearing the filter remains an explicit action.

Validation used temporary real SQLite databases and Chromium with the app's CSP. Final full suite: **388 passed, 1 skipped, 150 subtests passed in 344.20 seconds**, including real HY3 imports, authorization, roster confirmation, mobile scope/focus, compression and meet-context coverage. The relay editor regression also passed independently after removal of its obsolete visibility state. `git diff --check` passes, and generated query documentation matches the registered API. No production roster/results mutations were used for validation, and `.env` was not reread.

### Performance measurements

Local temporary Flask fixture, September 7, 2026; response byte counts, not production network timings:

| Measurement | Result |
| --- | ---: |
| Public local assets | 2 scripts + 1 stylesheet |
| Public local assets, negotiated gzip | 28,555 bytes |
| Standards response, uncompressed | 229,153 bytes |
| Standards response, gzip | 27,254 bytes (88% smaller) |
| Standards fetches during Group → Individual dynamic navigation | 1 total |
| Relay generation, synthetic 20,008-result SQLite fixture, 7 samples | 120.66 ms median; 96.54–150.62 ms range |

The synthetic relay fixture has four roster swimmers with a large historical result count. It verifies history reduction, not a production latency claim. Query output stays at one best result per swimmer/stroke; the medley solver still considers at most 256 assignments. Athlete/result responses remain private/no-store, while authenticated standards use ETag revalidation. Existing local name/event filtering and row virtualization remain covered by browser regressions.
