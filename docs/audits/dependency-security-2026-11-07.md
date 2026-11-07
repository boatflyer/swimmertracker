# Dependency security remediation — November 7, 2026

Issue: [#66](https://github.com/boatflyer/fmc-swim-tracker/issues/66). Starting default-branch revision: `5da66fcbfb9a2685764eaa2c4a09450c38fddc21`.

## Status and inventory

The proposed dependency graph excludes the vulnerable ranges of all **103 baseline alerts** across seven packages. This is a local advisory-range comparison, not a claim that GitHub has marked the default branch fixed or that production has been updated. At this handoff, `main` still has the 103 open alerts because these changes are branch-local. Merging to `main`, refreshed GitHub alert confirmation, required integrated CI checks, and separately authorized deployment remain distinct gates.

The implementation-start GitHub REST refresh matched the issue: **6 critical, 49 high, 47 medium, 1 low**. The [machine-readable baseline](dependency-security-alerts-baseline-2026-11-07.json) retains every alert number, GHSA/CVE identifier, affected range, first patched version, severity, manifest, GitHub scope, state, and URL, plus capture time and base revision. Advisory descriptions are omitted. All alerts reference `uv.lock`; advisory counts are not affected-package counts or evidence of compromise. Package names are normalized to lowercase. `application_scope` is derived from actual dependency paths rather than GitHub's scope classification.

| Package | Baseline | Final resolved | Alerts | Application dependency path |
| --- | --- | --- | ---: | --- |
| Pillow | 12.3.0 | **13.0.0** | 41 | Direct runtime dependency |
| certifi | 2026.4.22 | **2026.10.23** | 1 | resend 2.29.0 → requests 2.33.1 → certifi |
| pypdf | 6.9.2 | **6.21.4** | 50 | Direct runtime dependency |
| urllib3 | 2.6.3 | **2.8.0** | 5 | resend → requests → urllib3 |
| Soup Sieve | 2.8.3 | **2.9.2** | 4 | dev extra → beautifulsoup4 4.14.3 → soupsieve |
| Werkzeug | 3.1.7 | **3.1.9** | 1 | flask 3.1.3, also through flask-limiter 4.1.1 |
| idna | 3.13 | **3.15** | 1 | resend → requests → idna |

Only those seven resolved package versions changed. There are still 41 lockfile entries, including the project; no new runtime or development package was introduced. The clean production installation contains 29 distributions including swimresults, and excludes Beautiful Soup/Soup Sieve.

## Resolution and upstream compatibility

The existing Dependabot changes were reused with `git cherry-pick -x`, preserving their original authorship and commit references:

- [#65 Pillow](https://github.com/boatflyer/fmc-swim-tracker/pull/65), original `e8d3dcc`, reused as `06f5fc1`.
- [#64 certifi](https://github.com/boatflyer/fmc-swim-tracker/pull/64), original `906bcb8`, reused as `e7c08a2`.
- [#63 pypdf](https://github.com/boatflyer/fmc-swim-tracker/pull/63), original `dad3b68`, reused as `dce8c49`.

Commit `fc26f84` completes the graph and constraints. The integration includes these dependency commits. A provisional browser-test correction was removed after the user confirmed that their pending standards feature already fixes the old CI failure. The net dependency branch contains no browser-test change. These references describe the implementation branch; the final merged/default-branch revision must be recorded separately.

Direct dependency floors are now `pillow>=13.0.0` and `pypdf>=6.21.4`. `[tool.uv].constraint-dependencies` carries the five transitive security floors, including development-only Soup Sieve. This keeps package ownership accurate while preventing the supported uv resolution path from selecting baseline-vulnerable versions during a future lock regeneration. CI and deployment continue to install the reviewed lockfile. Arbitrary pip-only resolution does not consume uv constraints and is not the repository's deployment path.

The final lockfile was produced by **uv 0.11.6** using targeted `--upgrade-package` requests, rather than a wholesale upgrade. Python **3.12.13** was used for validation. PyPI's release-specific JSON endpoints confirmed every selected release exists, its artifacts are available, and its Python requirement includes 3.12; all returned empty release vulnerability lists at capture time. GitHub's explicit baseline ranges remain the remediation evidence, rather than treating an empty PyPI list as a security guarantee.

- [Pillow 13 release notes](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html): security fixes require the major update. Python 3.10 support is removed; Python 3.12 remains supported. The logo path converts to RGBA before PNG output, so removal of saving integer-mode PNG does not affect it. Removed array/color-management APIs are not used. PNG/JPEG/WebP decoding, resizing and encoding are exercised through the actual branding route.
- [certifi advisory](https://github.com/advisories/GHSA-6q48-6c7w-9gw2) and [release artifacts](https://pypi.org/project/certifi/2026.10.23/): the advisory marks 2026.10.18 patched but recommends 2026.10.19 or newer to retain unaffected roots. The current 2026.10.23 bundle was selected after reusing the PR; TLS verification remains enabled.
- [pypdf 6.21.4 changelog](https://pypdf.readthedocs.io/en/6.21.4/meta/CHANGELOG.html): selected the patched 6.x release rather than the available 7.0.0 major. `PdfReader` and plain/layout `extract_text` remain the consumer interface; deterministic extraction now checks exact cuts and table labels through that interface.
- [urllib3 2.8.0 changelog](https://urllib3.readthedocs.io/en/stable/changelog.html): security corrections include HTTPS-proxy TLS configuration and response streaming limits. The application does not configure a custom urllib3 proxy SSL context or stream responses directly. Environment-provided production proxy configuration still needs the normal deployment smoke check; no verification bypass was introduced.
- [Werkzeug 3.1.9 changes](https://werkzeug.palletsprojects.com/en/stable/changes/): retains the 3.1 line and fixes Windows special-device path handling. Linux validation cannot establish Windows exploit reachability; the package is updated regardless. Flask forms, uploads, authentication and scoped responses retain application-level coverage.
- [idna 3.15 release](https://github.com/kjd/idna/releases/tag/v3.15): adopts early DNS-label size rejection while staying within the existing 3.x API. Selected the advisory floor rather than unrelated later Unicode updates.
- [Soup Sieve 2.9.2 release](https://github.com/facelessuser/soupsieve/releases/tag/2.9.2): includes fixes for selector lists and `:has()` handling. Selected the patched 2.x series rather than available 3.x/4.x majors. Existing Beautiful Soup selectors run throughout the affected Flask tests.

## Consumer and coverage audit

**Club branding:** [`clubs/branding/service.py`](../../src/swimresults/clubs/branding/service.py) reads at most 1 MB plus one byte, identifies the image, checks the PNG/JPEG/WebP allowlist and 2048-pixel dimension bound, loads pixels, converts to RGBA, thumbnails to 256 pixels and re-encodes PNG. The HTTP adapter requires manager authorization and CSRF. Pillow is exposed to manager-provided image bytes, so format validation is not a substitute for patching the decoder. Existing malformed/oversized-byte tests and tenant/revision/reset tests are retained. The existing route test is parameterized across PNG/JPEG/WebP; focused rejection cases add unsupported GIF, 2049-pixel width, and both decompression-bomb warning/error paths using a small image and a lowered Pillow pixel threshold. Rejection leaves the public logo absent and the club name unchanged. Saved output asserts PNG/RGBA, dimensions, opaque pixels and absent EXIF.

**Reference standards:** [`results/standards/importer.py`](../../src/swimresults/results/standards/importer.py) downloads configured publisher PDFs with stdlib `urlopen`, then uses pypdf to extract text in plain/layout modes. It is an operator importer, not an uploaded-meet parser. Existing tests cover text parsing and complete packaged reference comparisons, but previously bypassed actual PDF extraction. The new 801-byte [PDF fixture](../../tests/fixtures/standards_extraction.pdf) is a hand-assembled PDF 1.4 with a Courier text stream, not generated by pypdf. The test intercepts only the external download boundary and exercises the real reader/extractor/parser in both modes, asserting all 12 age/gender/event/course/achievement/time/seconds tuples. Tests never contact publishers or rewrite bundled standards.

**Outbound email/TLS:** [`access/email.py`](../../src/swimresults/access/email.py) calls `resend.Emails.send`; the installed SDK uses its Requests HTTP client, whose existing dependency graph carries certifi/idna/urllib3. No application override disables TLS verification. Standards download and server health probes instead use stdlib urllib, so their trust source must not be confused with certifi. Existing invitation/account tests intercept email delivery at the external boundary. A one-off check additionally ran the real app email wrapper and installed Resend/Requests stack with only `requests.Session.request` intercepted, asserted the exact `/emails` payload and success result, and sent no email. A separate real Requests GET to PyPI completed with default verified HTTPS and HTTP 200. This is local compatibility evidence, not live Resend-delivery or production-network confirmation.

**Flask/security:** Werkzeug provides request/form structures, filenames and password hashing across the API, access, roster and upload adapters. The focused tests use real Flask and SQLite for authentication, CSRF, family scope/expiry, upload behavior, connection isolation, account changes and generated exports. The Windows-specific advisory does not justify dismissing the alert or skipping the update.

**HTML parsing:** searches found Beautiful Soup only in tests. Soup Sieve is reached by selectors in those tests, including CSRF extraction. It is absent from the production-only installed environment.

**Imports/results:** HY3/Meet Manager do not use Pillow or pypdf; their parser packages were not changed. Existing exact swimmer/time/history, historical-standard, result and export assertions remain in place. The focused HY3/export checks ran locally; the full existing CI suite remains the combined integration gate, including MDB/ZIP, historical standards, browser direct/dynamic navigation and real CSP checks.

## Validation evidence

No runtime behavior change was needed for compatibility. No schema, swim fact, API, standards seed, security policy, frontend asset or deployment script changed.

- On the original package environment, the additional PDF characterization passed **2 tests** and the expanded branding selection passed **9 tests**. These characterize expected behavior before the version updates; they are not claims of reproducing all upstream exploits. The red security condition is the 103 advisory/version matches in the baseline lockfile, all excluded by the final lockfile.
- `uv sync --locked --extra dev` passed for the combined upgraded graph.
- `uv run --locked pytest tests/test_club_settings.py tests/test_standards.py tests/test_web_security.py tests/test_account_settings.py tests/test_hy3_importer.py tests/test_export_selection.py tests/test_connection_access.py -q -k 'not real_hy3'`: **101 passed in 42.34 seconds**.
- A separate empty environment passed `uv sync --locked --no-dev`; metadata confirmed all six runtime target versions, absent Beautiful Soup/Soup Sieve, and successful runtime-factory/migration entry-point imports. `uv pip check` reported all 29 installed distributions compatible.
- A one-off `packaging.specifiers.SpecifierSet` comparison checked every captured vulnerable range against both original and final lockfiles: **103 affected baseline records; zero affected final records**. It also asserted exactly seven changed package versions.
- Integrated full-suite/coverage/browser results and the final merged revision are recorded by the integration handoff. Passing focused tests alone does not satisfy the issue's required full CI gate.

The [failing Pillow CI run 42409055053](https://github.com/boatflyer/fmc-swim-tracker/actions/runs/42409055053) was reproduced separately on base `5da66fc` with the original locked dependencies: expected blue current-State styling, actual historical AAA purple. The user clarified that this was a side effect of their new standards feature and is already fixed in their uncommitted changes. It is not evidence of a Pillow upgrade regression. No separate browser-test repair is included here, and the standards feature remains outside this dependency branch. The initial full run on the older committed source was stopped after this clarification. Compatibility validation uses a temporary snapshot of the pending application source plus the dependency changes, without modifying the user's checkout, copying runtime databases, or committing the feature. This source snapshot is additional compatibility evidence; required CI must still pass on the actual final integrated commit before merge/closure.

## Completed-source compatibility run

After the user confirmed their pending standards edits were complete, a temporary worktree combined those source files and public standards resources with dependency revision `4bf7fe0`. Runtime databases, private configuration, uploads and unrelated archive files were excluded. The frozen runtime/test snapshot manifest was `96eabf3d0472bbbc24692d1dd451c717cd08471cb4d2645369ca0d255944b7a4`; after the test-only locator correction below its manifest is `9946843dead103b4f911b3f1f42cfe54175744a2717c89baa26602a75c33afdc`. The feature is not committed to this dependency branch.

The exact existing CI pytest command completed on Python 3.12.13 with cached Chromium 145.0.7632.0 (`PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-arm64`, because the installer does not recognize this Ubuntu 26.04 ARM64 host): **728 passed, 1 failed, 1 skipped, 160 subtests passed in 1061.87 seconds**. Coverage was **83.46%**, above the unchanged 70% gate. No browser tests were disabled. Coverage reported missing-source warnings for the generated benchmark experiment modules `count_experiment_repository.py`, `lean_card_repository.py` and `lean_card_service.py`.

The sole failure was a stale test selector in the pending feature: its management source label changed from `Reference` to `Global standard`, but the test still filtered by `Reference`. It failed before reaching the old color assertion. The same completed source with the original seven dependency versions reproduced the same missing-checkbox failure (**1 failed in 25.46 seconds**), establishing that this was not an upgrade regression. Only that locator was changed to the existing exact accessible checkbox name, preserving the checked-state assertion and all color/CSP assertions. This one-line correction remains with the user's uncommitted feature test, outside this dependency branch. Its recheck on the upgraded graph **passed in 12.54 seconds**. The full run is recorded as a failed run plus a passing focused repair, not misrepresented as an all-green CI invocation on a final committed revision.

Raw logs and the manifest remain outside the repository under `/home/boatflyer/.cache/issue-66/` (`final-source-ci.log`, `final-source-baseline-palette.log`, `final-palette-recheck.log`, `validation-snapshot.json`). Full CI on the actual final integrated commit remains a release/issue-completion gate; no publication, merge, alert dismissal or deployment was performed. Both code-review axes found no actionable findings in the dependency changes. A final GitHub refresh still showed the same 103 open baseline alerts while `main` remained unchanged.

## Default-branch and deployment verification

After the tested integration reaches `main`, record its full revision and rerun the GitHub alert inventory. For every captured alert number require `state == "fixed"`; a dismissal is not remediation. Capture newly opened alerts separately and assess them before reporting zero open alerts. If GitHub is still processing the graph, leave issue #66 open and record that pending state. Do not close it solely from the local range comparison.

The normal deployment process is documented in [hosting](../hosting.md). No deployment was run for this dependency change. A dependency-only release needs no new migration or row-count exemption; other included source changes may still require their existing migrations. After separate deployment authorization, deploy the reviewed source/lockfile using the existing backup/strict-audit procedure, restart all application processes, and verify the installed environment rather than inferring it from Git:

```bash
uv sync --locked --no-dev
uv run --locked --no-dev python - <<'PY'
from importlib.metadata import version
for package in ("Pillow", "certifi", "pypdf", "urllib3", "Werkzeug", "idna"):
    print(f"{package}=={version(package)}")
PY
uv pip check
```

Expected runtime versions are the six runtime rows in the table above; Soup Sieve is development-only. Run these from the actual deployed release directory using its configured Python environment. Record the deployed source revision, installed versions, restart time, health/authenticated smoke results, and an authorized email-delivery check if production Resend is configured. Keep the repository merge, GitHub-fixed alert state, and deployed verification as separate evidence.
