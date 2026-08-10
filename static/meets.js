document.addEventListener("alpine:init", () => {
  Alpine.data("meetListPage", () => ({
    meets: [],
    today: "",
    defaultSeason: "",
    selectedSeason: "",
    selectedCourse: "",
    search: "",
    range: "all",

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
      if (document.querySelector(".meets-page .callout[role='alert']")) {
        this.$nextTick(() => this.$refs.createDialog?.showModal());
      }
    },

    get filteredMeets() {
      const query = this.search.trim().toLowerCase();
      return this.meets.filter((meet) => {
        const seasonMatches = !this.selectedSeason || String(meet.season_id ?? "") === this.selectedSeason;
        const normalizedCourse = String(meet.course || "").toUpperCase() === "M" ? "S" : String(meet.course || "").toUpperCase();
        const courseMatches = !this.selectedCourse
          || (this.selectedCourse === "undecided" ? !normalizedCourse : normalizedCourse === this.selectedCourse);
        const haystack = `${meet.name || ""} ${meet.venue || ""}`.toLowerCase();
        const searchMatches = !query || haystack.includes(query);
        const isPast = String(meet.end_date || meet.start_date || "") < this.today;
        const rangeMatches = this.range === "all" || (this.range === "past" ? isPast : !isPast);
        return seasonMatches && courseMatches && searchMatches && rangeMatches;
      });
    },

    isMeetVisible(meetId) {
      return this.filteredMeets.some((meet) => Number(meet.planned_meet_id) === Number(meetId));
    },

    clearFilters() {
      this.selectedSeason = "";
      this.selectedCourse = "";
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
