# Swimresults Implementation Plan

Date: 2026-04-11  
Based on: [handoff.md](file:///home/boatflyer/projects/swimresults/docs/handoff.md)

> Historical implementation record: this document preserves the original refactor plan and decision log. Treat dated sections as historical unless they are explicitly marked with a newer status update.

---

## Part 1: Feedback on the Handoff Document

### What's Strong

1. **Accurate diagnosis.** At handoff time, the monolith problem was real — [webapp.py](file:///home/boatflyer/projects/swimresults/webapp.py) was 1,740 lines mixing auth, SQL, business logic, response shaping, and route handlers. The handoff identified this correctly.

2. **Phasing is realistic.** The five-phase plan (structural refactor → security → contracts → performance → expansion) is sensible priority ordering. Doing the refactor before adding features is the right call.

3. **"Preserve behavior while extracting"** is the correct discipline. The existing test suite (715 lines in `test_webapp.py`, plus parser tests) gives a reasonable safety net to refactor against.

4. **Intake modularity is acknowledged.** The handoff correctly notes that `intake/` is already modular — FMC, HY3, standards, GoMotion each have their own module. The problem is the *consumer* side, not the intake side.

5. **Parent scope is working and tested.** The handoff doesn't overstate the security gap. The share-link permission model is functional; it just needs hardening (CSRF, rate limits).

### What's Weak or Missing

1. **No concrete file structure.** The handoff says "repository modules per aggregate" but doesn't name a single file or module. This makes it impossible to hand off to another engineer or AI — they'd have to make all the structural decisions themselves.

2. **Vague on "domain services" boundaries.** "Swimmer aggregation" and "Spreadsheet composition" are listed as domain services, but there's no interface specification. Someone implementing this would have to reverse-engineer the intent from `webapp.py`.

3. **No migration framework recommendation.** The open question "What migration framework?" is punted. For SQLite + small team, the answer is straightforward: use `yoyo-migrations` or hand-rolled versioned SQL scripts. This should be decided, not deferred.

4. **Underestimates the standards coupling.** The standards classification logic in `webapp.py` (lines 607–800) is deeply interleaved with the results domain. The handoff lists "Standards classification" as its own service but doesn't acknowledge the circular dependency: classification needs swimmer data (age, gender), event data (stroke, distance, course), and standards data. Extracting this cleanly requires a clear input contract.

5. **Frontend migration completed.** The UI now uses Alpine components with `static/results.js`, `static/sheet.js`, `static/nav.js`, and shared helpers in `static/lib.js`. API shape coupling is now guarded by API contract tests and defensive payload normalization in the spreadsheet renderer.

6. **"Multi-club" is a nice-to-have that shouldn't drive Phase 1.** The handoff mentions multi-club expansion in Phase 5 but also says it should influence "stronger tenant-aware config" design. For a team of this size, YAGNI applies. Design for clean extraction now; worry about multi-tenancy when it's needed.

7. **Credential verification is env-backed.** Coach auth now validates against `COACH_LOGIN_EMAIL` and `COACH_LOGIN_PASSWORD_HASH` (Werkzeug hash). Local defaults remain for dev ergonomics, but plaintext credential checks are no longer used in runtime verification.

8. **Runtime schema patching is widespread but severity is overstated.** The `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` pattern in `init_db`, `init_auth_db`, and `init_hy3_db` is pragmatic for SQLite bootstrapping. It's not great, but replacing it with a migration framework isn't worth blocking features for. The better move is to freeze the live-patching and start migrations for *new* schema changes.

### Summary Assessment

The handoff is a solid architectural direction document. It's *not* an implementation plan — it lacks the specificity needed for someone else to execute. That's what the rest of this document provides.

---

## Part 2: Decisions (Answering the Open Questions)

| Question | Decision | Rationale |
|---|---|---|
| SQLite vs. other DB? | **Keep SQLite.** | Single-server coach tool. Concurrency is low. WAL mode handles the read/write pattern fine. |
| Auth/share in results DB or separate? | **Keep in results DB.** | One fewer connection to manage. Share links reference `season_id` which lives in results. Separate only if auth grows its own lifecycle. |
| Migration framework? | **Hand-rolled versioned SQL + version table.** | `yoyo-migrations` adds a dependency for ~10 migrations. A simple `migrations/` directory with numbered `.sql` files and a `schema_version` table is sufficient. |
| Standards classification location? | **Dedicated `services/standards.py` module.** | Takes structured inputs (age, gender, event_name, course, time_seconds), returns classification. No DB access — receives pre-loaded lookup data via dependency injection. |
| Response schema strictness? | **Document payloads as TypedDicts. Test with contract tests. Don't use JSON Schema validation middleware.** | Keep it lightweight but explicit. |
| Spreadsheet memory pressure? | **Defer to Phase 4.** Push filtering into SQL. Don't prematurely optimize. |

---

## Part 3: Target File Structure

```
swimresults/
├── webapp.py                          # Slim: app factory + route registration only
├── pyproject.toml
│
├── app/                               # [NEW] Application layer
│   ├── __init__.py
│   ├── factory.py                     # create_app(), config loading, extension init
│   ├── config.py                      # AppConfig dataclass, env-backed settings
│   ├── middleware.py                  # before_request auth enforcement, context processors
│   └── errors.py                      # unauthorized_response, forbidden_response
│
├── auth/                              # [NEW] Auth & access control
│   ├── __init__.py
│   ├── service.py                     # Coach auth, share-link lifecycle
│   ├── repository.py                  # share_links table CRUD
│   ├── models.py                      # ShareLink dataclass, ParentPermissions TypedDict
│   └── routes.py                      # /login, /logout, /share/access, /share-links
│
├── swimmers/                          # [NEW] Swimmer domain
│   ├── __init__.py
│   ├── service.py                     # fetch_swimmer_summaries, fetch_swimmer_detail
│   ├── repository.py                  # swimmer/results/meets SQL queries
│   ├── models.py                      # SwimmerSummary, SwimmerDetail TypedDicts
│   └── routes.py                      # /api/swimmers, /api/swimmers/<id>
│
├── spreadsheet/                       # [NEW] Spreadsheet domain
│   ├── __init__.py
│   ├── service.py                     # build_spreadsheet_payload
│   ├── builder.py                     # Athlete aggregation, meet filtering logic
│   ├── models.py                      # SpreadsheetPayload, AthleteRow TypedDicts
│   └── routes.py                      # /spreadsheet, /api/spreadsheet, /api/spreadsheet/options
│
├── standards/                         # [EXISTING, renamed role]
│   ├── __init__.py                    # [NEW]
│   ├── service.py                     # [NEW] classify_standard, classify_illinois, national_payload
│   ├── loader.py                      # [NEW] load_national_standards, load_illinois_standards (cached)
│   ├── models.py                      # [NEW] StandardClassification TypedDict
│   ├── routes.py                      # [NEW] /api/national-standards
│   └── standards.sqlite               # [EXISTING] data file stays here
│
├── hy3/                               # [NEW] HY3 sandbox domain
│   ├── __init__.py
│   ├── service.py                     # save_uploaded_hy3_files, import orchestration
│   ├── routes.py                      # /test/, /test/upload/, /api/hy3/import
│   └── models.py                      # Hy3ImportResult TypedDict
│
├── intake/                            # [EXISTING] Untouched intake modules
│   ├── __init__.py
│   ├── fmc.py                         # SwimCloud scraper + data models
│   ├── hy3tosqlite.py                 # HY3 parser + SQLite writer
│   ├── gomotion.py                    # GoMotion importer
│   └── standards.py                   # PDF parser + SQLite writer
│
├── infra/                             # [NEW] Infrastructure
│   ├── __init__.py
│   ├── database.py                    # connect_results_db, connect_hy3_db, connect_standards_db
│   ├── migrations.py                  # run_migrations, get_schema_version
│   └── health.py                      # /health endpoint (Phase 4)
│
├── migrations/                        # [NEW] Versioned SQL migrations
│   ├── 001_baseline.sql               # Current schema as frozen snapshot
│   └── README.md                      # How to add migrations
│
├── shared/                            # [NEW] Cross-cutting utilities
│   ├── __init__.py
│   ├── constants.py                   # AGE_GROUPS, STANDARD_LABEL_ORDER, course mappings
│   ├── time_utils.py                  # age_group_for_age, season_label, event_sort_key, etc.
│   └── meet_filters.py               # FMC_TEAM_MEET_KEYWORDS, manual meet filter logic
│
├── templates/                         # [EXISTING] Jinja templates
├── static/                            # [EXISTING] JS/CSS
├── results/                           # [EXISTING] SQLite data files
├── resources/                         # [EXISTING] HY3 source files
├── scripts/                           # [EXISTING]
├── docs/                              # [EXISTING]
│
└── tests/                             # [EXISTING + NEW]
    ├── test_fmc.py
    ├── test_gomotion.py
    ├── test_hy3tosqlite.py
    ├── test_standards.py
    ├── test_webapp.py                 # [KEEP] Legacy integration tests — validate parity
    ├── test_auth_service.py           # [NEW]
    ├── test_auth_repository.py        # [NEW]
    ├── test_swimmer_service.py        # [NEW]
    ├── test_swimmer_repository.py     # [NEW]
    ├── test_spreadsheet_service.py    # [NEW]
    ├── test_standards_service.py      # [NEW]
    ├── test_routes_auth_matrix.py     # [NEW] Phase 3
    ├── test_api_contracts.py          # [NEW] Phase 3
    ├── test_migrations.py            # [NEW] Phase 2
    └── conftest.py                    # [NEW] Shared fixtures
```

---

## Part 4: Phase 1 — Structural Refactor

### Goal
Extract logic from `webapp.py` into modules with no behavior change. Every existing test must pass without modification.

---

### Completed Implementation Notes (Changelog)

- 2026-04-11: Shared constants moved to `shared/constants.py` for one source of truth.
- 2026-04-11: Shared time helpers moved to `shared/time_utils.py`.
- 2026-04-11: Shared meet filters moved to `shared/meet_filters.py`.
- 2026-04-11: Infrastructure DB helpers moved to `infra/database.py`.
- 2026-04-11: SQLite runtime tuning added (WAL, busy timeout, foreign keys) in shared connectors.
- 2026-04-11: Runtime bootstrap logic moved to `infra/bootstrap.py`.
- 2026-04-11: Auth repository persistence logic moved to `auth/repository.py`.
- 2026-04-11: Auth service business logic moved to `auth/service.py`.
- 2026-04-11: Auth routes/middleware/context moved to `auth/web.py` registrar.
- 2026-04-11: Auth TypedDict models added in `auth/models.py`.
- 2026-04-11: Swimmer repository SQL moved to `swimmers/repository.py`.
- 2026-04-11: Swimmer orchestration logic moved to `swimmers/service.py`.
- 2026-04-11: Swimmer index/API routes moved to `swimmers/web.py` registrar.
- 2026-04-11: Swimmer TypedDict response models added in `swimmers/models.py`.
- 2026-04-11: Standards loader/bootstrap logic moved to `standards/loader.py`.
- 2026-04-11: Standards classification/service helpers moved to `standards/service.py`.
- 2026-04-11: National standards endpoint moved to `standards/web.py` registrar.
- 2026-04-11: Standards TypedDict models added in `standards/models.py`.
- 2026-04-11: Spreadsheet row builder logic moved to `spreadsheet/builder.py`.
- 2026-04-11: Spreadsheet orchestration moved to `spreadsheet/service.py`.
- 2026-04-11: Spreadsheet routes moved to `spreadsheet/web.py` registrar.
- 2026-04-11: Spreadsheet TypedDict models added in `spreadsheet/models.py`.
- 2026-04-11: HY3 service/upload helper logic moved to `hy3/service.py`.
- 2026-04-11: HY3 routes moved to `hy3/web.py` registrar.
- 2026-04-11: Route wiring consolidated in `webapp.py` via `register_app_routes`.
- 2026-04-11: Coach credentials switched to environment-variable configuration.
- 2026-04-11: Password hash CLI helper added via `python -m app.config --generate-hash`.
- 2026-04-11: Auth write transaction hardening added with explicit `BEGIN IMMEDIATE` and rollback/commit.
- 2026-04-11: Packaging discovery updated to include `app*`.
- 2026-04-11: Infra DB pragma verification tests added in `tests/test_infra_database.py`.
- 2026-04-11: Additional module-level auth/swimmers/standards/spreadsheet tests added and validated.
- 2026-04-11: API response contract tests added in `tests/test_api_contracts.py`.
- 2026-04-11: Endpoint x role auth matrix test added in `tests/test_routes_auth_matrix.py`.
- 2026-04-11: CI workflow added in `.github/workflows/ci.yml` with test and coverage gates.
- 2026-04-11: Dev optional dependency group added in `pyproject.toml` for pytest/cov and security middleware libs.
- 2026-04-12: Added `infra/migrations.py` with version tracking and transactional SQL migration execution.
- 2026-04-12: Added results/HY3 migration SQL files and removed runtime `ALTER TABLE` patching from init functions.
- 2026-04-12: Added CSRF token validation for `/login`, `/share-links`, `/share-links/<id>/revoke`, and `/test/upload/`.
- 2026-04-12: Added rate limits on login POST and share-link activation GET via `flask-limiter`.
- 2026-04-12: Added migration and security behavior coverage in `tests/test_infra_database.py` and updated integration tests for CSRF-protected forms.
- 2026-04-12: Slimmed `webapp.py` to a thin compatibility shim (29 lines) and moved app/runtime wiring into `app/factory.py` and `app/compat.py`.
- 2026-04-12: Added results migration `003_add_spreadsheet_query_indexes.sql` and SQL-side spreadsheet age-group filtering in `spreadsheet/repository.py`.
- 2026-04-12: Added `/health` endpoint via `infra/health.py` with schema versions, DB sizes, swimmer count, and HY3 member count.
- 2026-04-12: Added structured request logging middleware plus module-level logging across service layers.
- 2026-04-12: Added migration validation against a copied workspace results DB in `tests/test_infra_database.py`.

---

### 1.1 Extract shared utilities → `shared/`

- [x] **Create `shared/constants.py`**

Move from `webapp.py`:
```python
AGE_GROUPS: list[str]
STANDARD_LABEL_ORDER: list[str]
SPREADSHEET_COURSE_CODE: str
SPREADSHEET_COURSE: str
PARENT_SHARE_SCOPES: set[str]
PARENT_SHARE_SCOPE_RESULTS_PAGE: str
PARENT_SHARE_SCOPE_SPREADSHEET: str
PARENT_SHARE_SCOPE_SPREADSHEET_GROUP: str
SHARE_LINK_DEFAULT_HOURS: int
SHARE_LINK_DEFAULT_LABEL: str
MEET_STANDARD_RULES: tuple[dict[str, Any], ...]
FMC_2526_11_12_MEET_FILTERS: tuple[dict[str, Any], ...]
FMC_2526_MANUAL_MEET_FILTERS: dict[str, tuple[dict[str, Any], ...]]
FMC_TEAM_MEET_MIN_SWIMMERS: int
FMC_TEAM_MEET_KEYWORDS: tuple[str, ...]
```

- [x] **Create `shared/time_utils.py`**

Move from `webapp.py`:
```python
def age_group_for_age(age: int | None) -> str | None
def age_group_for_event_age(event_age: str | None) -> str | None
def standards_gender(gender: str) -> str | None
def standards_course(course: str | None) -> str | None
def standards_event_name(result: dict[str, Any]) -> str | None
def normalize_illinois_event_name(event: str) -> str | None
def illinois_age_label(age: int | None) -> str | None
def season_label(season_id: int | str | None) -> str
def event_sort_key(event_name: str) -> tuple[int, int]
def normalize_match_text(value: str | None) -> str
def compute_status(*, result_count: int, last_error: str | None) -> str
```

- [x] **Create `shared/meet_filters.py`**

Move from `webapp.py`:
```python
def manual_spreadsheet_meet_filters(*, season_id: int, age_group: str) -> tuple[dict[str, Any], ...]
def include_manual_spreadsheet_meet(*, filters: tuple[dict[str, Any], ...], meet_name: str | None, meet_date: str | None) -> bool
def likely_fmc_team_meet(meet_name: str | None) -> bool
def standard_context_text(result: dict[str, Any]) -> str
def resolve_standard_rule(result: dict[str, Any]) -> dict[str, Any] | None
```

---

### 1.2 Extract infrastructure → `infra/`

- [x] **Create `infra/database.py`**

Move from `webapp.py`:
```python
def connect_results_db(db_path: Path) -> sqlite3.Connection
def connect_hy3_db(db_path: Path) -> sqlite3.Connection
def migrate_hy3_tables(*, results_db_path: Path, hy3_db_path: Path) -> None
```

Re-export `connect_standards_db` from `intake.standards`:
```python
from intake.standards import connect_standards_db
```

---

### 1.3 Extract auth → `auth/`

- [x] **Create `auth/models.py`**

```python
from typing import Any, TypedDict

class ShareLinkRow(TypedDict):
    share_link_id: int
    token_hash: str
    label: str
    created_by: str
    created_at: str
    expires_at: str
    last_used_at: str | None
    use_count: int
    max_uses: int | None
    share_scope: str
    allowed_season_id: int | None
    allowed_gender: str | None
    allowed_age_group: str | None
    revoked_at: str | None

class ParentPermissions(TypedDict):
    share_link_id: int
    scope: str
    allowed_season_id: int | None
    allowed_gender: str
    allowed_age_group: str
```

- [x] **Create `auth/repository.py`**

Move from `webapp.py`:
```python
def init_auth_db(connection: sqlite3.Connection) -> None
def fetch_share_link_by_id(connection: sqlite3.Connection, share_link_id: int) -> dict[str, Any] | None
def fetch_share_link_by_token_hash(connection: sqlite3.Connection, token_hash: str) -> dict[str, Any] | None
def create_share_link(connection, *, token_hash, label, created_by, expires_hours, max_uses, share_scope, allowed_season_id, allowed_gender, allowed_age_group) -> int
def revoke_share_link(connection: sqlite3.Connection, share_link_id: int) -> None
def list_share_links(connection: sqlite3.Connection) -> list[dict[str, Any]]
def increment_share_link_usage(connection: sqlite3.Connection, share_link_id: int) -> None
```

- [x] **Create `auth/service.py`**

Move from `webapp.py`:
```python
def hash_share_token(token: str) -> str
def is_expired(iso_timestamp: str | None) -> bool
def is_share_link_active(row: dict[str, Any]) -> bool
def can_activate_share_link(row: dict[str, Any]) -> bool
def normalize_parent_share_scope(scope: str | None) -> str
def parent_share_scope_label(scope: str | None) -> str
def share_link_landing_path(row: dict[str, Any]) -> str
def build_parent_permissions(row: dict[str, Any]) -> dict[str, Any]
def is_safe_next_path(value: str | None) -> bool
def verify_coach_credentials(email: str, password: str) -> bool
```

- [x] **Create `auth/routes.py` (implemented as `auth/web.py` route registrar)**

Extract as a Flask Blueprint named `"auth"`:
```python
auth_bp = Blueprint("auth", __name__)

# Routes:
# POST /login
# GET/POST /logout
# GET /share/access/<token>
# GET/POST /share-links
# POST /share-links/<id>/revoke
```

Each route handler calls into `auth.service` and `auth.repository`. No raw SQL in route handlers.

---

### 1.4 Extract swimmers → `swimmers/`

- [x] **Create `swimmers/models.py`**

```python
class SwimmerSummary(TypedDict):
    swimmer_id: int
    name: str
    gender: str
    swimmer_age: int | None
    age_group: str | None
    status: str
    result_count: int
    event_count: int
    meet_count: int
    latest_meet_date: str | None
    courses: list[str]

class SwimmerDetail(TypedDict):
    swimmer: dict[str, Any]
    results: list[dict[str, Any]]
    available_courses: list[str]
    available_seasons: list[int]
    available_age_groups: list[str]
```

- [x] **Create `swimmers/repository.py`**

Move from `webapp.py`:
```python
def fetch_swimmer_summaries_query(connection, *, search="", gender="", age_group="") -> list[dict[str, Any]]
def fetch_swimmer_detail_query(connection, swimmer_id, *, event_search="", course="", season_id="", pb_only=False) -> dict[str, Any] | None
def available_seasons(connection: sqlite3.Connection) -> list[dict[str, Any]]
```

- [x] **Create `swimmers/service.py`**

Move from `webapp.py`:
```python
def fetch_swimmer_summaries(connection, *, search="", gender="", age_group="") -> list[dict[str, Any]]
    # Calls repository, applies compute_status, age_group_for_age, filters non-ready

def fetch_swimmer_detail(connection, swimmer_id, *, event_search="", course="", season_id="", pb_only=False) -> dict[str, Any] | None
    # Calls repository, applies classify_standard, classify_illinois_qualifiers
```

- [x] **Create `swimmers/routes.py` (implemented as `swimmers/web.py` route registrar)**

Extract as a Flask Blueprint named `"swimmers"`:
```python
swimmers_bp = Blueprint("swimmers", __name__)

# Routes:
# GET /api/swimmers
# GET /api/swimmers/<int:swimmer_id>
# GET /              (index page)
```

---

### 1.5 Extract standards → `standards/`

- [x] **Create `standards/__init__.py`**

- [x] **Create `standards/loader.py`**

Move from `webapp.py`:
```python
def set_active_standards_db_path(db_path: Path) -> None
def ensure_standards_db(db_path: Path) -> None

@lru_cache(maxsize=1)
def load_national_standards() -> dict[tuple[str, str, str, str], list[dict[str, Any]]]

@lru_cache(maxsize=1)
def load_illinois_standards() -> dict[tuple[str, str, str, str, str], dict[str, Any]]
```

- [x] **Create `standards/service.py`**

Move from `webapp.py`:
```python
def classify_standard(result: dict[str, Any], gender: str) -> dict[str, Any]
def classify_illinois_qualifiers(result: dict[str, Any], gender: str) -> dict[str, Any]
def national_standards_payload() -> list[dict[str, Any]]
def spreadsheet_columns(age_group: str, gender: str, *, course: str) -> list[str]
def spreadsheet_standard_rows(age_group, gender, columns, *, course) -> list[dict[str, Any]]
def spreadsheet_cut_rows(age: int | None, gender: str, columns: list[str], *, course: str) -> list[dict[str, Any]]
def spreadsheet_cell_payload(row: dict[str, Any], gender: str) -> dict[str, Any]
```

- [x] **Create `standards/models.py`**

```python
class StandardClassification(TypedDict):
    standard_label: str | None
    standard_class: str
    age_group: str | None
    standard_profile: str | None

class IllinoisQualification(TypedDict):
    illinois_age_label: str | None
    regional_cut: str | None
    regional_qualified: bool
    age_group_cut: str | None
    age_group_qualified: bool
```

- [x] **Create `standards/routes.py` (implemented as `standards/web.py` route registrar)**

Extract as a Flask Blueprint named `"standards"`:
```python
standards_bp = Blueprint("standards", __name__)

# Routes:
# GET /api/national-standards
```

---

### 1.6 Extract spreadsheet → `spreadsheet/`

- [x] **Create `spreadsheet/models.py`**

```python
class SpreadsheetFilters(TypedDict):
    season_id: int | None
    season_label: str
    gender: str
    age_group: str
    course: str

class SpreadsheetPayload(TypedDict):
    filters: SpreadsheetFilters
    columns: list[str]
    standard_rows: list[dict[str, Any]]
    top_cut_rows: list[dict[str, Any]]
    athletes: list[dict[str, Any]]
```

- [x] **Create `spreadsheet/builder.py`**

Move the inner logic of `build_spreadsheet_payload` (lines 844–1060 of `webapp.py`):
```python
def build_athlete_rows(
    rows: list[dict[str, Any]],
    *,
    columns: list[str],
    gender: str,
    age_group: str,
    season_id: int,
    manual_filters: tuple[dict[str, Any], ...],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]
    # Returns (athletes, sorted_season_meets)
```

- [x] **Create `spreadsheet/service.py`**

Move from `webapp.py`:
```python
def build_spreadsheet_payload(connection, *, season_id="", gender="", age_group="") -> dict[str, Any]
```

This calls `swimmers/repository.py` for SQL, `standards/service.py` for classification, and `spreadsheet/builder.py` for aggregation.

- [x] **Create `spreadsheet/routes.py` (implemented as `spreadsheet/web.py` route registrar)**

Extract as a Flask Blueprint named `"spreadsheet"`:
```python
spreadsheet_bp = Blueprint("spreadsheet", __name__)

# Routes:
# GET /spreadsheet   (page)
# GET /api/spreadsheet/options
# GET /api/spreadsheet
```

---

### 1.7 Extract HY3 sandbox → `hy3/`

- [x] **Create `hy3/service.py`**

Move from `webapp.py`:
```python
def save_uploaded_hy3_files(upload_dir: Path, uploaded_files: list[Any]) -> list[Path]
def hy3_display_name(row: dict[str, Any]) -> str
def hy3_summary_counts(connection: sqlite3.Connection) -> dict[str, int]
```

- [x] **Create `hy3/routes.py` (implemented as `hy3/web.py` route registrar)**

Extract as a Flask Blueprint named `"hy3"`:
```python
hy3_bp = Blueprint("hy3", __name__)

# Routes:
# GET /test/
# GET/POST /test/upload/
# POST /api/hy3/import
```

---

### 1.8 Create app factory → `app/`

- [x] **Create `app/config.py`**

```python
from dataclasses import dataclass, field
from pathlib import Path
import os
from werkzeug.security import generate_password_hash

@dataclass
class AppConfig:
    results_db_path: Path = Path("results/fmc_swimcloud.sqlite")
    hy3_db_path: Path = Path("results/hy3_swimmers.sqlite")
    standards_db_path: Path = Path("standards/standards.sqlite")
    secret_key: str = field(default_factory=lambda: os.getenv(
        "SWIMRESULTS_SECRET_KEY", "swimresults-local-dev-secret"))
    coach_email: str = field(default_factory=lambda: os.getenv(
        "COACH_LOGIN_EMAIL", "example@example.com"))
    coach_password_hash: str = field(default_factory=lambda: os.getenv(
        "COACH_LOGIN_PASSWORD_HASH", generate_password_hash("1234")))
    session_lifetime_hours: int = 12
    hy3_upload_dir: Path = Path("results/hy3_uploads")
```

- [x] **Create `app/factory.py`**

```python
def create_app(config: AppConfig | None = None) -> Flask:
    """App factory that:
    1. Creates Flask app
    2. Loads config
    3. Registers blueprints (auth_bp, swimmers_bp, spreadsheet_bp, standards_bp, hy3_bp)
    4. Registers before_request middleware
    5. Registers context processor
    6. Runs startup tasks (ensure_standards_db, migrate_hy3_tables)
    """
```

- [x] **Create `app/middleware.py`** (superseded: equivalent auth enforcement lives in `auth/web.py` route registrar)

Move from `webapp.py`:
```python
def make_auth_enforcer(app: Flask) -> Callable:
    """Returns the before_request function that enforces auth."""

def auth_context() -> dict[str, Any]:
    """Template context processor for auth state."""
```

- [x] **Create `app/errors.py`** (superseded: equivalent unauthorized/forbidden responses live in `auth/web.py`)

Move from `webapp.py`:
```python
def unauthorized_response() -> Response | tuple[Response, int]
def forbidden_response() -> Response | tuple[Response, int]
```

---

### 1.9 Update `webapp.py` to thin wrapper

- [x] **Slim down `webapp.py`**

```python
from app.config import AppConfig
from app.factory import create_app as _create_app

# Backward-compatible create_app signature for existing tests
def create_app(db_path=..., hy3_db_path=..., standards_db_path=...) -> Flask:
    config = AppConfig(
        results_db_path=db_path,
        hy3_db_path=hy3_db_path,
        standards_db_path=standards_db_path,
    )
    return _create_app(config)

# Re-export everything that test_webapp.py imports for backward compatibility
from swimmers.service import fetch_swimmer_summaries, fetch_swimmer_detail
from spreadsheet.service import build_spreadsheet_payload
from standards.service import (
    classify_standard,
    classify_illinois_qualifiers,
    spreadsheet_cell_payload,
    spreadsheet_cut_rows,
)
```

---

### 1.10 Create test infrastructure

- [ ] **Create `tests/conftest.py`** (deferred: test suite currently uses `unittest` class fixtures)

```python
import pytest
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

@pytest.fixture
def tmp_dir():
    with TemporaryDirectory() as d:
        yield Path(d)

@pytest.fixture
def results_db(tmp_dir):
    """Returns a connection to a fresh results DB with schema initialized."""

@pytest.fixture
def hy3_db(tmp_dir):
    """Returns a connection to a fresh HY3 DB with schema initialized."""

@pytest.fixture
def app(results_db, hy3_db):
    """Returns a configured Flask test app."""

@pytest.fixture
def coach_client(app):
    """Returns a test client already logged in as coach."""

@pytest.fixture
def sample_swimmers(results_db):
    """Inserts Alice + Ben sample data. Returns swimmer IDs."""
```

- [x] **Create `tests/test_auth_service.py`**

```python
# Tests for:
# - hash_share_token
# - is_expired
# - is_share_link_active / can_activate_share_link
# - normalize_parent_share_scope
# - verify_coach_credentials
# - build_parent_permissions
```

- [x] **Create `tests/test_auth_repository.py`**

```python
# Tests for:
# - create_share_link -> fetch_share_link_by_id roundtrip
# - fetch_share_link_by_token_hash
# - revoke_share_link
# - list_share_links ordering
# - increment_share_link_usage
```

- [x] **Create `tests/test_swimmer_service.py`**

```python
# Tests for:
# - fetch_swimmer_summaries filtering (gender, age_group, search)
# - fetch_swimmer_summaries excludes non-ready swimmers
# - fetch_swimmer_detail returns classification
# - fetch_swimmer_detail pb_only filter
```

- [x] **Create `tests/test_spreadsheet_service.py`**

```python
# Tests for:
# - build_spreadsheet_payload with valid filters
# - build_spreadsheet_payload empty when missing filters
# - build_spreadsheet_payload meet filtering logic
# - build_spreadsheet_payload athlete ordering
```

- [x] **Create `tests/test_standards_service.py`**

```python
# Tests for:
# - classify_standard national fallback
# - classify_standard illinois age group match
# - classify_illinois_qualifiers regional + age group
# - spreadsheet_cut_rows returns correct labels
# - spreadsheet_cell_payload includes qualifier flags
```

---

### Phase 1 Exit Criteria

- [x] All existing `test_webapp.py` tests pass (715 lines, no modifications to test file)
- [x] All existing `test_fmc.py`, `test_gomotion.py`, `test_hy3tosqlite.py`, `test_standards.py` pass
- [x] New module-level tests pass
- [x] `webapp.py` is < 50 lines (thin re-export wrapper)
- [x] No route handler contains raw SQL
- [x] No route handler contains business logic beyond request parsing + response formatting
- [x] `python -m pytest tests/` runs clean

---

## Part 5: Phase 2 — Data Reliability & Security Hardening

### 2.1 Migration system

- [x] **Create `infra/migrations.py`**

```python
def get_schema_version(connection: sqlite3.Connection) -> int
def set_schema_version(connection: sqlite3.Connection, version: int) -> None
def run_migrations(connection: sqlite3.Connection, migrations_dir: Path) -> int
    # Reads numbered .sql files, applies any with version > current
    # Each migration runs in a transaction
    # Returns number of migrations applied
```

- [x] **Create migration SQL files for legacy column backfills**

Created:
- `migrations/results/001_add_results_age_columns.sql`
- `migrations/results/002_add_share_links_scope_columns.sql`
- `migrations/hy3/001_add_hy3_fmc_columns.sql`

`schema_version` is managed by `infra/migrations.py` (`get_schema_version` / `set_schema_version`).

- [x] **Remove runtime schema patching from `init_auth_db`, `init_db`, `init_hy3_db`**

Replace `ALTER TABLE ... ADD COLUMN` blocks with migration files. Keep `CREATE TABLE IF NOT EXISTS` for bootstrapping but freeze column lists.

- [x] **Add migration tests coverage** (implemented in `tests/test_infra_database.py`)

```python
# - Fresh DB -> all migrations apply cleanly
# - Idempotent: running migrations twice is safe
# - Old DB (v1) migrates to latest
```

---

### 2.2 Database hardening

- [x] **Add WAL mode and busy timeout to all `connect_*` functions**

```python
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("PRAGMA busy_timeout=5000")
connection.execute("PRAGMA foreign_keys=ON")
```

- [x] **Add explicit transaction boundaries in repository write methods**

Wrap multi-step writes in `connection.execute("BEGIN IMMEDIATE")` / `connection.commit()` with rollback on error.

---

### 2.3 Credential hardening

- [x] **Move coach credentials to environment variables**

`app/config.py` reads from env:
```
COACH_LOGIN_EMAIL=...
COACH_LOGIN_PASSWORD_HASH=...  # Werkzeug generate_password_hash output
```

- [x] **Remove hardcoded credentials from `webapp.py`** (lines 116–118)

- [x] **Add a CLI helper to generate password hash**

```bash
python -m app.config --generate-hash
```

---

### 2.4 CSRF protection

- [x] **Add Flask-WTF or manual CSRF tokens to state-changing forms**

Target forms:
- `/login` POST
- `/share-links` POST
- `/share-links/<id>/revoke` POST
- `/test/upload/` POST

---

### 2.5 Rate limiting

- [x] **Add `flask-limiter` to login and share-link access routes**

```python
limiter = Limiter(key_func=get_remote_address)

@auth_bp.route("/login", methods=["POST"])
@limiter.limit("10/minute")
def login(): ...

@auth_bp.get("/share/access/<token>")
@limiter.limit("20/minute")
def share_access(token): ...
```

---

### Phase 2 Exit Criteria

- [x] Migration from fresh DB succeeds
- [x] Migration from existing production DB succeeds (test with copy)
- [x] CSRF tokens present on all POST forms
- [x] Login rate limit fires after 10 rapid attempts
- [x] No credentials in source code
- [x] WAL mode confirmed via `PRAGMA journal_mode` check in test

---

## Part 6: Phase 3 — API Contracts & Quality Gates

### 3.1 Response schemas

- [x] **Create `swimmers/models.py` response TypedDicts** (done in Phase 1)
- [x] **Create `spreadsheet/models.py` response TypedDicts** (done in Phase 1)

- [x] **Create `tests/test_api_contracts.py`**

```python
# For each API endpoint, verify:
# - Required fields present in response
# - Field types match (int, str, list, null)
# - No extra undocumented fields leak through
#
# Endpoints to test:
# - GET /api/swimmers
# - GET /api/swimmers/<id>
# - GET /api/spreadsheet
# - GET /api/spreadsheet/options
# - GET /api/national-standards
```

---

### 3.2 Auth matrix tests

- [x] **Create `tests/test_routes_auth_matrix.py`**

```
For each endpoint x role combination, verify expected status code:

Roles: anonymous, coach, parent_results, parent_spreadsheet_all, parent_spreadsheet_group

Matrix:
| Endpoint                      | anon | coach | parent_results | parent_sheet_all | parent_sheet_group |
|-------------------------------|------|-------|----------------|------------------|--------------------|
| GET /                         | 302  | 200   | 200            | 403              | 403                |
| GET /spreadsheet              | 302  | 200   | 403            | 200              | 200                |
| GET /api/swimmers             | 401  | 200   | 200            | 403              | 403                |
| GET /api/swimmers/<id>        | 401  | 200   | 200            | 403              | 403                |
| GET /api/spreadsheet          | 401  | 200   | 403            | 200              | 200                |
| GET /api/spreadsheet/options  | 401  | 200   | 403            | 200              | 200                |
| GET /api/national-standards   | 401  | 200   | 200            | 200              | 200                |
| GET /test/                    | 302  | 200   | 403            | 403              | 403                |
| POST /test/upload/            | 302  | 200   | 403            | 403              | 403                |
| POST /api/hy3/import          | 401  | 200   | 403            | 403              | 403                |
| GET/POST /share-links         | 302  | 200   | 403            | 403              | 403                |
| POST /share-links/<id>/revoke | 302  | 200   | 403            | 403              | 403                |
| POST /login                   | 200  | 302   | 200            | 200              | 200                |
| GET /logout                   | 302  | 302   | 302            | 302              | 302                |
```

---

### 3.3 CI pipeline

- [x] **Create `.github/workflows/ci.yml`**

```yaml
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: pip install -e '.[dev]'
      - run: python -m pytest tests/ --tb=short -q
      - run: python -m pytest tests/ --cov=. --cov-report=term-missing --cov-fail-under=70
```

- [x] **Add `[project.optional-dependencies]` dev group to `pyproject.toml`**

```toml
[project.optional-dependencies]
dev = ["pytest", "pytest-cov", "flask-wtf", "flask-limiter"]
```

---

### Phase 3 Exit Criteria

- [x] All contract tests pass
- [x] Auth matrix test covers all endpoint x role combinations
- [x] CI pipeline runs on push and PR
- [x] Coverage >= 70%

---

## Part 7: Phase 4 — Performance & Operational Readiness

### 4.1 SQL optimization

- [x] **Profile `build_spreadsheet_payload` with representative data**

Measured on workspace data (31 swimmers x up to 68 meets x 22 events): `47.84ms`.

- [x] **Push age_group filtering into SQL** in `spreadsheet/repository.py`

Implemented in `spreadsheet/repository.py` via SQL WHERE clause constraints:
```sql
WHERE r.season_id = ? AND s.gender = ? AND s.swimmer_age BETWEEN ? AND ?
```

- [x] **Add index for spreadsheet query hot path**

```sql
CREATE INDEX IF NOT EXISTS idx_results_season_swimmer
ON results (season_id, swimmer_id, event_course);
```

---

### 4.2 Health endpoint

- [x] **Create `infra/health.py`**

```python
def register_health_routes(app: Flask) -> None:
    @app.get("/health")
    def health():
        return jsonify({
            "status": "ok",
            "schema_version": get_schema_version(...),
            "db_size_bytes": ...,
            "swimmer_count": ...,
        })
```

---

### 4.3 Structured logging

- [x] **Add Python `logging` to all service modules**

Replace `print()` calls with `logger.info()` / `logger.warning()`.

- [x] **Add request logging middleware**

Log method, path, status code, duration for each request.

---

### Phase 4 Exit Criteria

- [x] Spreadsheet payload < 500ms for 30 swimmers x 12 meets
- [x] `/health` returns 200 with schema version and DB stats
- [x] No `print()` calls remain outside of CLI `main()` functions
- [x] Request logs show method, path, status, duration

---

## Part 8: Dependency Summary

### New dependencies (add to `pyproject.toml`)

| Package | Phase | Purpose |
|---|---|---|
| `flask-wtf` | 2 | CSRF protection |
| `flask-limiter` | 2 | Rate limiting |
| `pytest` | 1 | Test runner (move from implicit to explicit) |
| `pytest-cov` | 3 | Coverage reporting |

### No new dependencies needed for

- Migration system (hand-rolled)
- App factory pattern (Flask built-in)
- Blueprints (Flask built-in)
- TypedDicts (stdlib `typing`)

---

## Part 9: Execution Order Within Phase 1

This is the recommended sequence to minimize merge conflicts and maximize confidence:

1. `shared/constants.py` + `shared/time_utils.py` + `shared/meet_filters.py` — pure moves, no consumers change
2. `infra/database.py` — pure move
3. `standards/loader.py` + `standards/service.py` + `standards/models.py` — self-contained domain
4. `auth/models.py` + `auth/repository.py` + `auth/service.py` — self-contained domain
5. `swimmers/models.py` + `swimmers/repository.py` + `swimmers/service.py`
6. `spreadsheet/models.py` + `spreadsheet/builder.py` + `spreadsheet/service.py`
7. `hy3/service.py`
8. Create all route Blueprints (`auth/routes.py`, `swimmers/routes.py`, etc.)
9. `app/config.py` + `app/factory.py` + `app/middleware.py` + `app/errors.py`
10. Slim `webapp.py` to thin wrapper
11. Run `test_webapp.py` — must pass without changes
12. Write new module-level tests

Each step should be a single commit with all existing tests passing.
