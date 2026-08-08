document.addEventListener("alpine:init", () => {
  Alpine.data("rosterPage", () => ({
    swimmers: [],
    search: "",
    gender: "",
    ageGroupsSelected: [],
    status: "",
    editForm: {},
    selectedSwimmer: null,

    init() {
      const node = document.getElementById("roster-page-data");
      try {
        const parsed = JSON.parse(node?.textContent || "[]");
        this.swimmers = Array.isArray(parsed) ? parsed : [];
      } catch (error) {
        this.swimmers = [];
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

    get filteredSwimmers() {
      const query = this.search.trim().toLocaleLowerCase();
      return this.swimmers.filter((swimmer) => {
        const identity = `${swimmer.name || ""} ${swimmer.usaswimming_id || ""}`.toLocaleLowerCase();
        const groups = Array.isArray(swimmer.current_groups) && swimmer.current_groups.length
          ? swimmer.current_groups
          : [swimmer.age_group];
        return (!query || identity.includes(query))
          && (!this.gender || swimmer.gender === this.gender)
          && (!this.ageGroupsSelected.length || this.ageGroupsSelected.some((group) => groups.includes(group)))
          && (!this.status || swimmer.identity_status === this.status);
      });
    },

    get editAction() {
      return this.editForm.swimmer_id ? SwimLib.clubUrl(`/roster/swimmers/${this.editForm.swimmer_id}`) : "";
    },

    get deleteAction() {
      return this.selectedSwimmer ? SwimLib.clubUrl(`/roster/swimmers/${this.selectedSwimmer.swimmer_id}/delete`) : "";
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
      const parts = [gender, groups.join(", ") || swimmer.age_group];
      if (swimmer.group_basis_date) parts.push(`Age at ${SwimLib.formatDate(swimmer.group_basis_date)}`);
      else if (swimmer.group_basis_kind === "imported_age") parts.push("Imported age");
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
