# Alpine.js Migration Guide

Status: implemented in the live app (2026-04-12). References to legacy `app.js` in this document are migration context only.

Migration completion checklist:
- [x] Alpine loaded globally in `templates/base.html`.
- [x] Shared helper module added as `static/lib.js`.
- [x] Navigation converted to Alpine (`static/nav.js`).
- [x] Results page converted to Alpine (`static/results.js`, `templates/index.html`).
- [x] Spreadsheet page converted to Alpine (`static/sheet.js`, `templates/spreadsheet.html`).
- [x] Share-links scope toggling converted to Alpine (`templates/share_links.html`).
- [x] Legacy results script removed (`static/app.js`).
- [x] Relay manager page added (`static/relays.js`, `templates/relays.html`).
- [x] Contextual share modal added (`static/share.js`, `templates/_context_share.html`).
- [x] Role-aware Quick Tour added (`templates/help.html`, `static/walkthrough.js`).
- [x] Spreadsheet filter selects use page-owned styling and responsive four/two/one-column layouts.
- [x] Team Results provides stable Swimmers and Group Times URLs while remembering the coach's last subview.
- [x] Import Center and Season Meets use dedicated domain modules and page-owned Alpine/CSS without adding a build step.
- [x] Internal links and server-backed forms use one progressive app-shell navigator, including club tools, authentication, and the global Admin panel. Downloads, logout, external links, and Alpine-owned forms retain their purpose-built behavior (`static/dynamic_pages.js`).
- [x] Team Results keeps Swimmers and Group Times mounted in one browser workspace after first use, so view switching preserves Alpine state, scroll position, selected swimmers, generated sheets, and filters (`static/team_results.js`). Relay Builder is the third related view and opens as its own interactive page (`static/relays.js`).

This document specifies how to migrate the swimresults frontend from vanilla JS to Alpine.js. It is written as exact instructions that an AI should follow, with concrete code examples using the real data structures and API endpoints in this project.

---

## Setup

### 1. Add Alpine.js to `base.html`

Add one `<script>` tag in the `<head>`, **before** the CSS:

```html
<script defer src="https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js"></script>
```

The `defer` attribute is required — Alpine scans the DOM on load.

### 2. File structure after migration

```
static/
├── app.css              Global design system + help page styles
├── sheet.css            Spreadsheet-specific styles (grid, cell inspector, standards band)
├── lib.js               Shared utilities (SwimLib namespace)
├── nav.js               Alpine component: sidebar navigation
├── dynamic_pages.js     Fetches and replaces the server-rendered app shell without a document reload
├── team_results.js      Keeps both Team Results views mounted after first use
├── results.js           Alpine component: results page
├── sheet.js             Alpine component: spreadsheet page
├── relays.js            Alpine component: relay manager page
└── share.js             Alpine component: contextual share modal
```

The page-specific JS files define `Alpine.data()` components. The HTML wires them via `x-data` attributes. The CSS is **not changed at all** — Alpine controls visibility and classes, the existing CSS rules still apply.

All component registrations load from `base.html` before Alpine boots. This is required because app-shell navigation does not execute scripts from a fetched document. `dynamic_pages.js` destroys the outgoing Alpine tree, replaces `.app-shell`, refreshes page metadata and `SwimContext`, initializes the incoming Alpine tree, and updates browser history. Normal links and forms remain usable if JavaScript is unavailable.

---

## Core Patterns

Every interactive section of the app follows the same pattern:

### Pattern: Alpine component

```js
// In a .js file loaded before Alpine initializes
document.addEventListener("alpine:init", () => {
  Alpine.data("componentName", () => ({
    // Reactive state (replaces the `const state = {}` objects)
    items: [],
    selected: null,
    loading: false,
    error: null,

    // Lifecycle (replaces the IIFE at the bottom of the file)
    async init() {
      await this.load();
    },

    // Methods (replaces standalone functions)
    async load() {
      this.loading = true;
      try {
        const data = await this.fetchJson("/api/endpoint");
        this.items = data.items;
      } catch (err) {
        this.error = err.message;
      } finally {
        this.loading = false;
      }
    },

    async fetchJson(url) {
      const res = await fetch(url);
      if (!res.ok) throw new Error(`Request failed: ${res.status}`);
      return res.json();
    },
  }));
});
```

