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
  if (cell.entry_status === "entered") {
    return "X";
  }
  const secondsValue = parseCellSeconds(cell);
  if (secondsValue !== null) {
    return SwimLib.formatTime({ time_seconds: secondsValue });
  }
  return String(cell.time_text || "");
}

function roundLabel(value) {
  const normalized = String(value || "").trim().toUpperCase();
  return {
    P: "Prelims",
    PRE: "Prelims",
    PRELIMS: "Prelims",
    PRELIMINARY: "Prelims",
    F: "Finals",
    FIN: "Finals",
    FINAL: "Finals",
    FINALS: "Finals",
    S: "Swim-off",
    SO: "Swim-off",
    "SWIM-OFF": "Swim-off",
    SWIMOFF: "Swim-off",
  }[normalized] || String(value || "").trim();
}

function formatMeetLabel(meet) {
  if (!meet.meet_date) {
    return meet.meet_name || "Meet";
  }
  return `${meet.meet_name || "Meet"} ${SwimLib.formatDate(meet.meet_date)}`;
}

const cellClassificationCache = new WeakMap();

SwimLib.registerComponents(() => {
  Alpine.data("spreadsheetApp", () => ({
    options: null,
    season: "",
    gender: "",
    ageGroupsSelected: [],
    exportGroups: [],
    exportSeason: "",

    sheet: null,
    loading: false,
    error: null,

    immersive: false,
    immersiveProgress: 0,
    immersiveFrame: null,
    selectedCell: { row: 0, col: 0 },
    pendingRequestId: 0,
    initAbortController: null,
    resultsAbortController: null,
    activeResultsKey: "",
    loadedResultsKey: "",
    entryAbortController: null,
    pbAbortController: null,
    keyboardHintStorageKey: "swimresults.sheetKeyboardHintDismissed",
    showKeyboardHint: false,
    standardsBandCollapsed: true,
    filtersCollapsed: false,
    inspectorOpen: false,
    inspectorData: null,
    rowMetadata: [],
    resultRows: [],
    virtualResultsEnabled: false,
    virtualResultStart: -1,
    virtualResultEnd: -1,
    virtualResultRowHeight: 34,
    virtualResultFrame: null,
    inspectorTouchStartY: null,
    inspectorTouchAllowed: false,
    standardsWarning: "",
    plannedMeets: [],
    meetSearch: "",
    selectedPlannedMeetId: "",
    entryPlannedMeetId: "",
    entrySheet: null,
    entryLoading: false,
    entrySaving: false,
    entryError: "",
    entryEditMode: false,
    entryGender: "",
    entryAgeGroupsSelected: [],
    entrySearch: "",
    entryShowEnteredOnly: false,
    entryReturnUrl: "",
    meetEntries: {},
    originalMeetEntries: {},
    canEditPreviousBests: false,
    pbEditMode: false,
    pbDrafts: {},
    pbOriginalDrafts: {},
    pbSaving: false,
    pbError: "",
    initPromise: null,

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
        }));
      } catch (error) {
        return;
      }
    },

    entryFilterStorageKey() {
      return `swimresults.entryFilters:${window.SwimContext?.clubPrefix || "default"}`;
    },

    savedEntryFilters() {
      try {
        const saved = JSON.parse(window.localStorage.getItem(this.entryFilterStorageKey()) || "{}");
        return saved && typeof saved === "object" ? saved : {};
      } catch (error) {
        return {};
      }
    },

    persistEntryFilters() {
      try {
        window.localStorage.setItem(this.entryFilterStorageKey(), JSON.stringify({
          gender: this.entryGender,
          ageGroups: this.entryAgeGroupsSelected,
        }));
      } catch (error) {
        return;
      }
    },

    init() {
      this.initPromise = this.initialize();
      return this.initPromise;
    },

    async initialize() {
      this.canEditPreviousBests = this.$root.dataset.canEditPreviousBests === "true";
      this.initAbortController = new AbortController();
      const { signal } = this.initAbortController;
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
      this.onViewportScroll = () => {
        if (this.nativePageScroll() && !this.$root.hidden) this.scheduleImmersiveSync();
      };
      window.addEventListener("scroll", this.onViewportScroll, { passive: true });
      this.onViewportResize = () => {
        if (this.$root.hidden) return;
        this.setImmersiveMode(false);
        this.$nextTick(() => {
          this.measureImmersiveChrome();
          this.scheduleImmersiveSync();
        });
      };
      window.addEventListener("resize", this.onViewportResize);
      this.onBeforeUnload = (event) => {
        if (!this.entryDirty && !this.pbDirty) return;
        event.preventDefault();
        event.returnValue = "";
      };
      this.onBeforeNavigation = (event) => {
        const message = this.pbDirty
          ? "Discard unsaved previous-best changes?"
          : "Discard unsaved meet-entry changes?";
        if ((!this.entryDirty && !this.pbDirty) || window.confirm(message)) return;
        event.preventDefault();
      };
      window.addEventListener("beforeunload", this.onBeforeUnload);
      document.addEventListener("swimresults:before-navigation", this.onBeforeNavigation);
      this.entryReturnUrl = String(this.$root.dataset.entryReturnUrl || "");

      const [optionsResult, standardsResult] = await Promise.allSettled([
        SwimLib.fetchJson(
          SwimLib.clubUrl("/api/v1/reports/group-times/options"),
          { signal },
        ),
        SwimLib.fetchStandards(),
      ]);
      if (signal.aborted) return;
      if (optionsResult.status === "fulfilled") {
        this.options = optionsResult.value;
      } else {
        this.error = "We couldn't load the available sheet choices. Refresh the page and try again.";
      }
      if (standardsResult.status === "fulfilled") {
        SwimLib.loadStandards(standardsResult.value.standards);
      } else {
        this.standardsWarning = "Standards data could not be loaded — standard colors may be missing.";
        console.error(standardsResult.reason);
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
      const savedSeasonValue = String(saved.season || "");
      const savedCourseValue = String(saved.course || "").toUpperCase();
      const savedCourse = savedCourseValue === "M" ? "S" : savedCourseValue;
      const savedSeasonCandidate = savedSeasonValue.includes(":")
        ? savedSeasonValue
        : `${savedSeasonValue}:${savedCourse}`;
      const savedSeason = validSeasons.has(savedSeasonCandidate) ? savedSeasonCandidate : "";
      const savedGender = validGenders.has(String(saved.gender || "")) ? String(saved.gender) : "";
      const savedAgeGroups = (Array.isArray(saved.ageGroups) ? saved.ageGroups : [saved.ageGroup])
        .map(String)
        .filter((group) => validAgeGroups.has(group));
      const requestedSeasonValue = initialParams.get("season") || "";
      const requestedSeasonId = initialParams.get("season_id") || "";
      const requestedGender = initialParams.get("gender") || "";
      const requestedAgeGroups = initialParams.getAll("age_group").filter((group) => validAgeGroups.has(group));
      const requestedCourse = (initialParams.get("course") || "").toUpperCase();
      const explicitResultFilters = initialParams.get("from_results") === "1";
      const courseAliases = { SCY: "Y", SCM: "S", S: "S", LCM: "L", L: "L", M: "S" };
      const normalizedCourse = courseAliases[requestedCourse] || requestedCourse;
      const seasonOptionForYear = (this.options?.seasons || []).find(
        (row) => String(row.season_id) === requestedSeasonId,
      );
      const requestedSeasonCandidate = requestedSeasonValue
        || (normalizedCourse ? `${requestedSeasonId}:${normalizedCourse}` : String(seasonOptionForYear?.id || ""));
      const requestedSeason = validSeasons.has(requestedSeasonCandidate) ? requestedSeasonCandidate : "";
      const defaultSeason = validSeasons.has(String(this.options?.default_season || ""))
        ? String(this.options.default_season)
        : "";

      this.season = requestedSeason || savedSeason || defaultSeason;
      this.gender = explicitResultFilters
        ? (validGenders.has(requestedGender) ? requestedGender : "")
        : (validGenders.has(requestedGender) ? requestedGender : savedGender);
      this.ageGroupsSelected = explicitResultFilters
        ? [...new Set(requestedAgeGroups)]
        : (requestedAgeGroups.length ? [...new Set(requestedAgeGroups)] : [...new Set(savedAgeGroups)]);
      const savedEntryFilters = this.savedEntryFilters();
      this.entryGender = validGenders.has(String(savedEntryFilters.gender || "")) ? String(savedEntryFilters.gender) : "";
      this.entryAgeGroupsSelected = (Array.isArray(savedEntryFilters.ageGroups) ? savedEntryFilters.ageGroups : [])
        .map(String)
        .filter((group) => validAgeGroups.has(group));

      this.updateShareContext();
      const initialPlannedMeetId = String(this.$root.dataset.plannedMeetId || "");
      if (initialPlannedMeetId) {
        await this.openMeetEntries(initialPlannedMeetId, { updateHistory: false });
      } else if (this.hasFilters) {
        await this.generate();
      }
    },

    swimmerResultsUrl(swimmerId = "") {
      const params = new URLSearchParams();
      if (swimmerId) params.set("swimmer_id", swimmerId);
      const query = params.toString();
      return SwimLib.clubUrl(`/team-results/swimmers${query ? `?${query}` : ""}`);
    },

    async applyNavigationUrl(value) {
      if (this.initPromise) await this.initPromise;
      const url = new URL(value, window.location.href);
      const params = url.searchParams;
      const validSeasons = new Set((this.options?.seasons || []).map((row) => String(row.id)));
      const validGenders = new Set((this.options?.genders || []).map((row) => String(row.value)));
      const validAgeGroups = new Set((this.options?.age_groups || []).map(String));
      const requestedSeason = params.get("season") || "";
      const defaultSeason = validSeasons.has(String(this.options?.default_season || ""))
        ? String(this.options.default_season)
        : "";
      this.season = validSeasons.has(requestedSeason) ? requestedSeason : defaultSeason;
      const requestedGender = params.get("gender") || "";
      this.gender = validGenders.has(requestedGender) ? requestedGender : "";
      const requestedAges = params.getAll("age_group").filter((group) => validAgeGroups.has(group));
      this.ageGroupsSelected = [...new Set(requestedAges)];
      this.updateShareContext();
      await this.generate();
    },

    async handleFilterChange() {
      this.persistSelections();
      this.updateShareContext();
      await this.generate();
    },

    openMeetPicker() {
      this.selectedPlannedMeetId = this.entryPlannedMeetId || "";
      this.meetSearch = "";
      this.$refs.meetPickerDialog?.showModal();
    },

    get filteredPlannedMeets() {
      return SwimLib.filterMeets(this.plannedMeets, this.meetSearch);
    },

    async openSelectedMeet() {
      if (!this.selectedPlannedMeetId) return;
      this.$refs.meetPickerDialog?.close();
      await this.openMeetEntries(this.selectedPlannedMeetId);
    },

    async openMeetEntries(plannedMeetId, { updateHistory = true } = {}) {
      this.pbEditMode = false;
      const meet = this.plannedMeets.find((row) => String(row.planned_meet_id) === String(plannedMeetId));
      if (meet) {
        const meetCourse = String(meet.course || "").toUpperCase();
        const normalizedMeetCourse = ["M", "S"].includes(meetCourse) ? "S" : meetCourse;
        const meetSeason = `${meet.season_id || ""}:${normalizedMeetCourse}`;
        if ((this.options?.seasons || []).some((row) => String(row.id) === meetSeason)) {
          this.season = meetSeason;
        }
      }
      this.entryPlannedMeetId = String(plannedMeetId || "");
      this.selectedPlannedMeetId = this.entryPlannedMeetId;
      this.setImmersiveMode(false);
      this.closeInspector();
      this.entryLoading = true;
      this.entryError = "";
      this.entryEditMode = false;
      this.resultsAbortController?.abort();
      this.entryAbortController?.abort();
      this.pbAbortController?.abort();
      this.entryAbortController = new AbortController();
      try {
        this.entrySheet = await SwimLib.fetchJson(
          SwimLib.clubUrl(`/api/v1/meets/${this.entryPlannedMeetId}/entry-sheet`),
          { signal: this.entryAbortController.signal },
        );
        if (!this.entrySheet.can_edit) {
          throw new Error(this.entrySheet.edit_error || "Meet entries cannot be edited.");
        }
        this.meetEntries = this.meetEntryObject(this.entrySheet.entries || []);
        this.originalMeetEntries = { ...this.meetEntries };
        this.entryEditMode = true;
        this.closeInspector();
        this.$nextTick(() => this.renderEntryTable());
        if (updateHistory) {
          const url = new URL(window.location.href);
          url.searchParams.set("planned_meet_id", this.entryPlannedMeetId);
          window.history.replaceState({}, "", url);
        }
      } catch (error) {
        this.entrySheet = null;
        if (error.name !== "AbortError") {
          this.entryError = error.message || "The meet entry grid could not be loaded.";
        }
      } finally {
        this.entryLoading = false;
      }
    },

    exitEntryEditing() {
      this.setImmersiveMode(false);
      this.entryEditMode = false;
      this.entrySheet = null;
      this.entryPlannedMeetId = "";
      this.selectedPlannedMeetId = "";
      const url = new URL(window.location.href);
      url.searchParams.delete("planned_meet_id");
      window.history.replaceState({}, "", url);
      this.$nextTick(() => this.renderTable());
    },

    meetEntryObject(rows) {
      return Object.fromEntries(rows.map((row) => [`${row.swimmer_id}|${row.event_key}`, true]));
    },

    meetEntryKey(swimmerId, eventKey) {
      return `${swimmerId}|${eventKey}`;
    },

    hasMeetEntry(swimmerId, eventKey) {
      return Boolean(this.meetEntries[this.meetEntryKey(swimmerId, eventKey)]);
    },

    toggleMeetEntry(swimmerId, eventKey) {
      if (!this.entrySheet?.can_edit) {
        return;
      }
      const key = this.meetEntryKey(swimmerId, eventKey);
      this.meetEntries[key] = !this.meetEntries[key];
      const cell = this.$refs.entryBody?.querySelector(
        `td[data-entry-swimmer-id="${CSS.escape(String(swimmerId))}"][data-entry-event="${CSS.escape(String(eventKey))}"]`,
      );
      if (cell) {
        const entered = this.meetEntries[key];
        cell.textContent = entered ? "X" : "";
        cell.classList.toggle("is-entered", entered);
        cell.setAttribute("aria-label", `${cell.dataset.entrySwimmerName}, ${eventKey}, ${entered ? "entered" : "not entered"}`);
      }
    },

    async cancelEntryEditing() {
      if (this.entryDirty && !window.confirm("Discard unsaved meet-entry changes?")) return;
      this.meetEntries = { ...this.originalMeetEntries };
      this.exitEntryEditing();
      if (this.entryReturnUrl) {
        await SwimNavigation.navigate(this.entryReturnUrl);
        return;
      }
      if (this.hasFilters) {
        await this.generate();
      }
    },

    async saveMeetJson(path, body) {
      return SwimLib.apiRequest(path, { method: "POST", body, key: crypto.randomUUID() });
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
        if (!this.entrySheet?.can_edit) {
          throw new Error(this.entrySheet?.edit_error || "Meet entries cannot be edited.");
        }
        await this.saveMeetJson(`/api/v1/meets/${this.entryPlannedMeetId}/entries`, {
          entries,
          gender: "",
          age_groups: [],
        });
        this.originalMeetEntries = { ...this.meetEntries };
        this.exitEntryEditing();
        if (this.entryReturnUrl) {
          await SwimNavigation.navigate(this.entryReturnUrl);
          return;
        }
        await this.generate({ force: true });
      } catch (error) {
        this.entryError = error.message || "Meet entries could not be saved.";
      } finally {
        this.entrySaving = false;
      }
    },

    entryExportUrl(format) {
      return SwimLib.clubUrl(`/spreadsheet/export/meet/${this.entryPlannedMeetId}/${format}`);
    },

    handleEntryFilterChange() {
      this.persistEntryFilters();
      this.renderEntryTable();
    },

    clearEntryFilters() {
      this.entryGender = "";
      this.entryAgeGroupsSelected = [];
      this.entrySearch = "";
      this.entryShowEnteredOnly = false;
      this.handleEntryFilterChange();
    },

    openExportDialog() {
      if (!this.selectedSeasonId || !this.selectedCourseCode) return;
      this.exportSeason = this.season;
      const selectedGenders = this.gender
        ? [this.gender]
        : (this.options?.genders || []).map((row) => row.value);
      const selectedAges = this.ageGroupsSelected.length
        ? this.ageGroupsSelected
        : (this.options?.age_groups || []);
      this.exportGroups = selectedGenders.flatMap((selectedGender) => (
        selectedAges.map((ageGroup) => `${selectedGender}|${ageGroup}`)
      ));
      this.$refs.exportDialog?.showModal();
    },

    get selectedSeasonOption() {
      return (this.options?.seasons || []).find((row) => String(row.id) === String(this.season)) || null;
    },

    get selectedSeasonId() {
      return this.selectedSeasonOption?.season_id || "";
    },

    get selectedCourseCode() {
      return this.selectedSeasonOption?.course || "";
    },

    get selectedExportSeasonOption() {
      return (this.options?.seasons || []).find((row) => String(row.id) === String(this.exportSeason)) || null;
    },

    get exportSeasonId() {
      return this.selectedExportSeasonOption?.season_id || "";
    },

    get exportCourseCode() {
      return this.selectedExportSeasonOption?.course || "";
    },

    destroy() {
      this.initAbortController?.abort();
      if (this.onKeydown) {
        window.removeEventListener("keydown", this.onKeydown);
      }
      window.removeEventListener("beforeunload", this.onBeforeUnload);
      document.removeEventListener("swimresults:before-navigation", this.onBeforeNavigation);
      window.removeEventListener("scroll", this.onViewportScroll);
      window.removeEventListener("resize", this.onViewportResize);
      if (this.immersiveFrame !== null) cancelAnimationFrame(this.immersiveFrame);
      this.setImmersiveMode(false);
      this.resultsAbortController?.abort();
      this.entryAbortController?.abort();
      if (this.virtualResultFrame !== null) {
        cancelAnimationFrame(this.virtualResultFrame);
      }
    },

    get hasFilters() {
      return Boolean(this.selectedSeasonId && this.selectedCourseCode && this.ageGroupsSelected.length);
    },

    get title() {
      if (!this.sheet) {
        return "Group Times";
      }
      const filters = this.sheet.filters || {};
      const ages = (filters.age_groups || []).join(", ");
      const gender = filters.gender === "M" ? "Male" : filters.gender === "F" ? "Female" : "All";
      return `${ages} ${gender} ${filters.season_label}`;
    },

    get meta() {
      if (!this.sheet) {
        return "Choose season, age group, and course to view a sheet.";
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

    get populatedResultCellCount() {
      const athletes = Array.isArray(this.sheet?.athletes) ? this.sheet.athletes : [];
      let count = 0;
      for (const athlete of athletes) {
        count += Object.values(athlete?.previous_best || {}).filter((cell) => parseCellSeconds(cell) !== null).length;
        for (const meet of (athlete?.meets || [])) {
          count += Object.values(meet?.cells || {}).filter((cell) => parseCellSeconds(cell) !== null || cell?.entry_status === "entered").length;
        }
      }
      return count;
    },

    get eventCount() {
      if (!this.sheet || !Array.isArray(this.sheet.columns)) {
        return 0;
      }
      return this.sheet.columns.length;
    },

    get entryVisibleSwimmers() {
      const swimmers = Array.isArray(this.entrySheet?.swimmers) ? this.entrySheet.swimmers : [];
      const query = this.entrySearch.trim().toLocaleLowerCase();
      return swimmers.filter((swimmer) => (
        (!this.entryGender || swimmer.gender === this.entryGender)
        && (!this.entryAgeGroupsSelected.length || this.entryAgeGroupsSelected.includes(String(swimmer.age_group || "")))
        && (!query || String(swimmer.name || "").toLocaleLowerCase().includes(query))
        && (!this.entryShowEnteredOnly || (this.entrySheet?.events || []).some((event) => this.hasMeetEntry(swimmer.swimmer_id, event.event_key)))
      ));
    },

    get entryDirty() {
      const current = Object.keys(this.meetEntries).filter((key) => this.meetEntries[key]).sort();
      const original = Object.keys(this.originalMeetEntries).filter((key) => this.originalMeetEntries[key]).sort();
      return current.length !== original.length || current.some((key, index) => key !== original[index]);
    },

    get pbDirty() {
      if (!this.pbEditMode) return false;
      const keys = new Set([
        ...Object.keys(this.pbOriginalDrafts),
        ...Object.keys(this.pbDrafts),
      ]);
      return [...keys].some(
        (key) => String(this.pbDrafts[key] || "").trim()
          !== String(this.pbOriginalDrafts[key] || "").trim(),
      );
    },

    get entryVisibleSwimmerCount() {
      return this.entryVisibleSwimmers.length;
    },

    get course() {
      return this.sheet?.filters?.course || "SCY";
    },

    get standardsSeason() {
      if (this.course === "SCM") return "Winter + Summer";
      return this.course === "LCM" ? "Summer" : "Winter";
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
          previous_season_id: filters.previous_season_id ?? null,
          previous_season_label: String(filters.previous_season_label || ""),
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
      if (cell && typeof cell === "object") {
        const cached = cellClassificationCache.get(cell);
        if (cached) {
          return cached;
        }
      }
      if (cell && (cell.standard_label || cell.standard_class)) {
        const label = cell.standard_label || null;
        const classification = {
          label,
          className: cell.standard_class || SwimLib.standardClass(label),
          appearance: cell.standard_appearance || null,
        };
        cellClassificationCache.set(cell, classification);
        return classification;
      }

      const timeSeconds = parseCellSeconds(cell);
      const genderLabel = gender === "M" ? "Male" : gender === "F" ? "Female" : null;
      if (!ageGroup || !genderLabel || !event || timeSeconds === null) {
        const classification = { label: null, className: "standard-none" };
        if (cell && typeof cell === "object") {
          cellClassificationCache.set(cell, classification);
        }
        return classification;
      }
      const key = [ageGroup, genderLabel, event, this.course].join("|");
      const candidates = SwimLib.standardsMap.get(key) || [];
      const presentation = SwimLib.achievementPresentation(candidates, timeSeconds);
      const classification = {
        label: presentation.label,
        className: presentation.cssClass,
        appearance: presentation.appearance,
      };
      if (cell && typeof cell === "object") {
        cellClassificationCache.set(cell, classification);
      }
      return classification;
    },

    resultsKey() {
      return JSON.stringify([this.season, this.gender, [...this.ageGroupsSelected]]);
    },

    async generate({ force = false } = {}) {
      this.persistSelections();
      const requestKey = this.resultsKey();
      if (!force && this.loading && this.activeResultsKey === requestKey) {
        return;
      }
      this.pendingRequestId += 1;
      this.resultsAbortController?.abort();
      this.resultsAbortController = null;
      if (this.entryEditMode) {
        return;
      }
      if (!this.hasFilters) {
        this.sheet = null;
        this.error = null;
        this.rowMetadata = [];
        this.inspectorOpen = false;
        this.inspectorData = null;
        this.setImmersiveMode(false);
        this.activeResultsKey = "";
        this.loadedResultsKey = "";
        this.updateShareContext();
        this.$nextTick(() => {
          this.renderStandardsBand();
          this.renderTable();
        });
        return;
      }

      if (!force && this.loadedResultsKey === requestKey && this.sheet) {
        return;
      }

      const requestId = this.pendingRequestId;
      this.activeResultsKey = requestKey;
      this.resultsAbortController = new AbortController();
      this.loading = true;
      this.error = null;
      this.updateShareContext();

      try {
        const params = new URLSearchParams({ season: this.season, gender: this.gender });
        for (const ageGroup of this.ageGroupsSelected) params.append("age_group", ageGroup);
        const payload = await SwimLib.fetchJson(
          SwimLib.clubUrl(`/api/v1/reports/group-times?${params.toString()}`),
          { signal: this.resultsAbortController.signal },
        );
        if (requestId !== this.pendingRequestId) {
          return;
        }
        this.sheet = this.normalizeSheetPayload(payload);
        this.loadedResultsKey = requestKey;
        this.inspectorOpen = false;
        this.inspectorData = null;
        this.updateShareContext();
        this.renderStandardsBand();
        this.renderTable();
      } catch (err) {
        if (requestId !== this.pendingRequestId || err.name === "AbortError") {
          return;
        }
        this.sheet = null;
        this.loadedResultsKey = "";
        this.rowMetadata = [];
        this.inspectorOpen = false;
        this.inspectorData = null;
        this.error = "We couldn't build this group sheet. Check the four selections and try again.";
        this.updateShareContext();
        this.renderStandardsBand();
        this.renderTable();
      } finally {
        if (requestId === this.pendingRequestId) {
          this.loading = false;
          this.activeResultsKey = "";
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
        const standardTier = String(standardRow.label || "none").split(" · ", 1)[0];
        const standardClass = standardRow.style || SwimLib.standardClass(standardTier);
        const appearance = esc(SwimLib.achievementStyle(standardRow.appearance));
        rows.push(`
          <tr class="sheet-standard-row">
            <th class="sticky-col-1"></th>
            <th class="sticky-col-2 sheet-label-standard ${esc(standardClass)}" style="${appearance}">${esc(standardRow.label)}</th>
            ${columns
              .map((event) => `<td class="sheet-time ${esc(standardClass)}" style="${appearance}">${esc(standardRow.cells[event] || "")}</td>`)
              .join("")}
          </tr>
        `);
      }

      for (const cutRow of topCutRows) {
        const appearance = esc(SwimLib.achievementStyle(cutRow.appearance));
        rows.push(`
          <tr class="sheet-cut-row ${esc(cutRow.style || "")}">
            <th class="sticky-col-1"></th>
            <th class="sticky-col-2 sheet-cut-label" style="${appearance}">${esc(cutRow.label)}</th>
            ${columns
              .map((event) => `<td class="sheet-time ${esc(cutRow.style || "")}" style="${appearance}">${esc(cutRow.cells[event] || "")}</td>`)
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
        this.resultRows = [];
        this.virtualResultsEnabled = false;
        return;
      }

      const esc = SwimLib.escapeHtml;
      const sheet = this.sheet;
      const columns = Array.isArray(sheet.columns) ? sheet.columns : [];
      const athletes = Array.isArray(sheet.athletes) ? sheet.athletes : [];
      this.rowMetadata = [];
      this.resultRows = [];

      tableHead.innerHTML = `
        <tr>
          <th class="sticky-col-1">Athlete</th>
          <th class="sticky-col-2">Row</th>
          ${columns.map((event) => `<th>${esc(event)}</th>`).join("")}
        </tr>
      `;

      let rowIndex = 0;

      for (const [athleteIndex, athlete] of athletes.entries()) {
        this.rowMetadata.push({ type: "previous_best", athleteIndex, meetIndex: null });
        this.resultRows.push({ type: "previous_best", athleteIndex, meetIndex: null, rowIndex });
        const meets = Array.isArray(athlete?.meets) ? athlete.meets : [];
        rowIndex += 1;

        for (const [meetIndex, meet] of meets.entries()) {
          if (this.pbEditMode) break;
          this.rowMetadata.push({ type: "meet", athleteIndex, meetIndex });
          this.resultRows.push({ type: "meet", athleteIndex, meetIndex, rowIndex });
          rowIndex += 1;
        }
      }

      this.virtualResultsEnabled = this.resultRows.length > 500;
      this.virtualResultStart = -1;
      this.virtualResultEnd = -1;
      this.renderResultsWindow({ force: true });
      this.bindSpreadsheetInteractions();
    },

    resultRowMarkup(row) {
      const esc = SwimLib.escapeHtml;
      const sheet = this.sheet;
      const columns = Array.isArray(sheet?.columns) ? sheet.columns : [];
      const athlete = sheet?.athletes?.[row.athleteIndex] || {};
      const athleteAgeGroup = athlete.age_group || "";
      let columnIndex = 0;
      const cellContent = (cell) => {
        return esc(formatTimeCell(cell));
      };
      const cellMarkup = (cell, className, appearance) => {
        const markup = `<td data-row-index="${row.rowIndex}" data-col-index="${columnIndex}" class="${esc(className)}" style="${esc(SwimLib.achievementStyle(appearance))}">${cellContent(cell)}</td>`;
        columnIndex += 1;
        return markup;
      };

      if (row.type === "previous_best") {
        const previousBest = athlete && typeof athlete.previous_best === "object" && athlete.previous_best ? athlete.previous_best : {};
        return `
          <tr class="sheet-athlete-row" data-result-row="${row.rowIndex}">
            <th class="sticky-col-1 sheet-athlete-name">${esc(athlete.name || "Unknown athlete")}</th>
            <th class="sticky-col-2 sheet-best-label">Previous Best</th>
            ${columns.map((event) => {
              const cell = previousBest[event] || null;
              const classification = this.classifyCell(cell, event, athlete.gender, athleteAgeGroup);
              if (this.pbEditMode) {
                const key = this.previousBestDraftKey(athlete.swimmer_id, event);
                const value = this.pbDrafts[key] ?? formatTimeCell(cell);
                const markup = `<td data-row-index="${row.rowIndex}" data-col-index="${columnIndex}" class="sheet-time sheet-pb-editable"><input class="sheet-pb-input" type="text" inputmode="decimal" data-pb-key="${esc(key)}" data-pb-swimmer-id="${esc(athlete.swimmer_id)}" data-pb-event="${esc(event)}" value="${esc(value)}" aria-label="${esc(`${athlete.name || 'Swimmer'} ${event} previous best`)}" placeholder="—"></td>`;
                columnIndex += 1;
                return markup;
              }
              return cellMarkup(cell, `sheet-time ${classification.className}`, classification.appearance);
            }).join("")}
          </tr>
        `;
      }

      const meet = athlete.meets?.[row.meetIndex] || {};
      const meetCells = meet && typeof meet.cells === "object" && meet.cells ? meet.cells : {};
      const rowClasses = ["sheet-meet-row"];
      if (!meet.participated) rowClasses.push("sheet-meet-row-inactive");
      return `
        <tr class="${rowClasses.join(" ")}" data-result-row="${row.rowIndex}">
          <th class="sticky-col-1"></th>
          <th class="sticky-col-2 sheet-meet-label">${esc(formatMeetLabel(meet))}</th>
          ${columns.map((event) => {
            const cell = meetCells[event] || null;
            const classification = this.classifyCell(cell, event, athlete.gender, athleteAgeGroup);
            return cellMarkup(cell, cell ? `sheet-time ${classification.className}` : "sheet-empty-cell", classification.appearance);
          }).join("")}
        </tr>
      `;
    },

    renderResultsWindow({ force = false } = {}) {
      const tableBody = this.$refs.sheetBody;
      const wrap = this.$refs.sheetWrap;
      if (!tableBody || !wrap || !this.sheet) {
        return;
      }
      const totalRows = this.resultRows.length;
      let start = 0;
      let end = totalRows;
      if (this.virtualResultsEnabled) {
        const buffer = 18;
        start = Math.max(0, Math.floor(wrap.scrollTop / this.virtualResultRowHeight) - buffer);
        end = Math.min(totalRows, Math.ceil((wrap.scrollTop + wrap.clientHeight) / this.virtualResultRowHeight) + buffer);
      }
      if (!force && start === this.virtualResultStart && end === this.virtualResultEnd) {
        return;
      }
      this.virtualResultStart = start;
      this.virtualResultEnd = end;
      const columnCount = (this.sheet.columns?.length || 0) + 2;
      const rows = [];
      if (start > 0) {
        rows.push(`<tr class="sheet-virtual-spacer" aria-hidden="true"><td colspan="${columnCount}" style="height:${start * this.virtualResultRowHeight}px"></td></tr>`);
      }
      for (const row of this.resultRows.slice(start, end)) {
        rows.push(this.resultRowMarkup(row));
      }
      if (end < totalRows) {
        rows.push(`<tr class="sheet-virtual-spacer" aria-hidden="true"><td colspan="${columnCount}" style="height:${(totalRows - end) * this.virtualResultRowHeight}px"></td></tr>`);
      }
      tableBody.innerHTML = rows.join("");
      this.bindSpreadsheetInteractions();
    },

    scheduleResultsWindowRender() {
      if (!this.virtualResultsEnabled || this.virtualResultFrame !== null) {
        return;
      }
      this.virtualResultFrame = requestAnimationFrame(() => {
        this.virtualResultFrame = null;
        this.renderResultsWindow();
      });
    },

    ensureResultRowVisible(rowIndex) {
      if (!this.virtualResultsEnabled || this.spreadsheetCell(rowIndex, this.selectedCell.col)) {
        return;
      }
      const wrap = this.$refs.sheetWrap;
      if (!wrap) {
        return;
      }
      const rowTop = rowIndex * this.virtualResultRowHeight;
      const rowBottom = rowTop + this.virtualResultRowHeight;
      if (rowTop < wrap.scrollTop) {
        wrap.scrollTop = rowTop;
      } else if (rowBottom > wrap.scrollTop + wrap.clientHeight) {
        wrap.scrollTop = Math.max(0, rowBottom - wrap.clientHeight);
      }
      this.renderResultsWindow({ force: true });
    },

    renderEntryTable() {
      const tableHead = this.$refs.entryHead;
      const tableBody = this.$refs.entryBody;
      if (!tableHead || !tableBody || !this.entrySheet) {
        return;
      }
      const esc = SwimLib.escapeHtml;
      const events = Array.isArray(this.entrySheet.events) ? this.entrySheet.events : [];
      const swimmers = this.entryVisibleSwimmers;
      tableHead.innerHTML = `
        <tr>
          <th class="sticky-col-1">Swimmer</th>
          ${events.map((event) => `<th>${esc(event.label || event.event_key)}</th>`).join("")}
        </tr>
      `;
      tableBody.innerHTML = swimmers.map((swimmer, rowIndex) => {
        const swimmerName = swimmer.name || "Unknown swimmer";
        const gender = String(swimmer.gender || "").toUpperCase();
        const genderLabel = gender === "F" ? "Female" : gender === "M" ? "Male" : "Gender not set";
        const genderClass = gender === "F" ? "is-female" : gender === "M" ? "is-male" : "is-unknown";
        return `
          <tr class="sheet-entry-row ${genderClass}">
            <th class="sticky-col-1 sheet-athlete-name"><span class="sheet-entry-name">${esc(swimmerName)}</span><span class="sheet-entry-gender ${genderClass}">${esc(genderLabel)}</span></th>
            ${events.map((event, colIndex) => {
              const eventKey = String(event.event_key || "");
              const entered = this.hasMeetEntry(swimmer.swimmer_id, eventKey);
              return `<td data-row-index="${rowIndex}" data-col-index="${colIndex}" data-entry-swimmer-id="${esc(swimmer.swimmer_id)}" data-entry-swimmer-name="${esc(swimmerName)}" data-entry-event="${esc(eventKey)}" class="sheet-entry-cell${entered ? " is-entered" : ""}" role="button" tabindex="-1" aria-label="${esc(`${swimmerName}, ${eventKey}, ${entered ? "entered" : "not entered"}`)}">${entered ? "X" : ""}</td>`;
            }).join("")}
          </tr>
        `;
      }).join("");
      this.selectedCell = { row: 0, col: 0 };
      this.bindSpreadsheetInteractions();
    },

    setImmersiveMode(enabled) {
      this.setImmersiveProgress(enabled ? 1 : 0);
    },

    nativePageScroll() {
      return window.matchMedia("(max-width: 768px)").matches;
    },

    setImmersiveProgress(progress) {
      this.immersiveProgress = Math.max(0, Math.min(1, progress));
      this.immersive = this.immersiveProgress > 0;
      this.$root.style.setProperty("--sheet-immersive-progress", this.immersiveProgress);
      document.body.classList.toggle("sheet-immersive", this.immersive);
    },

    measureImmersiveChrome() {
      if (this.immersiveProgress || this.nativePageScroll()) return;
      for (const node of this.$root.querySelectorAll(".sheet-view-bar, .sheet-filters, .sheet-entry-filters, .sheet-filter-toggle, .sheet-summary, .sheet-standards-band")) {
        node.style.removeProperty("--sheet-chrome-height");
        node.style.removeProperty("--sheet-chrome-margin-top");
        node.style.removeProperty("--sheet-chrome-margin-bottom");
        const style = getComputedStyle(node);
        const height = node.getBoundingClientRect().height;
        if (!height) continue;
        node.style.setProperty("--sheet-chrome-height", `${height}px`);
        node.style.setProperty("--sheet-chrome-margin-top", style.marginTop);
        node.style.setProperty("--sheet-chrome-margin-bottom", style.marginBottom);
      }
    },

    scheduleImmersiveSync() {
      if (this.immersiveFrame !== null) return;
      this.immersiveFrame = requestAnimationFrame(() => {
        this.immersiveFrame = null;
        this.syncImmersiveModeFromScroll();
      });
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
      const wrap = this.currentGridWrap();
      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const behavior = reducedMotion ? "instant" : "smooth";
      if (this.nativePageScroll()) window.scrollTo({ top: 0, behavior });
      else if (wrap) wrap.scrollTo({ top: 0, left: wrap.scrollLeft, behavior });
    },

    closeInspector() {
      this.inspectorOpen = false;
      this.pbError = "";
    },

    previousBestDraftKey(swimmerId, event) {
      return `${swimmerId}|${event}`;
    },

    startPreviousBestEditing() {
      if (!this.canEditPreviousBests || !this.sheet) return;
      this.pbDrafts = {};
      for (const athlete of this.sheet.athletes || []) {
        for (const event of this.sheet.columns || []) {
          const key = this.previousBestDraftKey(athlete.swimmer_id, event);
          this.pbDrafts[key] = formatTimeCell(athlete.previous_best?.[event] || null);
        }
      }
      this.pbOriginalDrafts = { ...this.pbDrafts };
      this.pbError = "";
      this.closeInspector();
      this.pbEditMode = true;
      this.renderTable();
    },

    cancelPreviousBestEditing() {
      if (this.pbDirty && !window.confirm("Discard unsaved previous-best changes?")) return;
      this.pbEditMode = false;
      this.pbDrafts = {};
      this.pbOriginalDrafts = {};
      this.closeInspector();
      this.renderTable();
    },

    async savePreviousBestEdits() {
      if (!this.canEditPreviousBests || !this.pbEditMode) return;
      const updates = [];
      for (const [key, value] of Object.entries(this.pbDrafts)) {
        const normalized = String(value || "").trim();
        if (normalized === String(this.pbOriginalDrafts[key] || "").trim()) continue;
        const separator = key.indexOf("|");
        if (!normalized || separator < 1) {
          this.pbError = "Enter a positive time for every changed cell, or restore its original value.";
          return;
        }
        updates.push({
          swimmer_id: Number(key.slice(0, separator)),
          event: key.slice(separator + 1),
          time_text: normalized,
        });
      }
      if (!updates.length) {
        this.pbEditMode = false;
        this.renderTable();
        return;
      }
      this.pbAbortController?.abort();
      this.pbAbortController = new AbortController();
      this.pbSaving = true;
      this.pbError = "";
      try {
        await SwimLib.apiRequest("/api/v1/personal-bests", {
          method: "POST",
          key: crypto.randomUUID(),
          body: {
            season_id: this.selectedSeasonId,
            course: this.selectedCourseCode,
            updates,
          },
          signal: this.pbAbortController.signal,
        });
        this.pbEditMode = false;
        this.pbDrafts = {};
        this.pbOriginalDrafts = {};
        await this.generate({ force: true });
      } catch (error) {
        if (error.name !== "AbortError") {
          this.pbError = error.message || "The personal best could not be saved.";
        }
      } finally {
        this.pbSaving = false;
      }
    },

    startInspectorTouch(event) {
      const firstTouch = event.touches && event.touches[0];
      const fromHandle = event.target instanceof Element && Boolean(event.target.closest(".cell-inspector-handle"));
      const atTop = Number(event.currentTarget?.scrollTop || 0) <= 0;
      this.inspectorTouchAllowed = fromHandle || atTop;
      this.inspectorTouchStartY = this.inspectorTouchAllowed && firstTouch ? firstTouch.clientY : null;
    },

    endInspectorTouch(event) {
      const startY = this.inspectorTouchStartY;
      const touch = event.changedTouches && event.changedTouches[0];
      this.inspectorTouchStartY = null;
      const allowed = this.inspectorTouchAllowed;
      this.inspectorTouchAllowed = false;
      if (!allowed || startY === null || !touch) {
        return;
      }
      if ((touch.clientY - startY) > 50) {
        this.closeInspector();
      }
    },

    spreadsheetCells() {
      return Array.from(this.currentGridBody()?.querySelectorAll("td[data-row-index][data-col-index]") || []);
    },

    spreadsheetCell(row, col) {
      return this.currentGridBody()?.querySelector(`td[data-row-index="${row}"][data-col-index="${col}"]`) || null;
    },

    currentGridBody() {
      return this.entryEditMode ? this.$refs.entryBody : this.$refs.sheetBody;
    },

    currentGridWrap() {
      return this.entryEditMode ? this.$refs.entryWrap : this.$refs.sheetWrap;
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
        this.currentGridWrap()?.focus();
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

      const previousBest = athlete.previous_best || {};
      const meets = Array.isArray(athlete.meets) ? athlete.meets : [];

      let selectedCell = null;
      let sourceMeet = null;
      if (rowMeta.type === "previous_best") {
        selectedCell = previousBest[event] || null;
        sourceMeet = selectedCell ? { meet_name: selectedCell.meet_name, meet_date: selectedCell.meet_date } : null;
      } else {
        const meet = meets[rowMeta.meetIndex] || null;
        selectedCell = meet?.cells?.[event] || null;
        sourceMeet = meet;
      }

      const selectedSeconds = parseCellSeconds(selectedCell);
      const classification = this.classifyCell(selectedCell, event, athlete.gender, athlete.age_group || "");
      const history = this.eventHistory(athlete, event);
      const nextStandardText = this.nextStandardText(event, athlete, selectedSeconds);
      const marginText = this.marginText(event, athlete, selectedSeconds, selectedCell?.current_comparison?.standard_label || (selectedCell?.is_manual_pb ? classification.label : null));
      const regionalText = this.cutText("regional", event, selectedCell, selectedSeconds, athlete);
      const ageGroupText = this.cutText("age_group_champs", event, selectedCell, selectedSeconds, athlete);
      const seniorCuts = (selectedCell?.senior_cuts || []).map((cut) => ({
        ...cut,
        detail: cut.qualified
          ? `${cut.label} Qualifier ✓`
          : `${cut.label}: ${(selectedSeconds - Number(cut.seconds)).toFixed(2)}s away`,
      }));

      const previousBestCell = previousBest[event] || null;
      const previousBestSeconds = parseCellSeconds(previousBestCell);
      const sourceLabel = selectedCell?.is_manual_pb
        ? "Coach-entered result · no meet or date"
        : sourceMeet
          ? `${sourceMeet.meet_name || "Meet"} · ${SwimLib.formatDate(sourceMeet.meet_date)}`
          : "No meet context available";

      let bestText = previousBestSeconds === null ? "No previous-season time" : "Previous Best ✓";
      if (rowMeta.type !== "previous_best" && selectedSeconds !== null && previousBestSeconds !== null) {
        const delta = selectedSeconds - previousBestSeconds;
        bestText = Math.abs(delta) <= 0.01
          ? "Matches previous best"
          : delta < 0
            ? `${Math.abs(delta).toFixed(2)}s faster than previous best (${_formatDeltaTarget(previousBestSeconds)})`
            : `${delta.toFixed(2)}s off previous best (${_formatDeltaTarget(previousBestSeconds)})`;
      }

      const regionalQualified = !!selectedCell?.regional_qualified;
      const ageGroupQualified = !!selectedCell?.age_group_qualified;

      this.inspectorData = {
        swimmerId: athlete.swimmer_id || athlete.swimmerId || "",
        athleteName: athlete.name || "Unknown athlete",
        event,
        isPreviousBest: rowMeta.type === "previous_best",
        isManualPb: Boolean(selectedCell?.is_manual_pb),
        timeDisplay: selectedCell ? formatTimeCell(selectedCell) : "No time",
        standardText: classification.label ? `${classification.label} Standard` : "No standard shown",
        standardAppearance: classification.appearance,
        standardClass: classification.label
          ? `status-pill ${classification.className || ""}`.trim()
          : "status-pill standard-none",
        comparisonBadges: selectedCell?.current_comparison?.club_achievements || [],
        nextStandardText,
        marginText,
        sourceText: sourceLabel,
        bestText,
        regionalText,
        regionalQualified,
        regionalLabel: selectedCell?.regional_label || "Regionals",
        regionalAppearance: selectedCell?.regional_appearance,
        ageGroupText,
        ageGroupQualified,
        ageGroupLabel: selectedCell?.age_group_label || "Age Groups",
        ageGroupAppearance: selectedCell?.age_group_appearance,
        seniorCuts,
        emptyText: selectedCell
          ? ""
          : rowMeta.type === "previous_best"
            ? "No previous best is recorded for this event."
            : "No time recorded for this event at this meet.",
        history: history.slice(0, 3).map((item) => ({
          time: item.timeDisplay,
          meet: item.meet_name || "Meet",
          date: SwimLib.formatDate(item.meet_date),
          rounds: (item.rounds || []).map((r) => ({ round: roundLabel(r.round_name) || "—", time: r.time_text })),
        })),
        improvementText: this.historyImprovementText(history),
      };
      this.pbError = "";
      this.inspectorOpen = true;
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
          const label = roundLabel(name);
          if (label === "Prelims") return 0;
          if (label === "Swim-off") return 1;
          if (label === "Finals") return 2;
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
      const genderLabel = athlete.gender === "M" ? "Male" : athlete.gender === "F" ? "Female" : null;
      if (!genderLabel) {
        return "";
      }
      // Sort slowest standard first so `find` returns the closest unmet
      // tier (e.g. swimmer with AAA gets AAAA as "next up", swimmer below
      // B gets B — not always AAAA).
      const candidates = SwimLib.standardCandidates(athlete.age_group, genderLabel, event, this.course, athlete.competition_age ?? athlete.group_age ?? athlete.current_swimmer_age ?? athlete.swimmer_age)
        .map((row) => ({ label: row.label, seconds: Number(row.seconds) }))
        .filter((row) => !Number.isNaN(row.seconds))
        .sort((left, right) => right.seconds - left.seconds);
      const next = candidates.find((row) => row.seconds < selectedSeconds);
      if (!next) {
        return "";
      }
      return `Current cuts: ↑ ${(selectedSeconds - next.seconds).toFixed(2)}s from ${next.label} (${_formatDeltaTarget(next.seconds)})`;
    },

    marginText(event, athlete, selectedSeconds, currentLabel) {
      if (selectedSeconds === null || !currentLabel) {
        return "";
      }
      const genderLabel = athlete.gender === "M" ? "Male" : athlete.gender === "F" ? "Female" : null;
      if (!genderLabel) {
        return "";
      }
      const candidates = SwimLib.standardCandidates(athlete.age_group, genderLabel, event, this.course, athlete.competition_age ?? athlete.group_age ?? athlete.current_swimmer_age ?? athlete.swimmer_age);
      const current = candidates.find((row) => row.label === currentLabel);
      const cutoffSeconds = Number(current?.seconds);
      if (Number.isNaN(cutoffSeconds)) {
        return "";
      }
      return `Current cuts: ↓ ${(cutoffSeconds - selectedSeconds).toFixed(2)}s faster than ${currentLabel}`;
    },

    cutText(meetLevel, event, selectedCell, selectedSeconds, athlete) {
      const isRegional = meetLevel === "regional";
      const label = (isRegional ? selectedCell?.regional_label : selectedCell?.age_group_label)
        || (isRegional ? "Regionals" : "Age Groups");
      if (!this.sheet) {
        return `${label}: —`;
      }
      if (selectedCell?.[isRegional ? "regional_qualified" : "age_group_qualified"]) {
        return `${label} Qualifier ✓`;
      }
      const directCut = parseDisplayTimeToSeconds(isRegional ? selectedCell?.regional_cut : selectedCell?.age_group_cut);
      if (selectedSeconds !== null && directCut !== null) {
        return `${label}: ${(selectedSeconds - directCut).toFixed(2)}s away`;
      }
      if (selectedCell?.standards_basis?.kind === "historical") return `${label}: historical cut unavailable`;
      const ageLabel = selectedCell?.illinois_age_label || illinoisAgeLabel(athlete?.group_age);
      const genderSuffix = !this.sheet.filters.gender ? ` · ${athlete.gender === "M" ? "Male" : "Female"}` : "";
      const targetLabel = (ageLabel ? `${label} ${ageLabel}` : label) + genderSuffix;
      const row = (this.sheet.top_cut_rows || []).find((item) => item.label === targetLabel);
      const cutSeconds = parseDisplayTimeToSeconds(row?.cells?.[event]);
      if (selectedSeconds === null || cutSeconds === null) {
        return `${label}: —`;
      }
      return `${label}: ${(selectedSeconds - cutSeconds).toFixed(2)}s away`;
    },

    syncImmersiveModeFromScroll() {
      const wrap = this.currentGridWrap();
      if (!wrap || this.$root.hidden || (!this.entryEditMode && !this.sheet)) {
        return;
      }
      this.measureImmersiveChrome();
      this.setImmersiveProgress((this.nativePageScroll() ? window.scrollY : wrap.scrollTop) / 240);
      if (!this.entryEditMode && this.$refs.standardsWrap) {
        this.$refs.standardsWrap.scrollLeft = wrap.scrollLeft;
      }
    },

    isTouchDevice() {
      return "ontouchstart" in window || navigator.maxTouchPoints > 0;
    },

    bindSpreadsheetInteractions() {
      const wrap = this.currentGridWrap();
      if (!wrap) {
        return;
      }

      const tbody = this.currentGridBody();
      if (tbody && !tbody._delegated) {
        tbody.addEventListener("click", (event) => {
          if (this.pbEditMode && event.target.closest(".sheet-pb-input")) return;
          const cell = event.target.closest("td[data-row-index][data-col-index]");
          if (cell) {
            if (this.entryEditMode && cell.dataset.entrySwimmerId && cell.dataset.entryEvent) {
              this.selectedCell = { row: Number(cell.dataset.rowIndex), col: Number(cell.dataset.colIndex) };
              this.toggleMeetEntry(Number(cell.dataset.entrySwimmerId), cell.dataset.entryEvent);
              return;
            }
            this.selectCell(Number(cell.dataset.rowIndex), Number(cell.dataset.colIndex), { focusWrap: true, openInspector: true });
          }
        });
        tbody.addEventListener("input", (event) => {
          const input = event.target.closest("input[data-pb-key]");
          if (input && this.pbEditMode) this.pbDrafts[input.dataset.pbKey] = input.value;
        });
        tbody._delegated = true;
      }

      const cells = this.spreadsheetCells();
      const selectedRowIsValid = this.entryEditMode
        ? this.selectedCell.row >= 0 && this.selectedCell.row < this.entryVisibleSwimmerCount
        : this.selectedCell.row >= 0 && this.selectedCell.row < this.resultRows.length;
      if (!selectedRowIsValid && cells.length) {
        this.selectedCell = {
          row: Number(cells[0].dataset.rowIndex),
          col: Number(cells[0].dataset.colIndex),
        };
      }
      this.selectCell(this.selectedCell.row, this.selectedCell.col, { scroll: false, openInspector: false });
      this.measureImmersiveChrome();

      if (!wrap._immersiveListenersBound) {
        wrap.addEventListener("scroll", () => {
          if (wrap !== this.currentGridWrap()) return;
          this.scheduleImmersiveSync();
          if (!this.entryEditMode) this.scheduleResultsWindowRender();
        }, { passive: true });
        wrap._immersiveListenersBound = true;
      }

      if (wrap.scrollTop > 1) this.syncImmersiveModeFromScroll();
    },

    handleKeydown(event) {
      if (event.key === "Escape" && this.inspectorOpen) {
        event.preventDefault();
        this.closeInspector();
        return;
      }

      const gridWrap = this.currentGridWrap();
      if ((!this.entryEditMode && !this.sheet) || !gridWrap || gridWrap.offsetParent === null) {
        return;
      }

      const target = event.target;
      if (target instanceof HTMLElement && ["INPUT", "SELECT", "TEXTAREA", "BUTTON"].includes(target.tagName)) {
        return;
      }

      if ((event.key === " " || event.key === "Enter") && this.entryEditMode) {
        const cell = this.spreadsheetCell(this.selectedCell.row, this.selectedCell.col);
        if (cell?.dataset.entrySwimmerId && cell.dataset.entryEvent) {
          event.preventDefault();
          this.toggleMeetEntry(Number(cell.dataset.entrySwimmerId), cell.dataset.entryEvent);
        }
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
      const maxRow = this.entryEditMode
        ? this.entryVisibleSwimmerCount - 1
        : this.resultRows.length - 1;
      const maxCol = this.entryEditMode
        ? (this.entrySheet?.events?.length || 0) - 1
        : (this.sheet?.columns?.length || 0) - 1;

      if (nextRow < 0 || nextCol < 0 || nextRow > maxRow || nextCol > maxCol) {
        return;
      }

      if (!this.entryEditMode) {
        this.ensureResultRowVisible(nextRow);
      }
      const candidate = this.spreadsheetCell(nextRow, nextCol);
      if (candidate) {
        event.preventDefault();
        this.selectCell(nextRow, nextCol, { focusWrap: true, openInspector: !this.entryEditMode });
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
        ageGroups: [...this.ageGroupsSelected],
        page: "spreadsheet",
        hasFilters: this.hasFilters && this.ageGroupsSelected.length === 1,
        seasonId: this.selectedSeasonId,
        seasonLabel,
        gender: this.gender,
        ageGroup: this.ageGroupsSelected.length === 1 ? this.ageGroupsSelected[0] : "",
        course: this.selectedCourseCode,
      };
    },
  }));
});

function _formatDeltaTarget(seconds) {
  return SwimLib.formatTime({ time_seconds: seconds });
}
