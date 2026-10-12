SwimLib.registerComponents(() => {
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
        await SwimNavigation.navigate(SwimLib.clubUrl(`/meets/${meet.public_id}?message=Meet%20details%20saved.`));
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
      return SwimLib.sortRows(
        this.meets,
        this.sortDirection,
        (meet) => this.sortValue(meet, this.sortKey),
        (meet) => meet.name || "",
      );
    },

    get filteredMeets() {
      return this.sortedMeets.filter((meet) => {
        const seasonMatches = !this.selectedSeason || this.meetSeasonKey(meet) === this.selectedSeason;
        const searchMatches = SwimLib.matchesSearch(this.search, [meet.name, meet.venue]);
        const isPast = String(meet.end_date || meet.start_date || "") < this.today;
        const rangeMatches = this.range === "all" || (this.range === "past" ? isPast : !isPast);
        return seasonMatches && searchMatches && rangeMatches;
      });
    },

    toggleSort(key) {
      const next = SwimLib.nextTableSort(this.sortKey, this.sortDirection, key);
      this.sortKey = next.key;
      this.sortDirection = next.direction;
      this.$nextTick(() => this.applyMeetOrder());
    },

    sortAria(key) {
      return SwimLib.tableSortAria(this.sortKey, this.sortDirection, key);
    },

    sortIndicator(key) {
      return SwimLib.tableSortIndicator(this.sortKey, this.sortDirection, key);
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