```html
<!-- In the Jinja template -->
<div x-data="componentName">
  <!-- Loading skeleton -->
  <template x-if="loading">
    <div class="skeleton-card">...</div>
  </template>

  <!-- Error state -->
  <template x-if="error">
    <div class="callout" x-text="error"></div>
  </template>

  <!-- List rendering -->
  <template x-for="item in items" :key="item.id">
    <div @click="selected = item.id" :class="{ active: selected === item.id }">
      <span x-text="item.name"></span>
    </div>
  </template>
</div>
```

### Pattern: Shared utilities

Pure functions that don't need reactivity go into `lib.js`. These are imported by all page components:

```js
// static/lib.js — loaded before Alpine component files

window.SwimLib = {
  clubUrl(path) {
    // Prefix tenant routes with the club rendered into the current tab.
  },

  escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  },

  async fetchJson(url) {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`Request failed: ${res.status}`);
    return res.json();
  },

  debounce(fn, wait = 200) {
    let timeout = null;
    return (...args) => {
      clearTimeout(timeout);
      timeout = setTimeout(() => fn(...args), wait);
    };
  },

  formatTime(result) {
    const seconds = Number(result.time_seconds);
    if (Number.isNaN(seconds) || seconds <= 0) {
      const raw = String(result.time_text || "").trim();
      if (!raw) return "—";
      const parsed = Number(raw);
      if (!Number.isNaN(parsed)) {
        return parsed >= 60
          ? SwimLib.formatTime({ time_seconds: parsed })
          : parsed.toFixed(2);
      }
      return raw;
    }
    const min = Math.floor(seconds / 60);
    const sec = seconds - min * 60;
    return min > 0
      ? `${min}:${sec.toFixed(2).padStart(5, "0")}`
      : sec.toFixed(2);
  },

  formatDate(value) {
    if (!value) return "—";
    const m = String(value).match(/^(\d{4})-(\d{2})-(\d{2})/);
    return m ? `${m[2]}/${m[3]}/${m[1].slice(-2)}` : String(value);
  },

  seasonLabel(seasonId) {
    const id = Number(seasonId);
    if (Number.isNaN(id) || id < 1) return String(seasonId ?? "");
    const start = 1996 + id;
    return `${String(start).slice(-2)}-${String(start + 1).slice(-2)}`;
  },

  ageGroupForAge(age) {
    const n = Number(age);
    if (Number.isNaN(n)) return null;
    if (n <= 10) return "10 & under";
    if (n <= 12) return "11-12";
    if (n <= 14) return "13-14";
    if (n <= 16) return "15-16";
    return "17-18";
  },

  // Standards classification map — loaded once, shared across pages
  standardsMap: new Map(),

  loadStandards(rows) {
    this.standardsMap = new Map(
      (rows || []).map(r => [
        [r.age_group, r.gender, r.event, r.course].join("|"),
        r.standards || [],
      ])
    );
  },

  classifyStandard(result, swimmer) {
    if (result.standard_label || result.standard_class) {
      return {
        label: result.standard_label || null,
        cssClass: result.standard_class || "standard-none",
      };
    }
    const ageGroup =
      this.ageGroupForAge(result.swimmer_age) ||
      this.ageGroupForAge(result.current_swimmer_age) ||
      swimmer.age_group;
    const genderMap = { M: "Male", F: "Female" };
    const gender = genderMap[swimmer.gender] || null;
    const strokeMap = { 1:"FR", 2:"BK", 3:"BR", 4:"FL", 5:"IM", 6:"FR-R", 7:"MED-R" };
    const stroke = strokeMap[result.event_stroke];
    const dist = result.event_distance;
    const event = stroke && dist ? `${dist} ${stroke}` : null;
    const courseMap = { Y:"SCY", L:"LCM", S:"SCM", M:"SCM" };
    const course = courseMap[result.event_course] || null;
    const time = Number(result.time_seconds);
    if (!ageGroup || !gender || !event || !course || Number.isNaN(time)) {
      return { label: null, cssClass: "standard-none" };
    }
    const key = [ageGroup, gender, event, course].join("|");
    const candidates = this.standardsMap.get(key) || [];
    const match = candidates.find(c => time <= Number(c.seconds));
    const label = match ? match.label : null;
    return {
      label,
      cssClass: `standard-${String(label || "none").toLowerCase()}`,
    };
  },
};
```

