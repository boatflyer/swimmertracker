document.addEventListener("alpine:init", () => {
  Alpine.data("apiMeetForm", () => ({
    error: "", saving: false, controller: null, key: null, fingerprint: null,
    destroy() { this.controller?.abort(); },
    async save(event) {
      event.preventDefault(); event.stopImmediatePropagation();
      if (this.saving) return;
      const form = event.target;
      const data = Object.fromEntries(new FormData(form));
      delete data.csrf_token;
      const fingerprint = JSON.stringify(data);
      if (fingerprint !== this.fingerprint) { this.key = crypto.randomUUID(); this.fingerprint = fingerprint; }
      this.saving = true; this.error = ""; this.controller = new AbortController();
      try {
        const meet = await SwimLib.apiRequest(form.dataset.apiPath, { method: form.dataset.apiMethod || "POST", body: data,
          key: this.key, revision: form.dataset.revision, signal: this.controller.signal });
        window.location.assign(SwimLib.clubUrl(`/meets/${meet.id}?message=Meet%20details%20saved.`));
      } catch (error) { if (error.name !== "AbortError") this.error = error.message; }
      finally { this.saving = false; }
    },
  }));
  Alpine.data("meetProgram", () => ({
    error: "", saving: false, controller: null,
    selectAll() { for (const input of this.$root.querySelectorAll('input[name="event_key"]')) input.checked = true; },
    destroy() { this.controller?.abort(); },
    async save(event) {
      if (this.saving) return;
      const keys = new FormData(event.target).getAll("event_key");
      if (!keys.length) { this.error = "Choose at least one offered event."; return; }
      this.saving = true; this.error = ""; this.controller = new AbortController();
      try {
        await SwimLib.apiRequest(`/api/v1/meets/${event.target.dataset.meetId}/events`, {
          method: "POST", body: { event_keys: keys }, key: crypto.randomUUID(), signal: this.controller.signal,
        });
        window.location.assign(SwimLib.clubUrl(`/meets/${event.target.dataset.meetId}`));
      } catch (error) { if (error.name !== "AbortError") this.error = error.message; }
      finally { this.saving = false; }
    },
  }));
  Alpine.data("meetListPage", () => ({
    meets: [],
    today: "",
    defaultSeason: "",
    selectedSeason: "",
    search: "",
    range: "all",
    sortKey: "date",
    sortDirection: "asc",

    init() {
      const dataNode = document.getElementById("planned-meets-list-data");
      try {
        const parsed = JSON.parse(dataNode?.textContent || "[]");
        this.meets = Array.isArray(parsed) ? parsed : [];
      } catch (_error) {
        this.meets = [];
      }
      this.today = String(this.$root.dataset.today || "");
      this.defaultSeason = String(this.$root.dataset.defaultSeason || "");
      this.selectedSeason = this.defaultSeason;
      this.restoreFilters();
      for (const key of ["selectedSeason", "search", "range", "sortKey", "sortDirection"]) {
        this.$watch(key, () => this.saveFilters());
      }
      this.$nextTick(() => this.applyMeetOrder());
      if (document.querySelector(".meets-page .callout[role='alert']")) {
        this.$nextTick(() => this.$refs.createDialog?.showModal());
      }
    },

    filterStorageKey() {
      return `swimresults.meetFilters:${window.SwimContext?.clubPrefix || "default"}`;
    },

    restoreFilters() {
      try {
        const saved = JSON.parse(window.localStorage.getItem(this.filterStorageKey()) || "{}");
        const seasonSelect = this.$root.querySelector("#meet-season-filter");
        const seasonValues = seasonSelect instanceof HTMLSelectElement
          ? new Set([...seasonSelect.options].map((option) => option.value))
          : new Set(["", this.defaultSeason]);
        const sameDefaultSeason = String(saved.defaultSeason || "") === this.defaultSeason;
        if (sameDefaultSeason && typeof saved.selectedSeason === "string" && seasonValues.has(saved.selectedSeason)) this.selectedSeason = saved.selectedSeason;
        if (["all", "past", "future"].includes(saved.range)) this.range = saved.range;
        if (["date", "name", "venue", "course", "status"].includes(saved.sortKey)) this.sortKey = saved.sortKey;
        if (["asc", "desc"].includes(saved.sortDirection)) this.sortDirection = saved.sortDirection;
        this.search = typeof saved.search === "string" ? saved.search : "";
      } catch (_error) {
        this.selectedSeason = this.defaultSeason;
      }
    },

    saveFilters() {
      try {
        window.localStorage.setItem(this.filterStorageKey(), JSON.stringify({
          selectedSeason: this.selectedSeason,
          defaultSeason: this.defaultSeason,
          search: this.search,
          range: this.range,
          sortKey: this.sortKey,
          sortDirection: this.sortDirection,
        }));
      } catch (_error) {
        return;
      }
    },

    normalizedCourse(meet) {
      const course = String(meet.course || "").toUpperCase();
      return course === "M" ? "S" : course;
    },

    meetSeasonKey(meet) {
      const seasonId = String(meet.season_id ?? "");
      const courseType = String(meet.course_type || "");
      return seasonId && courseType ? `${seasonId}:${courseType}` : "";
    },

    meetStatus(meet) {
      if (meet.status === "cancelled") return "Cancelled";
      if (Number(meet.imported_meet_count || 0) > 0) return "Results added";
      return String(meet.end_date || meet.start_date || "") < this.today ? "Results needed" : "Future meet";
    },

    sortValue(meet, key) {
      if (key === "date") return String(meet.start_date || "");
      if (key === "name") return String(meet.name || "");
      if (key === "venue") return String(meet.venue || "");
      if (key === "course") return this.normalizedCourse(meet);
      if (key === "status") return this.meetStatus(meet);
      return "";
    },

    get sortedMeets() {
      const direction = this.sortDirection === "desc" ? -1 : 1;
      return [...this.meets].sort((left, right) => {
        const primary = this.sortValue(left, this.sortKey).localeCompare(
          this.sortValue(right, this.sortKey),
          undefined,
          { numeric: true, sensitivity: "base" },
        );
        if (primary) return primary * direction;
        return String(left.name || "").localeCompare(String(right.name || ""), undefined, { sensitivity: "base" });
      });
    },

    get filteredMeets() {
      const query = this.search.trim().toLowerCase();
      return this.sortedMeets.filter((meet) => {
        const seasonMatches = !this.selectedSeason || this.meetSeasonKey(meet) === this.selectedSeason;
        const haystack = `${meet.name || ""} ${meet.venue || ""}`.toLowerCase();
        const searchMatches = !query || haystack.includes(query);
        const isPast = String(meet.end_date || meet.start_date || "") < this.today;
        const rangeMatches = this.range === "all" || (this.range === "past" ? isPast : !isPast);
        return seasonMatches && searchMatches && rangeMatches;
      });
    },

    toggleSort(key) {
      if (this.sortKey === key) {
        this.sortDirection = this.sortDirection === "asc" ? "desc" : "asc";
      } else {
        this.sortKey = key;
        this.sortDirection = "asc";
      }
      this.$nextTick(() => this.applyMeetOrder());
    },

    sortAria(key) {
      if (this.sortKey !== key) return "none";
      return this.sortDirection === "asc" ? "ascending" : "descending";
    },

    sortIndicator(key) {
      if (this.sortKey !== key) return "";
      return this.sortDirection === "asc" ? "↑" : "↓";
    },

    applyMeetOrder() {
      const body = this.$refs.meetTableBody;
      if (!(body instanceof HTMLTableSectionElement)) return;
      const rows = new Map(
        [...body.querySelectorAll("tr[data-meet-row]")].map((row) => [String(row.dataset.meetRow || ""), row]),
      );
      for (const meet of this.sortedMeets) {
        const row = rows.get(String(meet.planned_meet_id));
        if (row) body.appendChild(row);
      }
    },

    isMeetVisible(meetId) {
      return this.filteredMeets.some((meet) => Number(meet.planned_meet_id) === Number(meetId));
    },

    clearFilters() {
      this.selectedSeason = "";
      this.search = "";
      this.range = "all";
    },
  }));

  Alpine.data("meetDetailPage", () => ({
    init() {
      if (new URLSearchParams(window.location.search).get("edit") === "1") {
        this.$nextTick(() => this.$refs.editDialog?.showModal());
      }
    },
  }));
});
