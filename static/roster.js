document.addEventListener("alpine:init", () => {
  Alpine.data("rosterPage", () => ({
    swimmers: [],
    seasonLabel: "",
    search: "",
    gender: "",
    ageGroupsSelected: [],
    selectedIds: [],
    editForm: {},
    selectedSwimmer: null,
    sortKey: "name",
    sortDirection: "asc",

    init() {
      const node = document.getElementById("roster-page-data");
      try {
        const parsed = JSON.parse(node?.textContent || "{}");
        this.swimmers = Array.isArray(parsed) ? parsed : (Array.isArray(parsed.swimmers) ? parsed.swimmers : []);
        this.seasonLabel = Array.isArray(parsed) ? "" : String(parsed.season_label || "");
      } catch (error) {
        this.swimmers = [];
      }
      const saved = this.savedFilters();
      const seasonSelect = this.$root.querySelector('select[name="roster_key"]');
      const currentRosterKey = seasonSelect instanceof HTMLSelectElement ? seasonSelect.value : "";
      const availableRosterKeys = seasonSelect instanceof HTMLSelectElement
        ? new Set([...seasonSelect.options].map((option) => option.value))
        : new Set();
      const url = new URL(window.location.href);
      if (!url.searchParams.has("roster_key") && saved.rosterKey && saved.rosterKey !== currentRosterKey && availableRosterKeys.has(saved.rosterKey)) {
        url.searchParams.set("roster_key", saved.rosterKey);
        window.location.replace(`${url.pathname}${url.search}`);
        return;
      }
      this.gender = ["", "M", "F"].includes(saved.gender) ? saved.gender : "";
      this.search = typeof saved.search === "string" ? saved.search : "";
      this.sortKey = ["name", "birth_date", "usaswimming_id"].includes(saved.sortKey) ? saved.sortKey : "name";
      this.sortDirection = ["asc", "desc"].includes(saved.sortDirection) ? saved.sortDirection : "asc";
      const availableAgeGroups = new Set(this.ageGroups);
      this.ageGroupsSelected = Array.isArray(saved.ageGroupsSelected)
        ? saved.ageGroupsSelected.filter((group) => availableAgeGroups.has(group))
        : [];
      this.saveFilters({ rosterKey: currentRosterKey });
      for (const key of ["gender", "search", "ageGroupsSelected", "sortKey", "sortDirection"]) {
        this.$watch(key, () => this.saveFilters());
      }
      const swimmerId = new URLSearchParams(window.location.search).get("swimmer_id");
      const swimmer = this.swimmers.find((row) => String(row.swimmer_id) === String(swimmerId || ""));
      if (swimmer) this.$nextTick(() => this.openProfile(swimmer, false));
    },

    get ageGroups() {
      const order = ["9 & under", "10", "11", "12", "13", "14", "15-16", "17-18", "Unknown age"];
      const found = new Set(
        this.swimmers.flatMap((swimmer) => (
          Array.isArray(swimmer.current_groups) && swimmer.current_groups.length
            ? swimmer.current_groups
            : [swimmer.age_group]
        )),
      );
      return order.filter((group) => found.has(group));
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
      const seasonSelect = this.$root.querySelector('select[name="roster_key"]');
      const rosterKey = seasonSelect instanceof HTMLSelectElement ? seasonSelect.value : "";
      try {
        window.localStorage.setItem(this.filterStorageKey(), JSON.stringify({
          rosterKey,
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
      this.saveFilters({ rosterKey: select.value });
      select.form?.requestSubmit();
    },

    get filteredSwimmers() {
      const query = this.search.trim().toLocaleLowerCase();
      const filtered = this.swimmers.filter((swimmer) => {
        const identity = `${swimmer.name || ""} ${swimmer.usaswimming_id || ""}`.toLocaleLowerCase();
        const groups = Array.isArray(swimmer.current_groups) && swimmer.current_groups.length
          ? swimmer.current_groups
          : [swimmer.age_group];
        return (!query || identity.includes(query))
          && (!this.gender || swimmer.gender === this.gender)
          && (!this.ageGroupsSelected.length || this.ageGroupsSelected.some((group) => groups.includes(group)));
      });
      return filtered.sort((left, right) => this.compareSwimmers(left, right));
    },

    isIncomplete(swimmer) {
      return swimmer.identity_status !== "Complete";
    },

    compareSwimmers(left, right) {
      const incompleteDifference = Number(this.isIncomplete(right)) - Number(this.isIncomplete(left));
      if (incompleteDifference) return incompleteDifference;
      const direction = this.sortDirection === "desc" ? -1 : 1;
      const leftValue = String(left[this.sortKey] || "");
      const rightValue = String(right[this.sortKey] || "");
      const primary = leftValue.localeCompare(rightValue, undefined, { numeric: true, sensitivity: "base" });
      if (primary) return primary * direction;
      return String(left.name || "").localeCompare(String(right.name || ""), undefined, { sensitivity: "base" });
    },

    toggleSort(key) {
      if (this.sortKey === key) {
        this.sortDirection = this.sortDirection === "asc" ? "desc" : "asc";
      } else {
        this.sortKey = key;
        this.sortDirection = "asc";
      }
    },

    sortAria(key) {
      if (this.sortKey !== key) return "none";
      return this.sortDirection === "asc" ? "ascending" : "descending";
    },

    sortIndicator(key) {
      if (this.sortKey !== key) return "";
      return this.sortDirection === "asc" ? "↑" : "↓";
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

    get archiveAction() {
      return this.selectedSwimmer ? SwimLib.clubUrl(`/roster/swimmers/${this.selectedSwimmer.swimmer_id}/archive`) : "";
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

    openBulkArchive() {
      if (this.selectedCount) this.$refs.bulkArchiveDialog?.showModal();
    },

    closeBulkArchive() {
      this.$refs.bulkArchiveDialog?.close();
    },

    formatBirthDate(value) {
      const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
      return match ? `${match[2]}/${match[3]}/${match[1]}` : "—";
    },

    resultsUrl(swimmerId) {
      return SwimLib.clubUrl(`/team-results/swimmers?swimmer_id=${encodeURIComponent(swimmerId)}`);
    },

    profileUrl(swimmerId) {
      const url = new URL(window.location.href);
      url.searchParams.set("swimmer_id", swimmerId);
      return `${url.pathname}${url.search}`;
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

    openProfile(swimmer, updateHistory = true) {
      this.selectedSwimmer = swimmer;
      if (updateHistory) window.history.pushState({}, "", this.profileUrl(swimmer.swimmer_id));
      this.$nextTick(() => this.$refs.profileDialog?.showModal());
    },

    profileClosed() {
      if (!this.selectedSwimmer) return;
      const url = new URL(window.location.href);
      url.searchParams.delete("swimmer_id");
      window.history.replaceState({}, "", `${url.pathname}${url.search}`);
      this.selectedSwimmer = null;
    },

    openActions(swimmer) {
      this.selectedSwimmer = swimmer;
      this.$nextTick(() => this.$refs.actionDialog?.showModal());
    },
  }));
});
