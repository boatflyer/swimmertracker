SwimLib.registerComponents(() => {
  Alpine.data("rosterPage", () => ({
    swimmers: [],
    seasonLabel: "",
    ageGroups: [],
    search: "",
    gender: "",
    ageGroupsSelected: [],
    selectedIds: [],
    editForm: {},
    selectedSwimmer: null,
    sortKey: "name",
    sortDirection: "asc",
    ageDisplayDay: "",
    ageTimer: null,
    ageController: null,
    ageVisibilityListener: null,


    init() {
      const node = document.getElementById("roster-page-data");
      try {
        const parsed = JSON.parse(node?.textContent || "{}");
        this.swimmers = Array.isArray(parsed) ? parsed : (Array.isArray(parsed.swimmers) ? parsed.swimmers : []);
        this.seasonLabel = Array.isArray(parsed) ? "" : String(parsed.season_label || "");
        this.ageGroups = Array.isArray(parsed.age_groups) ? parsed.age_groups.map(String) : [];
      } catch (error) {
        this.swimmers = [];
      }
      const saved = this.savedFilters();
      this.gender = ["", "M", "F"].includes(saved.gender) ? saved.gender : "";
      this.search = typeof saved.search === "string" ? saved.search : "";
      this.sortKey = ["name", "birth_date", "usaswimming_id"].includes(saved.sortKey) ? saved.sortKey : "name";
      this.sortDirection = ["asc", "desc"].includes(saved.sortDirection) ? saved.sortDirection : "asc";
      const availableAgeGroups = new Set(this.ageGroups);
      this.ageGroupsSelected = Array.isArray(saved.ageGroupsSelected)
        ? saved.ageGroupsSelected.filter((group) => availableAgeGroups.has(group))
        : [];
      this.saveFilters();
      for (const key of ["gender", "search", "ageGroupsSelected", "sortKey", "sortDirection"]) {
        this.$watch(key, () => this.saveFilters());
      }
      const editSwimmerId = new URLSearchParams(window.location.search).get("edit_swimmer_id");
      const editSwimmer = this.swimmers.find(
        (row) => String(row.swimmer_id) === String(editSwimmerId || ""),
      );
      if (editSwimmer) this.$nextTick(() => this.openEdit(editSwimmer));
    },

    filterStorageKey() {
      return `swimresults.rosterFilters:${window.SwimContext?.clubPrefix || "default"}`;
    },

    savedFilters() {
      try {
        const saved = JSON.parse(window.localStorage.getItem(this.filterStorageKey()) || "{}");
        return saved && typeof saved === "object" ? saved : {};
      } catch (_error) {
        return {};
      }
    },

    saveFilters(overrides = {}) {
      try {
        window.localStorage.setItem(this.filterStorageKey(), JSON.stringify({
          gender: this.gender,
          search: this.search,
          ageGroupsSelected: this.ageGroupsSelected,
          sortKey: this.sortKey,
          sortDirection: this.sortDirection,
          ...overrides,
        }));
      } catch (_error) {
        return;
      }
    },

    rememberRosterSeason(event) {
      const select = event.currentTarget;
      if (!(select instanceof HTMLSelectElement)) return;
      select.form?.requestSubmit();
    },

    get filteredSwimmers() {
      const filtered = this.swimmers.filter((swimmer) => {
        const groups = Array.isArray(swimmer.current_groups) && swimmer.current_groups.length
          ? swimmer.current_groups
          : [swimmer.age_group];
        return SwimLib.matchesSearch(this.search, [swimmer.name, swimmer.usaswimming_id])
          && (!this.gender || swimmer.gender === this.gender)
          && (!this.ageGroupsSelected.length || this.ageGroupsSelected.some((group) => groups.includes(group)));
      });
      return SwimLib.sortRows(
        filtered,
        this.sortDirection,
        (swimmer) => this.swimmerSortValue(swimmer, this.sortKey),
        (swimmer) => swimmer.name || "",
      );
    },

    swimmerSortValue(swimmer, key) {
      return key === "name"
        ? SwimLib.personNameSortKey(swimmer.name).join("\u001f")
        : String(swimmer[key] || "");
    },

    toggleSort(key) {
      const next = SwimLib.nextTableSort(this.sortKey, this.sortDirection, key);
      this.sortKey = next.key;
      this.sortDirection = next.direction;
    },

    sortAria(key) {
      return SwimLib.tableSortAria(this.sortKey, this.sortDirection, key);
    },

    sortIndicator(key) {
      return SwimLib.tableSortIndicator(this.sortKey, this.sortDirection, key);
    },

    get selectedCount() {
      return this.selectedIds.length;
    },

    get filteredSwimmerIds() {
      return this.filteredSwimmers.map((swimmer) => Number(swimmer.swimmer_id));
    },

    get allFilteredSelected() {
      return this.filteredSwimmerIds.length > 0
        && this.filteredSwimmerIds.every((swimmerId) => this.selectedIds.includes(swimmerId));
    },

    get someFilteredSelected() {
      return !this.allFilteredSelected
        && this.filteredSwimmerIds.some((swimmerId) => this.selectedIds.includes(swimmerId));
    },

    get editAction() {
      return this.editForm.swimmer_id ? SwimLib.clubUrl(`/roster/swimmers/${this.editForm.swimmer_id}`) : "";
    },

    get removeAction() {
      return this.selectedSwimmer ? SwimLib.clubUrl(`/roster/swimmers/${this.selectedSwimmer.swimmer_id}/remove`) : "";
    },

    setGender(value) {
      this.gender = value;
    },

    isSelected(swimmerId) {
      return this.selectedIds.includes(Number(swimmerId));
    },

    toggleSelection(swimmerId, checked) {
      const id = Number(swimmerId);
      if (checked && !this.selectedIds.includes(id)) {
        this.selectedIds.push(id);
      } else if (!checked) {
        this.selectedIds = this.selectedIds.filter((value) => value !== id);
      }
    },

    toggleFilteredSelection() {
      const filteredIds = this.filteredSwimmerIds;
      if (this.allFilteredSelected) {
        this.selectedIds = this.selectedIds.filter((value) => !filteredIds.includes(value));
        return;
      }
      this.selectedIds = [...new Set([...this.selectedIds, ...filteredIds])];
    },

    openBulkRemove() {
      if (this.selectedCount) this.$refs.bulkRemoveDialog?.showModal();
    },

    closeBulkRemove() {
      this.$refs.bulkRemoveDialog?.close();
    },

    formatBirthDate(value) {
      const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
      return match ? `${match[2]}/${match[3]}/${match[1]}` : "—";
    },

    resultsUrl(swimmerId) {
      return SwimLib.clubUrl(`/team-results/swimmers?swimmer_id=${encodeURIComponent(swimmerId)}`);
    },

    profileUrl(swimmerId) {
      const base = this.$root.dataset.rosterUrl || SwimLib.clubUrl("/roster");
      const url = new URL(base, window.location.origin);
      return `${url.pathname}${url.search}`;
    },

    activateProfileLink(event, swimmer) {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      this.openProfile(swimmer);
    },

    meta(swimmer) {
      const gender = swimmer.gender === "F" ? "Female" : swimmer.gender === "M" ? "Male" : "Gender not set";
      const groups = Array.isArray(swimmer.current_groups) ? swimmer.current_groups : [];
      const groupLabel = groups.join(", ") || swimmer.age_group || "—";
      const parts = [gender, `Age group ${groupLabel}`];
      if (swimmer.birth_date) parts.push(`Born ${swimmer.birth_date}`);
      if (swimmer.usaswimming_id) parts.push(swimmer.usaswimming_id);
      return parts.filter(Boolean).join(" · ");
    },

    startEdit(swimmer) {
      this.editForm = {
        swimmer_id: swimmer.swimmer_id,
        name: swimmer.name || "",
        first_name: swimmer.first_name || "",
        last_name: swimmer.last_name || "",
        preferred_name: swimmer.preferred_name || "",
        gender: swimmer.gender || "",
        birth_date: swimmer.birth_date || "",
        usaswimming_id: swimmer.usaswimming_id || "",
      };
      this.$nextTick(() => this.$refs.editDialog?.showModal());
    },

    closeEdit() {
      this.$refs.editDialog?.close();
      this.editForm = {};
    },

    openProfile(swimmer) {
      this.stopAgeRefresh();
      this.selectedSwimmer = swimmer;
      this.ageDisplayDay = swimmer.age_day || "";
      this.ageVisibilityListener = () => {
        clearTimeout(this.ageTimer);
        if (document.hidden) this.ageController?.abort();
        else {
          this.ageController?.abort();
          this.ageController = null;
          this.refreshCurrentAges();
        }
      };
      document.addEventListener("visibilitychange", this.ageVisibilityListener);
      this.$nextTick(() => {
        this.$refs.profileDialog?.showModal();
        this.refreshCurrentAges();
      });
    },

    profileClosed() {
      this.stopAgeRefresh();
      this.selectedSwimmer = null;
    },

    stopAgeRefresh() {
      clearTimeout(this.ageTimer);
      this.ageTimer = null;
      this.ageController?.abort();
      this.ageController = null;
      if (this.ageVisibilityListener) document.removeEventListener("visibilitychange", this.ageVisibilityListener);
      this.ageVisibilityListener = null;
    },

    destroy() {
      this.stopAgeRefresh();
    },

    scheduleAgeRefresh(delay = null) {
      clearTimeout(this.ageTimer);
      if (!this.$refs.profileDialog?.open || document.hidden) return;
      const day = new Date(Date.now() - 5 * 3600000).toISOString().slice(0, 10);
      const boundary = Date.parse(`${day}T05:00:00Z`) + 86400000;
      this.ageTimer = setTimeout(() => this.refreshCurrentAges(), delay ?? Math.max(1, boundary - Date.now()));
    },

    async refreshCurrentAges() {
      if (!this.$refs.profileDialog?.open || document.hidden || this.ageController) return;
      const day = new Date(Date.now() - 5 * 3600000).toISOString().slice(0, 10);
      const due = this.selectedSwimmer?.next_age_refresh_on;
      if (this.ageDisplayDay === day && (!due || due > day || this.selectedSwimmer?.age_fresh)) {
        this.scheduleAgeRefresh();
        return;
      }
      const controller = new AbortController();
      this.ageController = controller;
      try {
        const rosterUrl = new URL(this.$root.dataset.rosterUrl, window.location.origin);
        const url = new URL(SwimLib.clubUrl("/api/v1/athletes/ages"), window.location.origin);
        url.searchParams.set("roster_key", rosterUrl.searchParams.get("roster_key") || "");
        const response = await fetch(url, { signal: controller.signal, cache: "no-store" });
        if (!response.ok) throw new Error("Age refresh failed");
        const envelope = await response.json();
        if (controller.signal.aborted || this.ageController !== controller) return;
        const data = envelope.data;
        const ages = new Map(data.swimmers.map((row) => [Number(row.swimmer_id), row]));
        for (const swimmer of this.swimmers) {
          const row = ages.get(Number(swimmer.swimmer_id));
          if (row) {
            for (const key of ["swimmer_age", "age_source", "age_calculated_on", "age_fresh"]) {
              if (swimmer[key] !== row[key]) swimmer[key] = row[key];
            }
          }
        }
        this.swimmers = this.swimmers.filter((swimmer) => ages.has(Number(swimmer.swimmer_id)));
        if (!ages.has(Number(this.selectedSwimmer?.swimmer_id))) {
          this.$refs.profileDialog?.close();
          return;
        }
        if (data.age_fresh) this.ageDisplayDay = data.age_day;
        this.scheduleAgeRefresh(data.age_fresh ? null : 15000);
      } catch (error) {
        if (error.name !== "AbortError") this.scheduleAgeRefresh(15000);
      } finally {
        if (this.ageController === controller) this.ageController = null;
      }
    },

    openActions(swimmer) {
      this.selectedSwimmer = swimmer;
      this.$nextTick(() => this.$refs.actionDialog?.showModal());
    },
  }));
});

SwimLib.registerComponents(() => {
  Alpine.data("athleteTransfer", () => ({
    swimmers: [], rosters: [], sourceId: "", destinationId: "", swimmerId: "", rosterId: "", search: "",
    init() {
      const data = JSON.parse(this.$root.querySelector(".transfer-data").textContent);
      this.swimmers = data.swimmers; this.rosters = data.rosters;
      this.sourceId = data.values.source_club_id || this.$root.querySelector('[name="source_club_id"]').value;
      this.destinationId = data.values.destination_club_id || this.$root.querySelector('[name="destination_club_id"]').value;
      this.swimmerId = data.values.swimmer_id || ""; this.rosterId = data.values.roster_id || "";
      this.$watch("sourceId", () => { this.swimmerId = ""; this.search = ""; });
      this.$watch("destinationId", () => { this.rosterId = ""; });
    },
    get filteredSwimmers() { return this.swimmers.filter(s => String(s.club_id) === this.sourceId && s.name.toLocaleLowerCase().includes(this.search.trim().toLocaleLowerCase())); },
    get destinationRosters() { return this.rosters.filter(r => String(r.club_id) === this.destinationId); },
  }));
});
