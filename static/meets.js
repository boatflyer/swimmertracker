document.addEventListener("alpine:init", () => {
  Alpine.data("meetRoster", () => ({
    swimmers: [],
    selectedIds: [],
    search: "",
    gender: "",
    ageGroup: "",

    init() {
      const data = document.getElementById("meet-roster-swimmers");
      if (!data) return;
      try {
        const parsed = JSON.parse(data.textContent || "[]");
        this.swimmers = Array.isArray(parsed) ? parsed : [];
      } catch {
        this.swimmers = [];
      }
    },

    get ageGroups() {
      return [...new Set(this.swimmers.map((swimmer) => swimmer.age_group).filter(Boolean))]
        .sort((left, right) => left.localeCompare(right, undefined, { numeric: true }));
    },

    get filteredSwimmers() {
      const query = this.search.trim().toLocaleLowerCase();
      return this.swimmers.filter((swimmer) => (
        (!query || swimmer.name.toLocaleLowerCase().includes(query))
        && (!this.gender || swimmer.gender === this.gender)
        && (!this.ageGroup || swimmer.age_group === this.ageGroup)
      ));
    },

    get allVisibleSelected() {
      return Boolean(this.filteredSwimmers.length)
        && this.filteredSwimmers.every((swimmer) => this.selectedIds.includes(swimmer.swimmer_id));
    },

    toggleAllVisible() {
      const visibleIds = this.filteredSwimmers.map((swimmer) => swimmer.swimmer_id);
      if (this.allVisibleSelected) {
        this.selectedIds = this.selectedIds.filter((id) => !visibleIds.includes(id));
        return;
      }
      this.selectedIds = [...new Set([...this.selectedIds, ...visibleIds])];
    },

    genderLabel(value) {
      if (value === "F") return "Female";
      if (value === "M") return "Male";
      return "Gender not set";
    },
  }));
});