All tenant-scoped frontend requests must pass their route through `SwimLib.clubUrl()`. Do not call a bare `/api/...` or `/manage/...` URL: administrators can keep multiple clubs open in separate tabs, and session-derived tenant routing would let one tab drift into another club.

---

## Component 1: Navigation Sidebar (`nav.js`)

This replaces the inline `<script>` block in `base.html`.

### State

```js
// static/nav.js
document.addEventListener("alpine:init", () => {
  Alpine.data("appNav", () => ({
    mobileOpen: false,
    collapsed: false,
    storageKey: "swimresults.navCollapsed",

    init() {
      // Restore collapsed state on desktop
      if (!this.isMobile()) {
        try {
          this.collapsed = localStorage.getItem(this.storageKey) === "1";
        } catch (e) { /* ignore */ }
      }
    },

    isMobile() {
      return window.matchMedia("(max-width: 768px)").matches;
    },

    openMobile() {
      if (!this.isMobile()) return;
      this.mobileOpen = true;
      document.body.style.overflow = "hidden";
    },

    closeMobile() {
      this.mobileOpen = false;
      document.body.style.overflow = "";
    },

    toggleCollapse() {
      if (this.isMobile()) return;
      this.collapsed = !this.collapsed;
      try {
        localStorage.setItem(this.storageKey, this.collapsed ? "1" : "0");
      } catch (e) { /* ignore */ }
    },
  }));
});
```

### Template (`base.html`)

```html
<div class="app-shell {% block shell_class %}{% endblock %}{% if show_nav %} with-nav{% endif %}"
     {% if show_nav %}x-data="appNav" :class="{ 'nav-collapsed': collapsed }"{% endif %}>

  {% if show_nav %}
  <!-- Mobile hamburger header -->
  <header class="app-header" @click="openMobile()">
    <button class="nav-toggle" aria-label="Open navigation">
      <span class="nav-toggle-bar"></span>
      <span class="nav-toggle-bar"></span>
      <span class="nav-toggle-bar"></span>
    </button>
    <span class="app-header-title">FMC Swim</span>
  </header>

  <!-- Backdrop -->
  <div class="nav-backdrop"
       x-show="mobileOpen"
       x-transition.opacity
       @click="closeMobile()"></div>

  <!-- Sidebar nav -->
  <nav class="app-nav"
       :class="{ 'nav-open': mobileOpen }">
    <div class="nav-header">
      <span class="nav-header-title">FMC Swim</span>
      <button class="nav-collapse-toggle"
              @click="toggleCollapse()"
              :aria-pressed="collapsed"
              x-text="collapsed ? '›' : '‹'"></button>
      <button class="nav-close" @click="closeMobile()">&times;</button>
    </div>
    <!-- Links unchanged — they are server-rendered by Jinja -->
    <a class="app-nav-link ..." href="..." @click="closeMobile()">
      <svg class="nav-icon" ...></svg>
      <span class="nav-link-label">Results</span>
    </a>
    <!-- ... more links ... -->
  </nav>
  {% endif %}

  <div class="app-main">
    {% block content %}{% endblock %}
  </div>
</div>
```

**Key principle:** The nav links themselves are still server-rendered by Jinja (`{% if is_coach %}`). Alpine only controls open/close/collapse state. The `@click="closeMobile()"` on each link auto-closes the sidebar on mobile navigation.

