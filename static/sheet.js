function illinoisAgeLabel(age) {
  if (age === null || age === undefined) return null;
  const numeric = Number(age);
  if (!Number.isFinite(numeric)) return null;
  if (numeric <= 9) return "9&U";
  if (numeric <= 14) return String(Math.trunc(numeric));
  if (numeric <= 18) return "15-18";
  return null;
}

function parseCellSeconds(cell) {
  if (!cell) {
    return null;
  }
  const numericSeconds = Number(cell.time_seconds);
  if (!Number.isNaN(numericSeconds) && numericSeconds > 0) {
    return numericSeconds;
  }
  const raw = String(cell.time_text || "").trim();
  if (!raw) {
    return null;
  }
  const parsed = Number(raw);
  if (!Number.isNaN(parsed) && parsed > 0) {
    return parsed;
  }
  return null;
}

function parseDisplayTimeToSeconds(value) {
  if (!value) {
    return null;
  }
  const text = String(value).trim();
  if (!text) {
    return null;
  }
  if (text.includes(":")) {
    const [minutesText, secondsText] = text.split(":", 2);
    const minutes = Number(minutesText);
    const seconds = Number(secondsText);
    if (!Number.isNaN(minutes) && !Number.isNaN(seconds)) {
      return (minutes * 60) + seconds;
    }
    return null;
  }
  const parsed = Number(text);
  return Number.isNaN(parsed) ? null : parsed;
}

function formatTimeCell(cell) {
  if (!cell) {
    return "";
  }
  const secondsValue = parseCellSeconds(cell);
  if (secondsValue !== null) {
    return SwimLib.formatTime({ time_seconds: secondsValue });
  }
  return String(cell.time_text || "");
}

function formatMeetLabel(meet) {
  if (!meet.meet_date) {
    return meet.meet_name || "Meet";
  }
  return `${meet.meet_name || "Meet"} ${SwimLib.formatDate(meet.meet_date)}`;
}

