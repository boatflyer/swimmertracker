document.addEventListener("alpine:init", () => {
  Alpine.data("rosterPage", () => ({
    swimmers: [],
    seasonLabel: "",
    courseLabel: "",
    search: "",
    gender: "",
    ageGroupsSelected: [],
    page: 1,
    perPage: 10,
    selectedIds: [],
    editForm: {},
    selectedSwimmer: null,

    init() {
      const node = document.getElementById("roster-page-data");
      try {
        const parsed = JSON.parse(node?.textContent || "{}");
        this.swimmers = Array.isArray(parsed) ? parsed : (Array.isArray(parsed.swimmers) ? parsed.swimmers : []);
        this.seasonLabel = Array.isArray(parsed) ? "" : String(parsed.season_label || "");
        this.courseLabel = Array.isArray(parsed) ? "" : String(parsed.course_label || "");
      } catch (error) {
        this.swimmers = [];
      }
      this.$watch("search", () => this.filtersChanged());
      this.$watch("gender", () => this.filtersChanged());
      this.$watch("ageGroupsSelected", () => this.filtersChanged());
      this.$watch("perPage", () => this.filtersChanged());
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

    get filteredSwimmers() {
      const query = this.search.trim().toLocaleLowerCase();
      return this.swimmers.filter((swimmer) => {
        const identity = `${swimmer.name || ""} ${swimmer.usaswimming_id || ""}`.toLocaleLowerCase();
        const groups = Array.isArray(swimmer.current_groups) && swimmer.current_groups.length
          ? swimmer.current_groups
          : [swimmer.age_group];
        return (!query || identity.includes(query))
          && (!this.gender || swimmer.gender === this.gender)
          && (!this.ageGroupsSelected.length || this.ageGroupsSelected.some((group) => groups.includes(group)));
      });
    },

    get totalPages() {
      return Math.max(1, Math.ceil(this.filteredSwimmers.length / this.perPage));
    },

    get paginatedSwimmers() {
      const start = (this.page - 1) * this.perPage;
      return this.filteredSwimmers.slice(start, start + this.perPage);
    },

    get visiblePages() {
      const count = Math.min(7, this.totalPages);
      const start = Math.max(1, Math.min(this.page - 3, this.totalPages - count + 1));
      return Array.from({ length: count }, (_, index) => start + index);
    },

    get showingText() {
      const total = this.filteredSwimmers.length;
      if (!total) return "Showing 0 swimmers";
      const start = (this.page - 1) * this.perPage + 1;
      const end = Math.min(this.page * this.perPage, total);
      return `Showing ${start} to ${end} of ${total} swimmers`;
    },

    get selectedCount() {
      return this.selectedIds.length;
    },

    get pageSwimmerIds() {
      return this.paginatedSwimmers.map((swimmer) => Number(swimmer.swimmer_id));
    },

    get allPageSelected() {
      return this.pageSwimmerIds.length > 0
        && this.pageSwimmerIds.every((swimmerId) => this.selectedIds.includes(swimmerId));
    },

    get somePageSelected() {
      return !this.allPageSelected
        && this.pageSwimmerIds.some((swimmerId) => this.selectedIds.includes(swimmerId));
    },

    get editAction() {
      return this.editForm.swimmer_id ? SwimLib.clubUrl(`/roster/swimmers/${this.editForm.swimmer_id}`) : "";
    },

    get archiveAction() {
      return this.selectedSwimmer ? SwimLib.clubUrl(`/roster/swimmers/${this.selectedSwimmer.swimmer_id}/archive`) : "";
    },

    filtersChanged() {
      this.page = 1;
    },

    setGender(value) {
      this.gender = value;
    },

    setPage(value) {
      const nextPage = Number(value);
      this.page = Math.min(this.totalPages, Math.max(1, Number.isFinite(nextPage) ? nextPage : 1));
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

    togglePageSelection() {
      const pageIds = this.pageSwimmerIds;
      if (this.allPageSelected) {
        this.selectedIds = this.selectedIds.filter((value) => !pageIds.includes(value));
        return;
      }
      this.selectedIds = [...new Set([...this.selectedIds, ...pageIds])];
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