---

## Component 2: Results Page (`results.js`)

This replaces `app.js` (475 lines). The Alpine version will be shorter because reactive state eliminates all the manual `getElementById`, `innerHTML`, and `classList.toggle` calls.

### State

```js
document.addEventListener("alpine:init", () => {
  Alpine.data("resultsApp", () => ({
    // Roster state
    swimmers: [],
    swimmersLoading: true,
    selectedId: null,

    // Filters
    search: "",
    gender: "",
    ageGroup: "",

    // Detail state
    detail: null,
    detailLoading: false,
    detailError: null,

    // Detail filters
    eventSearch: "",
    courseFilter: "",
    seasonFilter: "",
    pbOnly: false,

    // Mobile
    detailActive: false,

    // Debounced loaders (set in init)
    _debouncedLoadSwimmers: null,
    _debouncedLoadDetail: null,

    async init() {
      this._debouncedLoadSwimmers = SwimLib.debounce(() => this.loadSwimmers(), 200);
      this._debouncedLoadDetail = SwimLib.debounce(() => this.loadDetail(), 200);

      const standards = await SwimLib.fetchJson("/api/national-standards");
      SwimLib.loadStandards(standards.standards);
      await this.loadSwimmers();
    },

    // ---- Roster ----

    swimmerQuery() {
      const p = new URLSearchParams({
        search: this.search.trim(),
        gender: this.gender,
        age_group: this.ageGroup,
      });
      return `/api/swimmers?${p}`;
    },

    async loadSwimmers() {
      this.swimmersLoading = true;
      try {
        const data = await SwimLib.fetchJson(this.swimmerQuery());
        this.swimmers = data.swimmers;
        if (this.selectedId && !this.swimmers.some(s => s.swimmer_id === this.selectedId)) {
          this.selectedId = null;
        }
        if (this.selectedId) {
          await this.loadDetail();
        } else {
          this.detail = null;
        }
      } catch (err) {
        this.swimmers = [];
        this.selectedId = null;
        this.detail = null;
      } finally {
        this.swimmersLoading = false;
      }
    },

    selectSwimmer(id) {
      this.selectedId = id;
      this.detailActive = true; // shows detail on mobile
      this.loadDetail();
    },

    backToRoster() {
      this.detailActive = false;
    },

    // ---- Detail ----

    detailQuery() {
      const p = new URLSearchParams({
        event_search: this.eventSearch.trim(),
        course: this.courseFilter,
        season_id: this.seasonFilter,
        pb_only: this.pbOnly ? "1" : "",
      });
      return `/api/swimmers/${this.selectedId}?${p}`;
    },

    async loadDetail() {
      if (!this.selectedId) {
        this.detail = null;
        return;
      }
      this.detailLoading = true;
      this.detailError = null;
      try {
        this.detail = await SwimLib.fetchJson(this.detailQuery());
      } catch (err) {
        this.detailError = err.message;
      } finally {
        this.detailLoading = false;
      }
    },

    // ---- Computed-style getters ----

    get swimmer() {
      return this.detail?.swimmer || null;
    },

    get results() {
      return this.detail?.results || [];
    },

    get availableCourses() {
      return this.detail?.available_courses || [];
    },

    get availableSeasons() {
      return this.detail?.available_seasons || [];
    },

    // ---- Formatting (delegates to SwimLib) ----

    formatTime: SwimLib.formatTime,
    formatDate: SwimLib.formatDate,
    seasonLabel: SwimLib.seasonLabel,

    classifyStandard(result) {
      return SwimLib.classifyStandard(result, this.swimmer);
    },

    standardBadges(result) {
      const nat = this.classifyStandard(result);
      const badges = [{ label: nat.label || "None", cssClass: nat.cssClass }];
      if (result.regional_qualified && nat.label !== "Regionals") {
        badges.push({ label: "Regionals", cssClass: "cutoff-regional" });
      }
      if (result.age_group_qualified && nat.label !== "Age Groups") {
        badges.push({ label: "Age Groups", cssClass: "cutoff-age-group" });
      }
      return badges;
    },

    swimmerMeta(swimmer) {
      const parts = [swimmer.gender, swimmer.age_group].filter(Boolean);
      return parts.join(" • ");
    },
  }));
});
```