document.addEventListener("alpine:init", () => {
  Alpine.data("spreadsheetApp", () => ({
    options: null,
    season: "",
    gender: "",
    ageGroupsSelected: [],
    courseFilter: "",

    sheet: null,
    loading: false,
    error: null,

    immersive: false,
    fixedPaneCollapsed: false,
    selectedCell: { row: 0, col: 0 },
    wrapListenersBound: false,
    pendingRequestId: 0,
    fixedPaneStorageKey: "swimresults.sheetFixedPaneCollapsed",
    keyboardHintStorageKey: "swimresults.sheetKeyboardHintDismissed",
    showKeyboardHint: false,
    standardsBandCollapsed: true,
    inspectorOpen: false,
    inspectorData: null,
    rowMetadata: [],
    inspectorTouchStartY: null,
    standardsWarning: "",
    viewMode: "results",
    plannedMeets: [],
    selectedPlannedMeetId: "",
    entryPlannedMeetId: "",
    entrySheet: null,
    entryLoading: false,
    entrySaving: false,
    entryError: "",
    entryEditMode: false,
    entrySelectedEvents: [],
    meetEntries: {},
    originalMeetEntries: {},
    entrySearch: "",
    entryGender: "",
    entryAgeGroupsSelected: [],
    entryGroup: "",
    entryAttendance: "",

    selectionStorageKey() {
      return `swimresults.sheetSelections:${window.SwimContext?.clubPrefix || "default"}`;
    },

    savedSelections() {
      try {
        const saved = JSON.parse(window.localStorage.getItem(this.selectionStorageKey()) || "{}");
        return saved && typeof saved === "object" ? saved : {};
      } catch (error) {
        return {};
      }
    },

    persistSelections() {
      try {
        window.localStorage.setItem(this.selectionStorageKey(), JSON.stringify({
          season: this.season,
          gender: this.gender,
          ageGroups: this.ageGroupsSelected,
          course: this.courseFilter,
        }));
      } catch (error) {
        return;
      }
    },

    async init() {
      const initialParams = new URLSearchParams(window.location.search);
      const plannedMeetsNode = document.getElementById("planned-meets-data");
      try {
        const parsed = JSON.parse(plannedMeetsNode?.textContent || "[]");
        this.plannedMeets = Array.isArray(parsed) ? parsed : [];
      } catch (error) {
        this.plannedMeets = [];
      }
      this.onKeydown = this.handleKeydown.bind(this);
      window.addEventListener("keydown", this.onKeydown);

      try {
        const optionsPayload = await SwimLib.fetchJson(SwimLib.clubUrl("/api/spreadsheet/options"));
        this.options = optionsPayload;
      } catch (err) {
        this.error = "We couldn't load the available sheet choices. Refresh the page and try again.";
      }

      try {
        const standardsPayload = await SwimLib.fetchJson(SwimLib.clubUrl("/api/national-standards"));
        SwimLib.loadStandards(standardsPayload.standards);
      } catch (err) {
        this.standardsWarning = "Standards data could not be loaded — standard colors may be missing.";
        console.error(err);
      }

      try {
        this.fixedPaneCollapsed = window.localStorage.getItem(this.fixedPaneStorageKey) === "1";
      } catch (error) {
        this.fixedPaneCollapsed = false;
      }

      try {
        this.showKeyboardHint = window.localStorage.getItem(this.keyboardHintStorageKey) !== "1";
      } catch (error) {
        this.showKeyboardHint = true;
      }

      this.standardsBandCollapsed = true;

      const saved = this.savedSelections();
      const validSeasons = new Set((this.options?.seasons || []).map((row) => String(row.id)));
      const validGenders = new Set((this.options?.genders || []).map((row) => String(row.value)));
      const validAgeGroups = new Set((this.options?.age_groups || []).map(String));
      const validCourses = new Set((this.options?.courses || []).map((row) => String(row.value)));
      const savedSeason = validSeasons.has(String(saved.season || "")) ? String(saved.season) : "";
      const savedGender = validGenders.has(String(saved.gender || "")) ? String(saved.gender) : "";
      const savedAgeGroups = (Array.isArray(saved.ageGroups) ? saved.ageGroups : [saved.ageGroup])
        .map(String)
        .filter((group) => validAgeGroups.has(group));
      const savedCourse = validCourses.has(String(saved.course || "")) ? String(saved.course) : "";

      const requestedSeason = initialParams.get("season_id") || "";
      const requestedGender = initialParams.get("gender") || "";
      const requestedAgeGroups = initialParams.getAll("age_group").filter((group) => validAgeGroups.has(group));
      const requestedCourse = (initialParams.get("course") || "").toUpperCase();
      const courseAliases = { SCY: "Y", LCM: "M", L: "M" };
      const normalizedCourse = courseAliases[requestedCourse] || requestedCourse;

      this.season = validSeasons.has(requestedSeason) ? requestedSeason : savedSeason;
      this.gender = validGenders.has(requestedGender) ? requestedGender : savedGender;
      this.ageGroupsSelected = requestedAgeGroups.length ? [...new Set(requestedAgeGroups)] : [...new Set(savedAgeGroups)];
      this.courseFilter = validCourses.has(normalizedCourse) ? normalizedCourse : savedCourse;

      this.updateShareContext();
      if (this.hasFilters) {
        await this.generate();
      }
      const initialPlannedMeetId = String(this.$root.dataset.plannedMeetId || "");
      if (initialPlannedMeetId) {
        await this.openMeetEntries(initialPlannedMeetId, { updateHistory: false });
      }
    },

    swimmerResultsUrl(swimmerId = "") {
      const params = new URLSearchParams();
      if (this.gender) params.set("gender", this.gender);
      for (const ageGroup of this.ageGroupsSelected) params.append("age_group", ageGroup);
      if (swimmerId) params.set("swimmer_id", swimmerId);
      const query = params.toString();
      return SwimLib.clubUrl(`/team-results/swimmers${query ? `?${query}` : ""}`);
    },

    openMeetPicker() {
      this.selectedPlannedMeetId = this.entryPlannedMeetId || "";
      this.$refs.meetPickerDialog?.showModal();
    },

    async openSelectedMeet() {
      if (!this.selectedPlannedMeetId) return;
      this.$refs.meetPickerDialog?.close();
      await this.openMeetEntries(this.selectedPlannedMeetId);
    },

    async openMeetEntries(plannedMeetId, { updateHistory = true } = {}) {
      this.setImmersiveMode(false);
      this.closeInspector();
      this.viewMode = "entries";
      this.entryPlannedMeetId = String(plannedMeetId || "");
      this.selectedPlannedMeetId = this.entryPlannedMeetId;
      this.entryLoading = true;
      this.entryError = "";
      this.entryEditMode = false;
      try {
        this.entrySheet = await SwimLib.fetchJson(SwimLib.clubUrl(`/api/spreadsheet/meets/${this.entryPlannedMeetId}`));
        this.entrySelectedEvents = (this.entrySheet.events || []).map((event) => event.event_key);
        this.meetEntries = this.meetEntryObject(this.entrySheet.entries || []);
        this.originalMeetEntries = { ...this.meetEntries };
        if (updateHistory) {
          const url = new URL(window.location.href);
          url.searchParams.set("planned_meet_id", this.entryPlannedMeetId);
          window.history.replaceState({}, "", url);
        }
      } catch (error) {
        this.entrySheet = null;
        this.entryError = error.message || "The meet entry grid could not be loaded.";
      } finally {
        this.entryLoading = false;
      }
    },

    showResultsView() {
      this.viewMode = "results";
      this.entryEditMode = false;
      const url = new URL(window.location.href);
      url.searchParams.delete("planned_meet_id");
      window.history.replaceState({}, "", url);
    },

    meetEntryObject(rows) {
      return Object.fromEntries(rows.map((row) => [`${row.swimmer_id}|${row.event_key}`, true]));
    },

    get entryAgeGroups() {
      const order = ["9 & under", "10", "11", "12", "13", "14", "15-16", "17-18", "Unknown age"];
      const found = new Set((this.entrySheet?.swimmers || []).map((swimmer) => swimmer.age_group));
      return order.filter((group) => found.has(group));
    },

    get entryGroups() {
      return [...new Set((this.entrySheet?.swimmers || []).flatMap((swimmer) => swimmer.groups || []))].sort();
    },

    get entryFilteredSwimmers() {
      const query = this.entrySearch.trim().toLocaleLowerCase();
      return (this.entrySheet?.swimmers || []).filter((swimmer) => (
        (!query || swimmer.name.toLocaleLowerCase().includes(query))
        && (!this.entryGender || swimmer.gender === this.entryGender)
        && (!this.entryAgeGroupsSelected.length || this.entryAgeGroupsSelected.includes(swimmer.age_group))
        && (!this.entryGroup || (swimmer.groups || []).includes(this.entryGroup))
        && (!this.entryAttendance || swimmer.attendance_status === this.entryAttendance)
      ));
    },

    get meetEntryCount() {
      return Object.values(this.meetEntries).filter(Boolean).length;
    },

    meetEntryKey(swimmerId, eventKey) {
      return `${swimmerId}|${eventKey}`;
    },

    hasMeetEntry(swimmerId, eventKey) {
      return Boolean(this.meetEntries[this.meetEntryKey(swimmerId, eventKey)]);
    },

    toggleMeetEntry(swimmerId, eventKey) {
      const key = this.meetEntryKey(swimmerId, eventKey);
      this.meetEntries[key] = !this.meetEntries[key];
    },

    startEntryEditing() {
      this.originalMeetEntries = { ...this.meetEntries };
      this.entryEditMode = true;
    },

    cancelEntryEditing() {
      this.meetEntries = { ...this.originalMeetEntries };
      this.entryEditMode = false;
    },

    async saveMeetJson(path, body) {
      const response = await fetch(SwimLib.clubUrl(path), {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": window.SwimContext.csrfToken },
        body: JSON.stringify(body),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || `Request failed: ${response.status}`);
      return payload;
    },

    async saveMeetEvents() {
      this.entrySaving = true;
      this.entryError = "";
      try {
        await this.saveMeetJson(`/api/spreadsheet/meets/${this.entryPlannedMeetId}/events`, { event_keys: this.entrySelectedEvents });
        this.$refs.entryEventsDialog?.close();
        await this.openMeetEntries(this.entryPlannedMeetId, { updateHistory: false });
      } catch (error) {
        this.entryError = error.message || "Meet events could not be saved.";
      } finally {
        this.entrySaving = false;
      }
    },

    async saveMeetEntries() {
      this.entrySaving = true;
      this.entryError = "";
      const entries = Object.entries(this.meetEntries)
        .filter(([, entered]) => entered)
        .map(([key]) => {
          const separator = key.indexOf("|");
          return { swimmer_id: Number(key.slice(0, separator)), event_key: key.slice(separator + 1) };
        });
      try {
        await this.saveMeetJson(`/api/spreadsheet/meets/${this.entryPlannedMeetId}/entries`, { entries });
        this.originalMeetEntries = { ...this.meetEntries };
        this.entryEditMode = false;
      } catch (error) {
        this.entryError = error.message || "Meet entries could not be saved.";
      } finally {
        this.entrySaving = false;
      }
    },

    entrySwimmerMeta(swimmer) {
      const gender = swimmer.gender === "F" ? "Female" : swimmer.gender === "M" ? "Male" : "Gender not set";
      return [gender, swimmer.age_group, swimmer.attendance_status === "attending" ? "Attending" : "Not attending"].join(" · ");
    },

    meetEntryLabel(swimmer, event) {
      const state = this.hasMeetEntry(swimmer.swimmer_id, event.event_key) ? "entered" : "not entered";
      return `${swimmer.name}, ${event.label}, ${state}`;
    },

    entryAttendanceUrl() {
      return SwimLib.clubUrl(`/meets/${this.entryPlannedMeetId}#attendance`);
    },

    entryExportUrl(format) {
      return SwimLib.clubUrl(`/spreadsheet/export/meet/${this.entryPlannedMeetId}/${format}`);
    },

    destroy() {
      if (this.onKeydown) {
        window.removeEventListener("keydown", this.onKeydown);
      }
      this.setImmersiveMode(false);
    },

    get hasFilters() {
      return Boolean(this.season && this.gender && this.ageGroupsSelected.length && this.courseFilter);
    },

    get title() {
      if (!this.sheet) {
        return "Spreadsheet";
      }
      const filters = this.sheet.filters || {};
      const ages = (filters.age_groups || []).join(", ");
      return `${ages} ${filters.gender === "M" ? "Boys" : "Girls"} ${filters.season_label}`;
    },

    get meta() {
      if (!this.sheet) {
        return "Choose season, gender, age group, and course to view a sheet.";
      }
      const filters = this.sheet.filters || {};
      const athletes = Array.isArray(this.sheet.athletes) ? this.sheet.athletes : [];
      const clubLabel = window.SwimContext?.clubShortName || "club";
      return `${filters.course || "SCY"} sheet across ${athletes.length} swimmers and the filtered ${clubLabel} meet calendar`;
    },

    get athleteCount() {
      if (!this.sheet || !Array.isArray(this.sheet.athletes)) {
        return 0;
      }
      return this.sheet.athletes.length;
    },

    get eventCount() {
      if (!this.sheet || !Array.isArray(this.sheet.columns)) {
        return 0;
      }
      return this.sheet.columns.length;
    },

    get course() {
      return this.sheet?.filters?.course || "SCY";
    },

    normalizeSheetPayload(payload) {
      if (!payload || typeof payload !== "object") {
        return null;
      }
      const filters = payload.filters && typeof payload.filters === "object" ? payload.filters : {};
      return {
        filters: {
          season_id: filters.season_id ?? null,
          season_label: String(filters.season_label || ""),
          gender: String(filters.gender || ""),
          age_group: String(filters.age_group || ""),
          age_groups: Array.isArray(filters.age_groups) ? filters.age_groups.map(String) : [],
          course: String(filters.course || "SCY"),
          course_code: String(filters.course_code || "Y"),
        },
        columns: Array.isArray(payload.columns) ? payload.columns : [],
        standard_rows: Array.isArray(payload.standard_rows) ? payload.standard_rows : [],
        top_cut_rows: Array.isArray(payload.top_cut_rows) ? payload.top_cut_rows : [],
        athletes: Array.isArray(payload.athletes) ? payload.athletes : [],
      };
    },

    classifyCell(cell, event, gender, ageGroup) {
      const emphasisClasses = [];
      if (cell?.regional_qualified) {
        emphasisClasses.push("cell-regional");
      }
      if (cell?.age_group_qualified) {
        emphasisClasses.push("cell-age-group");
      }
      if ((cell?.senior_cuts || []).some((cut) => cut.qualified)) {
        emphasisClasses.push("cell-age-group");
      }
      const emphasisClass = emphasisClasses.join(" ");

      // Prefer the server-provided classification so the inspector and the
      // grid cell always agree, even if the JS standardsMap lookup is
      // off (e.g., column name vs. standards-event-name skew).
      if (cell && (cell.standard_label || cell.standard_class)) {
        const label = cell.standard_label || null;
        return {
          label,
          className: cell.standard_class || `standard-${String(label || "none").toLowerCase()}`,
          emphasisClass,
        };
      }

      const timeSeconds = parseCellSeconds(cell);
      const genderLabel = gender === "M" ? "Male" : gender === "F" ? "Female" : null;
      if (!ageGroup || !genderLabel || !event || timeSeconds === null) {
        return { label: null, className: "standard-none", emphasisClass };
      }
      const key = [ageGroup, genderLabel, event, this.course].join("|");
      const candidates = SwimLib.standardsMap.get(key) || [];
      const match = candidates.find((candidate) => timeSeconds <= Number(candidate.seconds));
      const label = match ? match.label : null;
      return {
        label,
        className: `standard-${String(label || "none").toLowerCase()}`,
        emphasisClass,
      };
    },

    async generate() {
      this.persistSelections();
      if (!this.hasFilters) {
        this.sheet = null;
        this.error = null;
        this.rowMetadata = [];
        this.inspectorOpen = false;
        this.inspectorData = null;
        this.setImmersiveMode(false);
        this.updateShareContext();
        this.$nextTick(() => {
          this.renderStandardsBand();
          this.renderTable();
        });
        return;
      }

      const requestId = ++this.pendingRequestId;
      this.loading = true;
      this.error = null;
      this.updateShareContext();

      try {
        const params = new URLSearchParams({ season_id: this.season, gender: this.gender, course: this.courseFilter });
        for (const ageGroup of this.ageGroupsSelected) params.append("age_group", ageGroup);
        const payload = await SwimLib.fetchJson(SwimLib.clubUrl(`/api/spreadsheet?${params.toString()}`));
        if (requestId !== this.pendingRequestId) {
          return;
        }
        this.sheet = this.normalizeSheetPayload(payload);
        this.inspectorOpen = false;
        this.inspectorData = null;
        this.updateShareContext();
        this.$nextTick(() => {
          this.renderStandardsBand();
          this.renderTable();
        });
      } catch (err) {
        if (requestId !== this.pendingRequestId) {
          return;
        }
        this.sheet = null;
        this.rowMetadata = [];
        this.inspectorOpen = false;
        this.inspectorData = null;
        this.error = "We couldn't build this group sheet. Check the four selections and try again.";
        this.updateShareContext();
        this.$nextTick(() => {
          this.renderStandardsBand();
          this.renderTable();
        });
      } finally {
        if (requestId === this.pendingRequestId) {
          this.loading = false;
        }
      }
    },

    renderStandardsBand() {
      const standardsHead = this.$refs.standardsHead;
      const standardsBody = this.$refs.standardsBody;
      if (!standardsHead || !standardsBody) {
        return;
      }

      if (!this.sheet || !this.sheet.columns.length) {
        standardsHead.innerHTML = "";
        standardsBody.innerHTML = "";
        return;
      }

      const esc = SwimLib.escapeHtml;
      const columns = this.sheet.columns || [];
      const standardRows = this.sheet.standard_rows || [];
      const topCutRows = this.sheet.top_cut_rows || [];

      standardsHead.innerHTML = `
        <tr>
          <th class="sticky-col-1">Athlete</th>
          <th class="sticky-col-2">Row</th>
          ${columns.map((event) => `<th>${esc(event)}</th>`).join("")}
        </tr>
      `;

      const rows = [];
      for (const standardRow of standardRows) {
        const standardClass = `standard-${String(standardRow.label || "none").toLowerCase()}`;
        rows.push(`
          <tr class="sheet-standard-row">
            <th class="sticky-col-1"></th>
            <th class="sticky-col-2 sheet-label-standard ${esc(standardClass)}">${esc(standardRow.label)}</th>
            ${columns
              .map((event) => `<td class="sheet-time ${esc(standardClass)}">${esc(standardRow.cells[event] || "")}</td>`)
              .join("")}
          </tr>
        `);
      }

      for (const cutRow of topCutRows) {
        rows.push(`
          <tr class="sheet-cut-row ${esc(cutRow.style || "")}">
            <th class="sticky-col-1"></th>
            <th class="sticky-col-2 sheet-cut-label">${esc(cutRow.label)}</th>
            ${columns
              .map((event) => `<td class="sheet-time ${esc(cutRow.style || "")}">${esc(cutRow.cells[event] || "")}</td>`)
              .join("")}
          </tr>
        `);
      }

      standardsBody.innerHTML = rows.join("");
    },

    renderTable() {
      const tableHead = this.$refs.sheetHead;
      const tableBody = this.$refs.sheetBody;
      if (!tableHead || !tableBody) {
        return;
      }

      if (!this.sheet || !this.sheet.columns.length) {
        tableHead.innerHTML = "";
        tableBody.innerHTML = "";
        this.rowMetadata = [];
        return;
      }

      const esc = SwimLib.escapeHtml;
      const sheet = this.sheet;
      const columns = Array.isArray(sheet.columns) ? sheet.columns : [];
      const athletes = Array.isArray(sheet.athletes) ? sheet.athletes : [];
      this.rowMetadata = [];

      tableHead.innerHTML = `
        <tr>
          <th class="sticky-col-1">Athlete</th>
          <th class="sticky-col-2">Row</th>
          ${columns.map((event) => `<th>${esc(event)}</th>`).join("")}
        </tr>
      `;

      const bodyRows = [];
      let rowIndex = 0;

      const cellMarkup = (cell, className = "sheet-time") => {
        const markup = `<td data-row-index="${rowIndex}" data-col-index="${cellMarkup.columnIndex}" class="${esc(className)}">${esc(formatTimeCell(cell))}</td>`;
        cellMarkup.columnIndex += 1;
        return markup;
      };

      for (const [athleteIndex, athlete] of athletes.entries()) {
        this.rowMetadata.push({ type: "season_best", athleteIndex, meetIndex: null });
        cellMarkup.columnIndex = 0;
        const athleteName = athlete?.name || "Unknown athlete";
        const athleteAgeGroup = athlete?.age_group || "";
        const seasonBest = athlete && typeof athlete.season_best === "object" && athlete.season_best ? athlete.season_best : {};
        const meets = Array.isArray(athlete?.meets) ? athlete.meets : [];
        bodyRows.push(`
          <tr class="sheet-athlete-row">
            <th class="sticky-col-1 sheet-athlete-name">${esc(athleteName)}</th>
            <th class="sticky-col-2 sheet-best-label">Season Best</th>
            ${columns
              .map((event) => {
                const cell = seasonBest[event] || null;
                const classification = this.classifyCell(cell, event, sheet.filters.gender, athleteAgeGroup);
                return cellMarkup(cell, `sheet-time ${esc(`${classification.className} ${classification.emphasisClass}`.trim())}`);
              })
              .join("")}
          </tr>
        `);
        rowIndex += 1;

        for (const [meetIndex, meet] of meets.entries()) {
          this.rowMetadata.push({ type: "meet", athleteIndex, meetIndex });
          cellMarkup.columnIndex = 0;
          const meetCells = meet && typeof meet.cells === "object" && meet.cells ? meet.cells : {};
          bodyRows.push(`
            <tr class="${meet.participated ? "sheet-meet-row" : "sheet-meet-row sheet-meet-row-inactive"}">
              <th class="sticky-col-1"></th>
              <th class="sticky-col-2 sheet-meet-label">${esc(formatMeetLabel(meet))}</th>
              ${columns
                .map((event) => {
                  const cell = meetCells[event] || null;
                  const classification = this.classifyCell(cell, event, sheet.filters.gender, athleteAgeGroup);
                  return cellMarkup(
                    cell,
                    cell ? `sheet-time ${esc(`${classification.className} ${classification.emphasisClass}`.trim())}` : "sheet-empty-cell",
                  );
                })
                .join("")}
            </tr>
          `);
          rowIndex += 1;
        }
      }

      tableBody.innerHTML = bodyRows.join("");
      this.bindSpreadsheetInteractions();
    },

    setImmersiveMode(enabled) {
      const nextValue = Boolean(enabled);
      if (this.immersive === nextValue) {
        return;
      }
      this.immersive = nextValue;
      document.body.classList.toggle("sheet-immersive", nextValue);
    },

    toggleFixedPane() {
      this.fixedPaneCollapsed = !this.fixedPaneCollapsed;
      try {
        window.localStorage.setItem(this.fixedPaneStorageKey, this.fixedPaneCollapsed ? "1" : "0");
      } catch (error) {
        /* Ignore localStorage failures. */
      }
    },

    toggleStandardsBand() {
      this.standardsBandCollapsed = !this.standardsBandCollapsed;
      if (!this.standardsBandCollapsed) {
        this.$nextTick(() => {
          const wrap = this.$refs.sheetWrap;
          const stdWrap = this.$refs.standardsWrap;
          if (wrap && stdWrap) {
            stdWrap.scrollLeft = wrap.scrollLeft;
          }
        });
      }
    },

    dismissKeyboardHint() {
      this.showKeyboardHint = false;
      try {
        window.localStorage.setItem(this.keyboardHintStorageKey, "1");
      } catch (error) {
        /* Ignore localStorage failures. */
      }
    },

    exitImmersive() {
      const wrap = this.$refs.sheetWrap;
      if (wrap) {
        wrap.scrollTo({ top: 0, left: wrap.scrollLeft, behavior: "smooth" });
      }
      this.setImmersiveMode(false);
    },

    closeInspector() {
      this.inspectorOpen = false;
    },

    startInspectorTouch(event) {
      const firstTouch = event.touches && event.touches[0];
      this.inspectorTouchStartY = firstTouch ? firstTouch.clientY : null;
    },

    endInspectorTouch(event) {
      const startY = this.inspectorTouchStartY;
      const touch = event.changedTouches && event.changedTouches[0];
      this.inspectorTouchStartY = null;
      if (startY === null || !touch) {
        return;
      }
      if ((touch.clientY - startY) > 50) {
        this.closeInspector();
      }
    },

    spreadsheetCells() {
      return Array.from(this.$refs.sheetBody?.querySelectorAll("td[data-row-index][data-col-index]") || []);
    },

    spreadsheetCell(row, col) {
      return this.$refs.sheetBody?.querySelector(`td[data-row-index="${row}"][data-col-index="${col}"]`) || null;
    },

    clearSelectedCell() {
      this.spreadsheetCells().forEach((cell) => cell.classList.remove("sheet-selected-cell"));
    },

    selectCell(row, col, { focusWrap = false, scroll = true, openInspector = false } = {}) {
      const cell = this.spreadsheetCell(row, col);
      if (!cell) {
        return;
      }
      this.selectedCell = { row, col };
      this.clearSelectedCell();
      cell.classList.add("sheet-selected-cell");
      if (focusWrap) {
        this.$refs.sheetWrap?.focus();
      }
      if (scroll) {
        cell.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
      if (openInspector) {
        this.openInspectorFromCell(cell);
      }
    },

    openInspectorFromCell(cell) {
      if (!this.sheet || !cell) {
        return;
      }
      const rowIndex = Number(cell.dataset.rowIndex);
      const colIndex = Number(cell.dataset.colIndex);
      if (Number.isNaN(rowIndex) || Number.isNaN(colIndex)) {
        return;
      }

      const rowMeta = this.rowMetadata[rowIndex];
      const event = this.sheet.columns?.[colIndex] || "";
      if (!rowMeta || !event) {
        return;
      }

      const athlete = this.sheet.athletes?.[rowMeta.athleteIndex] || null;
      if (!athlete) {
        return;
      }

      const seasonBest = athlete.season_best || {};
      const meets = Array.isArray(athlete.meets) ? athlete.meets : [];

      let selectedCell = null;
      let sourceMeet = null;
      if (rowMeta.type === "season_best") {
        selectedCell = seasonBest[event] || null;
        sourceMeet = this.findBestMeetForEvent(athlete, event);
      } else {
        const meet = meets[rowMeta.meetIndex] || null;
        selectedCell = meet?.cells?.[event] || null;
        sourceMeet = meet;
      }

      const selectedSeconds = parseCellSeconds(selectedCell);
      const classification = this.classifyCell(selectedCell, event, this.sheet.filters.gender, athlete.age_group || "");
      const history = this.eventHistory(athlete, event);
      const nextStandardText = this.nextStandardText(event, athlete, selectedSeconds);
      const marginText = this.marginText(event, athlete, selectedSeconds, classification.label);
      const regionalText = this.cutText("Regionals", event, selectedCell, selectedSeconds, athlete);
      const ageGroupText = this.cutText("Age Groups", event, selectedCell, selectedSeconds, athlete);
      const seniorCuts = (selectedCell?.senior_cuts || []).map((cut) => ({
        ...cut,
        detail: cut.qualified
          ? `${cut.label} Qualifier ✓`
          : `${cut.label}: ${(selectedSeconds - Number(cut.seconds)).toFixed(2)}s away`,
      }));

      const seasonBestMeet = this.findBestMeetForEvent(athlete, event);
      const bestSeconds = seasonBestMeet?.bestSeconds || null;
      const sourceLabel = sourceMeet
        ? `${sourceMeet.meet_name || "Meet"} · ${SwimLib.formatDate(sourceMeet.meet_date)}`
        : "No meet context available";

      let bestText = "Season Best ✓";
      if (selectedSeconds !== null && bestSeconds !== null && Math.abs(selectedSeconds - bestSeconds) > 0.01) {
        const delta = selectedSeconds - bestSeconds;
        bestText = `${delta.toFixed(2)}s off season best (${_formatDeltaTarget(bestSeconds)} at ${seasonBestMeet?.meet_name || "Meet"})`;
      }

      const regionalQualified = !!selectedCell?.regional_qualified;
      const ageGroupQualified = !!selectedCell?.age_group_qualified;

      this.inspectorData = {
        swimmerId: athlete.swimmer_id || athlete.swimmerId || "",
        athleteName: athlete.name || "Unknown athlete",
        event,
        timeDisplay: selectedCell ? formatTimeCell(selectedCell) : "No time",
        standardText: classification.label ? `${classification.label} Standard` : "No standard shown",
        standardClass: classification.label
          ? `status-pill ${classification.className || ""}`.trim()
          : "status-pill standard-none",
        nextStandardText,
        marginText,
        sourceText: sourceLabel,
        bestText,
        regionalText,
        regionalQualified,
        ageGroupText,
        ageGroupQualified,
        seniorCuts,
        emptyText: selectedCell ? "" : "No time recorded for this event at this meet.",
        history: history.slice(0, 3).map((item) => ({
          time: item.timeDisplay,
          meet: item.meet_name || "Meet",
          date: SwimLib.formatDate(item.meet_date),
          rounds: (item.rounds || []).length > 1
            ? item.rounds.map((r) => ({ round: r.round_name || "—", time: r.time_text }))
            : [],
        })),
        improvementText: this.historyImprovementText(history),
      };
      this.inspectorOpen = true;
    },

    findBestMeetForEvent(athlete, event) {
      const meets = Array.isArray(athlete?.meets) ? athlete.meets : [];
      let bestMeet = null;
      let bestSeconds = null;
      for (const meet of meets) {
        const cell = meet?.cells?.[event] || null;
        const seconds = parseCellSeconds(cell);
        if (seconds === null) {
          continue;
        }
        if (bestSeconds === null || seconds < bestSeconds) {
          bestMeet = meet;
          bestSeconds = seconds;
        }
      }
      if (!bestMeet) {
        return null;
      }
      return {
        ...bestMeet,
        bestSeconds,
      };
    },

    eventHistory(athlete, event) {
      const meets = Array.isArray(athlete?.meets) ? athlete.meets : [];
      const rows = [];
      for (const meet of meets) {
        const cell = meet?.cells?.[event] || null;
        const seconds = parseCellSeconds(cell);
        if (seconds === null) {
          continue;
        }
        const rounds = Array.isArray(cell?.rounds) ? cell.rounds : [];
        const roundOrder = (name) => {
          if (name === "Prelims") return 0;
          if (name === "Swim-off") return 1;
          if (name === "Finals") return 2;
          return 3;
        };
        const sortedRounds = rounds
          .filter((r) => r && r.time_text)
          .slice()
          .sort((a, b) => roundOrder(a.round_name) - roundOrder(b.round_name));
        rows.push({
          seconds,
          timeDisplay: formatTimeCell(cell),
          meet_name: meet?.meet_name || "Meet",
          meet_date: meet?.meet_date || "",
          timestamp: Date.parse(String(meet?.meet_date || "")) || 0,
          rounds: sortedRounds,
        });
      }
      rows.sort((left, right) => right.timestamp - left.timestamp);
      return rows;
    },

    historyImprovementText(history) {
      if (!Array.isArray(history) || history.length < 2) {
        return "";
      }
      const newest = history[0];
      const oldest = history[history.length - 1];
      const delta = oldest.seconds - newest.seconds;
      const direction = delta >= 0 ? "↓" : "↑";
      return `Improvement: ${direction} ${Math.abs(delta).toFixed(2)}s`;
    },

    nextStandardText(event, athlete, selectedSeconds) {
      if (selectedSeconds === null) {
        return "";
      }
      const genderLabel = this.sheet?.filters?.gender === "M" ? "Male" : this.sheet?.filters?.gender === "F" ? "Female" : null;
      if (!genderLabel) {
        return "";
      }
      const key = [athlete.age_group || "", genderLabel, event, this.course].join("|");
      // Sort slowest standard first so `find` returns the closest unmet
      // tier (e.g. swimmer with AAA gets AAAA as "next up", swimmer below
      // B gets B — not always AAAA).
      const candidates = [...(SwimLib.standardsMap.get(key) || [])]
        .map((row) => ({ label: row.label, seconds: Number(row.seconds) }))
        .filter((row) => !Number.isNaN(row.seconds))
        .sort((left, right) => right.seconds - left.seconds);
      const next = candidates.find((row) => row.seconds < selectedSeconds);
      if (!next) {
        return "";
      }
      return `↑ ${(selectedSeconds - next.seconds).toFixed(2)}s from ${next.label} (${_formatDeltaTarget(next.seconds)})`;
    },

    marginText(event, athlete, selectedSeconds, currentLabel) {
      if (selectedSeconds === null || !currentLabel) {
        return "";
      }
      const genderLabel = this.sheet?.filters?.gender === "M" ? "Male" : this.sheet?.filters?.gender === "F" ? "Female" : null;
      if (!genderLabel) {
        return "";
      }
      const key = [athlete.age_group || "", genderLabel, event, this.course].join("|");
      const candidates = SwimLib.standardsMap.get(key) || [];
      const current = candidates.find((row) => row.label === currentLabel);
      const cutoffSeconds = Number(current?.seconds);
      if (Number.isNaN(cutoffSeconds)) {
        return "";
      }
      return `↓ ${(cutoffSeconds - selectedSeconds).toFixed(2)}s faster than ${currentLabel}`;
    },

    cutText(label, event, selectedCell, selectedSeconds, athlete) {
      if (!this.sheet) {
        return `${label}: —`;
      }
      if (selectedCell?.[label === "Regionals" ? "regional_qualified" : "age_group_qualified"]) {
        return `${label} Qualifier ✓`;
      }
      const directCut = parseDisplayTimeToSeconds(label === "Regionals" ? selectedCell?.regional_cut : selectedCell?.age_group_cut);
      if (selectedSeconds !== null && directCut !== null) {
        return `${label}: ${(selectedSeconds - directCut).toFixed(2)}s away`;
      }
      const ageLabel = selectedCell?.illinois_age_label || illinoisAgeLabel(athlete?.swimmer_age);
      const targetLabel = ageLabel ? `${label} ${ageLabel}` : label;
      const row = (this.sheet.top_cut_rows || []).find((item) => item.label === targetLabel);
      const cutSeconds = parseDisplayTimeToSeconds(row?.cells?.[event]);
      if (selectedSeconds === null || cutSeconds === null) {
        return `${label}: —`;
      }
      return `${label}: ${(selectedSeconds - cutSeconds).toFixed(2)}s away`;
    },

    syncImmersiveModeFromScroll() {
      const wrap = this.$refs.sheetWrap;
      if (!wrap) {
        return;
      }
      this.setImmersiveMode(wrap.scrollTop > 1);
      if (this.$refs.standardsWrap) {
        this.$refs.standardsWrap.scrollLeft = wrap.scrollLeft;
      }
    },

    isTouchDevice() {
      return "ontouchstart" in window || navigator.maxTouchPoints > 0;
    },

    bindSpreadsheetInteractions() {
      const wrap = this.$refs.sheetWrap;
      if (!wrap) {
        return;
      }

      const tbody = this.$refs.sheetBody;
      if (tbody && !tbody._delegated) {
        tbody.addEventListener("click", (event) => {
          const cell = event.target.closest("td[data-row-index][data-col-index]");
          if (cell) {
            this.selectCell(Number(cell.dataset.rowIndex), Number(cell.dataset.colIndex), { focusWrap: true, openInspector: true });
          }
        });
        tbody._delegated = true;
      }

      const cells = this.spreadsheetCells();
      if (!this.spreadsheetCell(this.selectedCell.row, this.selectedCell.col) && cells.length) {
        this.selectedCell = {
          row: Number(cells[0].dataset.rowIndex),
          col: Number(cells[0].dataset.colIndex),
        };
      }
      this.selectCell(this.selectedCell.row, this.selectedCell.col, { scroll: false, openInspector: false });

      if (!this.wrapListenersBound) {
        wrap.addEventListener("scroll", () => this.syncImmersiveModeFromScroll(), { passive: true });
        wrap.addEventListener(
          "wheel",
          (event) => {
            if (event.deltaY < 0 && wrap.scrollTop <= 1) {
              this.setImmersiveMode(false);
              return;
            }
            if (event.deltaY !== 0) {
              this.setImmersiveMode(true);
            }
          },
          { passive: true },
        );
        this.wrapListenersBound = true;
      }

      this.syncImmersiveModeFromScroll();
    },

    handleKeydown(event) {
      if (event.key === "Escape" && this.inspectorOpen) {
        event.preventDefault();
        this.closeInspector();
        return;
      }

      if (!this.sheet || !this.$refs.sheetWrap || this.$refs.sheetWrap.offsetParent === null) {
        return;
      }

      const target = event.target;
      if (target instanceof HTMLElement && ["INPUT", "SELECT", "TEXTAREA", "BUTTON"].includes(target.tagName)) {
        return;
      }

      const movement = {
        ArrowUp: [-1, 0],
        ArrowDown: [1, 0],
        ArrowLeft: [0, -1],
        ArrowRight: [0, 1],
      }[event.key];

      if (!movement) {
        return;
      }

      const [rowDelta, colDelta] = movement;
      const nextRow = this.selectedCell.row + rowDelta;
      const nextCol = this.selectedCell.col + colDelta;
      const maxRow = this.$refs.sheetBody ? this.$refs.sheetBody.querySelectorAll("tr").length - 1 : -1;
      const maxCol = (this.sheet?.columns?.length || 0) - 1;

      if (nextRow < 0 || nextCol < 0 || nextRow > maxRow || nextCol > maxCol) {
        return;
      }

      const candidate = this.spreadsheetCell(nextRow, nextCol);
      if (candidate) {
        event.preventDefault();
        this.selectCell(nextRow, nextCol, { focusWrap: true, openInspector: true });
      }
    },

    updateShareContext() {
      const optionsSeasonLabel = (this.options?.seasons || []).find((row) => String(row.id) === String(this.season))?.label || "";
      const seasonSelect = document.querySelector(".sheet-filters select[x-model='season']");
      const selectedSeasonLabel = seasonSelect instanceof HTMLSelectElement && seasonSelect.selectedIndex >= 0
        ? String(seasonSelect.options[seasonSelect.selectedIndex]?.text || "").trim()
        : "";
      const seasonLabel = optionsSeasonLabel || selectedSeasonLabel;
      window.SwimShareContext = {
        page: "spreadsheet",
        hasFilters: this.hasFilters && this.ageGroupsSelected.length === 1,
        seasonId: this.season,
        seasonLabel,
        gender: this.gender,
        ageGroup: this.ageGroupsSelected.length === 1 ? this.ageGroupsSelected[0] : "",
        course: this.courseFilter,
      };
    },
  }));
});

function _formatDeltaTarget(seconds) {
  return SwimLib.formatTime({ time_seconds: seconds });
}