### Template (`index.html`)

The key insight: instead of building HTML strings in JS and setting `innerHTML`, the HTML stays in the Jinja template with Alpine directives. Alpine handles show/hide, looping, class binding, and event handling.

```html
{% extends "base.html" %}
{% block title %}FMC Swim Results{% endblock %}
{% block body_attrs %}class="results-page"{% endblock %}
{% block nav_results %}active{% endblock %}

{% block content %}
<div x-data="resultsApp">
  <header class="hero">
    <div>
      <h1>Swimmer Results</h1>
      <p class="lede">Browse swimmers, filter by gender and age group, inspect results colored by national standards.</p>
    </div>
    <div class="legend">
      <span class="status-pill standard-b">B</span>
      <span class="status-pill standard-bb">BB</span>
      <span class="status-pill standard-a">A</span>
      <span class="status-pill standard-aa">AA</span>
      <span class="status-pill standard-aaa">AAA</span>
      <span class="status-pill standard-aaaa">AAAA</span>
      <span class="status-pill cutoff-regional">Regionals</span>
      <span class="status-pill cutoff-age-group">Age Groups</span>
      <span class="status-pill standard-none">None</span>
    </div>
  </header>

  <main class="layout" :class="{ 'detail-active': detailActive }">

    <!-- ===== SIDEBAR: Swimmer roster ===== -->
    <aside class="panel sidebar">
      <div class="panel-head">
        <h2>Roster</h2>
        <span class="muted" x-text="`${swimmers.length} swimmers`"></span>
      </div>

      <div class="filters">
        <label>
          <span>Search</span>
          <input type="search" x-model="search"
                 @input.debounce.200ms="loadSwimmers()"
                 placeholder="Name">
        </label>
        <label>
          <span>Gender</span>
          <select x-model="gender" @change="loadSwimmers()">
            <option value="">All</option>
            <option value="M">Male</option>
            <option value="F">Female</option>
          </select>
        </label>
        <label>
          <span>Age Group</span>
          <select x-model="ageGroup" @change="loadSwimmers()">
            <option value="">All</option>
            <option value="10 &amp; under">10 &amp; under</option>
            <option value="11-12">11-12</option>
            <option value="13-14">13-14</option>
            <option value="15-16">15-16</option>
            <option value="17-18">17-18</option>
          </select>
        </label>
      </div>

      <div class="swimmer-list">
        <!-- Skeleton loading -->
        <template x-if="swimmersLoading">
          <div>
            <template x-for="i in 5">
              <div class="skeleton-card">
                <div class="skeleton-line"></div>
                <div class="skeleton-line"></div>
                <div class="skeleton-line"></div>
              </div>
            </template>
          </div>
        </template>

        <!-- Empty state -->
        <template x-if="!swimmersLoading && swimmers.length === 0">
          <div class="empty-state"><p>No swimmers match the current filters.</p></div>
        </template>

        <!-- Swimmer cards -->
        <template x-if="!swimmersLoading && swimmers.length > 0">
          <div>
            <template x-for="(swimmer, idx) in swimmers" :key="swimmer.swimmer_id">
              <article class="swimmer-card"
                       :class="{ active: selectedId === swimmer.swimmer_id }"
                       :style="`animation-delay: ${Math.min(idx * 30, 300)}ms`"
                       @click="selectSwimmer(swimmer.swimmer_id)">
                <div class="swimmer-meta">
                  <span x-text="swimmer.gender || '—'"></span>
                  <span x-text="swimmer.age_group || 'Unknown'"></span>
                </div>
                <h3 x-text="swimmer.name"></h3>
                <div class="swimmer-stats">
                  <span x-text="`${swimmer.result_count} results`"></span>
                  <span x-text="`${swimmer.event_count} events`"></span>
                  <span x-text="`${swimmer.meet_count} meets`"></span>
                </div>
              </article>
            </template>
          </div>
        </template>
      </div>
    </aside>

    <!-- ===== DETAIL: Selected swimmer ===== -->
    <section class="panel detail">
      <button class="mobile-back" @click="backToRoster()">Back to roster</button>

      <!-- Empty state (no swimmer selected) -->
      <div x-show="!selectedId" class="empty-state">
        <h2>Select a swimmer</h2>
        <p>Pick a swimmer from the roster to view results.</p>
      </div>

      <!-- Detail view -->
      <div x-show="selectedId && swimmer" x-cloak class="detail-view">
        <div class="detail-header">
          <div>
            <p class="eyebrow">Ready results only</p>
            <h2 x-text="swimmer?.name"></h2>
            <p class="lede small" x-text="swimmerMeta(swimmer || {})"></p>
          </div>
          <div class="summary-grid">
            <div class="summary-card">
              <span>Results</span>
              <strong x-text="swimmer?.result_count"></strong>
            </div>
            <div class="summary-card">
              <span>Events</span>
              <strong x-text="swimmer?.event_count"></strong>
            </div>
            <div class="summary-card">
              <span>Meets</span>
              <strong x-text="swimmer?.meet_count"></strong>
            </div>
          </div>
        </div>

        <!-- Detail error -->
        <div x-show="detailError" class="callout" x-text="detailError"></div>

        <!-- Detail filters -->
        <div class="detail-toolbar">
          <label>
            <span>Event Search</span>
            <input type="search" x-model="eventSearch"
                   @input.debounce.200ms="loadDetail()"
                   placeholder="Event name">
          </label>
          <label>
            <span>Course</span>
            <select x-model="courseFilter" @change="loadDetail()">
              <option value="">All</option>
              <template x-for="c in availableCourses" :key="c">
                <option :value="c" x-text="c"></option>
              </template>
            </select>
          </label>
          <label>
            <span>Season</span>
            <select x-model="seasonFilter" @change="loadDetail()">
              <option value="">All</option>
              <template x-for="s in availableSeasons" :key="s">
                <option :value="s" x-text="seasonLabel(s)"></option>
              </template>
            </select>
          </label>
          <label class="checkbox-label">
            <span>Personal Bests</span>
            <input type="checkbox" x-model="pbOnly" @change="loadDetail()">
          </label>
        </div>

        <!-- Results table -->
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Meet</th><th>Date</th><th>Event</th><th>Time</th>
                <th>Standard</th><th>Round</th><th>Place</th><th>Flags</th>
              </tr>
            </thead>
            <tbody>
              <template x-if="results.length === 0">
                <tr><td colspan="8">No results match the current filters.</td></tr>
              </template>
              <template x-for="result in results" :key="result.result_id || result.meet_date + result.event_name">
                <tr :class="classifyStandard(result).cssClass">
                  <td>
                    <a x-show="result.result_url"
                       :href="result.result_url"
                       target="_blank" rel="noreferrer"
                       x-text="result.meet_name || 'Unknown meet'"></a>
                    <span x-show="!result.result_url"
                          x-text="result.meet_name || 'Unknown meet'"></span>
                  </td>
                  <td x-text="formatDate(result.meet_date)"></td>
                  <td>
                    <span class="course-pill" x-text="result.event_course || '—'"></span>
                    <span x-text="result.event_name || '—'"></span>
                  </td>
                  <td x-text="formatTime(result)"></td>
                  <td>
                    <div class="standard-badge-stack">
                      <template x-for="badge in standardBadges(result)" :key="badge.label">
                        <span class="status-pill" :class="badge.cssClass" x-text="badge.label"></span>
                      </template>
                    </div>
                  </td>
                  <td x-text="result.round_name || '—'"></td>
                  <td x-text="result.place_text || '—'"></td>
                  <td>
                    <template x-for="flag in (result.flags || '').split(',').filter(Boolean)" :key="flag">
                      <span class="flag-pill" x-text="flag"></span>
                    </template>
                    <span x-show="!result.flags">—</span>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
      </div>
    </section>
  </main>
</div>
{% endblock %}
```

**What changed:**
- All `getElementById` calls are gone — Alpine binds directly to elements via `x-model`, `x-text`, `x-show`
- All `innerHTML` string building is gone — replaced by `x-for` loops and `x-text` bindings
- All `addEventListener` calls are gone — replaced by `@click`, `@change`, `@input.debounce`
- The `elements` object is gone
- The `renderSwimmerList()` and `renderDetail()` functions are gone — Alpine re-renders reactively when `swimmers`, `detail`, `selectedId`, etc. change
- The CSS class names are unchanged, `x-bind:class` applies them

**What stays in Jinja:**
- The legend (static HTML)
- The filter `<option>` values for gender/age group (hardcoded, not dynamic)
- The `{% extends %}`, `{% block %}` structure

---

## Component 3: Share Links Page

The share links page has a small amount of JS (show/hide group fields based on scope). This is an ideal Alpine candidate because it replaces the inline `<script>` block entirely.

### Template (`share_links.html`)

```html
<form method="post" action="{{ url_for('share_links') }}" class="filters"
      x-data="{ scope: 'results_page' }">
  <!-- ... other fields ... -->
  <label>
    <span>Scope</span>
    <select name="share_scope" x-model="scope">
      <option value="results_page">Results Page</option>
      <option value="spreadsheet_all">Spreadsheet App</option>
      <option value="spreadsheet_group">Spreadsheet Group</option>
    </select>
  </label>

  <!-- Group fields: shown only when scope is spreadsheet_group -->
  <div x-show="scope === 'spreadsheet_group'"
       x-transition
       style="grid-column: 1 / -1;">
    <div class="filters" style="margin-bottom: 0;">
      <label>
        <span>Group Season</span>
        <select name="allowed_season_id" :required="scope === 'spreadsheet_group'">
          <option value="">Select season</option>
          {% for season in seasons %}
          <option value="{{ season.id }}">{{ season.label }}</option>
          {% endfor %}
        </select>
      </label>
      <!-- gender and age group selects similarly -->
    </div>
  </div>
</form>
```

No separate JS file needed. The `x-data` is inline because the state is trivial (one variable).

---

## Component 4: Spreadsheet Page (`sheet.js`)

The spreadsheet page is the most complex because of immersive mode and keyboard navigation. Keep the spreadsheet table rendering as `innerHTML` — `x-for` is too slow for a 500+ cell grid. Use Alpine for state/filters/UI chrome and manual DOM for the table body.

### State

```js
document.addEventListener("alpine:init", () => {
  Alpine.data("spreadsheetApp", () => ({
    // Filter state
    options: null,
    season: "",
    gender: "",
    ageGroup: "",

    // Sheet data
    sheet: null,
    loading: false,
    error: null,

    // UI
    immersive: false,

    async init() {
      const [opts, standards] = await Promise.all([
        SwimLib.fetchJson("/api/spreadsheet/options"),
        SwimLib.fetchJson("/api/national-standards"),
      ]);
      this.options = opts;
      SwimLib.loadStandards(standards.standards);
    },

    get hasFilters() {
      return Boolean(this.season && this.gender && this.ageGroup);
    },

    get title() {
      if (!this.sheet) return "Spreadsheet";
      const f = this.sheet.filters;
      return `${f.age_group} ${f.gender === "M" ? "Boys" : "Girls"} ${f.season_label}`;
    },

    async generate() {
      if (!this.hasFilters) return;
      this.loading = true;
      this.error = null;
      try {
        const params = new URLSearchParams({
          season_id: this.season,
          gender: this.gender,
          age_group: this.ageGroup,
        });
        this.sheet = await SwimLib.fetchJson(`/api/spreadsheet?${params}`);
        this.$nextTick(() => this.renderTable());
      } catch (err) {
        this.error = err.message;
        this.sheet = null;
      } finally {
        this.loading = false;
      }
    },

    renderTable() {
      // This uses innerHTML for performance — same logic as current sheet.js
      // renderSpreadsheet() function extracted here
      const tableHead = this.$refs.sheetHead;
      const tableBody = this.$refs.sheetBody;
      if (!this.sheet || !tableHead || !tableBody) return;
      // ... same innerHTML logic as current renderSpreadsheet() ...
    },
  }));
});
```

### Template

```html
<div x-data="spreadsheetApp">
  <form class="sheet-filters" @submit.prevent="generate()">
    <label>
      <span>Season</span>
      <select x-model="season" @change="generate()">
        <option value="">Select season</option>
        <template x-if="options" x-for="s in options.seasons" :key="s.id">
          <option :value="s.id" x-text="s.label"></option>
        </template>
      </select>
    </label>
    <!-- gender and age group similarly -->
  </form>

  <!-- Summary -->
  <div class="sheet-summary">
    <h2 x-text="title"></h2>
    <!-- ... summary cards bound to sheet data ... -->
  </div>

  <!-- Empty / Error -->
  <div x-show="!sheet && !error" class="empty-state">...</div>
  <div x-show="error" class="callout" x-text="error"></div>

  <!-- Table (rendered via innerHTML for performance) -->
  <div x-show="sheet"
       x-ref="sheetWrap" class="sheet-wrap"
       @scroll.passive="immersive = ($refs.sheetWrap.scrollTop > 1)">
    <table class="sheet-table">
      <thead x-ref="sheetHead"></thead>
      <tbody x-ref="sheetBody"></tbody>
    </table>
  </div>
</div>
```

**Important:** The spreadsheet table body is still rendered via `innerHTML` inside `renderTable()` because `x-for` over hundreds of cells is measurably slow. Use `$refs.sheetHead` and `$refs.sheetBody` to access the DOM elements. This is the standard Alpine pattern for performance-critical rendering.

---

## Server-rendered pages

These pages remain ordinary Jinja routes and forms. The shared app-shell navigator enhances them automatically, so they do not need page-specific navigation code:

- **`login.html`** — POST form, no JS
- **`hy3_upload.html`** — file upload and staged review form
- **`test.html` (HY3 sandbox)** — server-rendered list with pagination links, no client-side filtering

---

## Migration Order

1. **`nav.js`** — Smallest, most self-contained, fixes the current nav bugs. Validate the pattern works.
2. **Share links inline** — Replace the 20-line `<script>` block with `x-data="{ scope: '...' }"`. Trivial.
3. **`results.js`** — Biggest win. Eliminates all manual DOM manipulation from `app.js`.
4. **`sheet.js`** — Last because it's the most complex and has the innerHTML performance consideration.

## Script Loading Order in `base.html`

```html
<head>
  <!-- ... fonts, CSS ... -->
  <script src="{{ url_for('static', filename='lib.js') }}"></script>
  <script src="{{ url_for('static', filename='nav.js') }}"></script>
  <script src="{{ url_for('static', filename='dynamic_pages.js') }}"></script>
  <script src="{{ url_for('static', filename='team_results.js') }}"></script>
  <!-- Alpine component registration files load here too. -->
  <script defer src="https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js"></script>
</head>
```

The local scripts load synchronously and register their `alpine:init` handlers. Alpine loads deferred and then processes the initial document. Keeping every component registration global also lets fetched app shells initialize without reloading or re-executing `<head>` scripts.

---

## CSS Impact

**None.** Alpine controls element visibility via `x-show` (sets `display: none`) and class application via `:class`. The existing CSS selectors (`.nav-open`, `.detail-active`, `.hidden`, `.active`, etc.) continue to work. No CSS file changes are needed for the Alpine migration.

The only CSS-related change: remove `x-cloak` elements from being visible during Alpine initialization by adding this rule once:

```css
[x-cloak] { display: none !important; }
```
