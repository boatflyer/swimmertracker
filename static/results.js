document.addEventListener("alpine:init", () => {
  Alpine.data("resultsApp", () => ({
    swimmers: [],
    swimmersLoading: true,
    selectedId: null,

    search: "",
    gender: "",
    ageGroup: "",

    detail: null,
    detailLoading: false,
    detailError: null,

    eventSearch: "",
    courseFilter: "",
    seasonFilter: "",
    pbOnly: false,

    detailActive: false,
    pendingDetailRequestId: 0,

    async init() {
      try {
        const standards = await SwimLib.fetchJson("/api/national-standards");
        SwimLib.loadStandards(standards.standards);
      } catch (error) {
        console.error(error);
      }
      await this.loadSwimmers();
    },

    swimmerQuery() {
      const params = new URLSearchParams({
        search: this.search.trim(),
        gender: this.gender,
        age_group: this.ageGroup,
      });
      return `/api/swimmers?${params.toString()}`;
    },

    async loadSwimmers() {
      this.swimmersLoading = true;
      try {
        const data = await SwimLib.fetchJson(this.swimmerQuery());
        this.swimmers = data.swimmers || [];
        if (this.selectedId && !this.swimmers.some((swimmer) => swimmer.swimmer_id === this.selectedId)) {
          this.selectedId = null;
        }
        if (this.selectedId) {
          await this.loadDetail();
        } else {
          this.detail = null;
          this.detailError = null;
        }
      } catch (error) {
        this.swimmers = [];
        this.selectedId = null;
        this.detail = null;
        this.detailError = "Unable to load swimmers.";
        console.error(error);
      } finally {
        this.swimmersLoading = false;
      }
    },

    selectSwimmer(id) {
      this.selectedId = Number(id);
      this.detailActive = true;
      void this.loadDetail();
    },

    backToRoster() {
      this.detailActive = false;
    },

    detailQuery() {
      const params = new URLSearchParams({
        event_search: this.eventSearch.trim(),
        course: this.courseFilter,
        season_id: this.seasonFilter,
        pb_only: this.pbOnly ? "1" : "",
      });
      return `/api/swimmers/${this.selectedId}?${params.toString()}`;
    },

    async loadDetail() {
      if (!this.selectedId) {
        this.detail = null;
        this.detailError = null;
        return;
      }
      const requestId = ++this.pendingDetailRequestId;
      this.detailLoading = true;
      this.detailError = null;
      try {
        const payload = await SwimLib.fetchJson(this.detailQuery());
        if (requestId !== this.pendingDetailRequestId) {
          return;
        }
        this.detail = payload;
        const availableCourses = payload.available_courses || [];
        const availableSeasons = payload.available_seasons || [];
        if (this.courseFilter && !availableCourses.includes(this.courseFilter)) {
          this.courseFilter = "";
        }
        if (this.seasonFilter && !availableSeasons.map(String).includes(String(this.seasonFilter))) {
          this.seasonFilter = "";
        }
      } catch (error) {
        if (requestId !== this.pendingDetailRequestId) {
          return;
        }
        this.detail = null;
        this.detailError = `Failed to load swimmer detail: ${error.message}`;
        console.error(error);
      } finally {
        if (requestId === this.pendingDetailRequestId) {
          this.detailLoading = false;
        }
      }
    },

    get swimmer() {
      return this.detail?.swimmer || null;
    },

    get results() {
      return this.detail?.results || [];
    },

    get availableCourses() {
      return this.detail?.available_courses || [];
    },

    get availableSeasons() {
      return this.detail?.available_seasons || [];
    },

    swimmerMeta(swimmer) {
      const parts = [swimmer?.gender, swimmer?.age_group].filter(Boolean);
      if (swimmer?.last_synced_at) {
        parts.push(SwimLib.formatDateTime(swimmer.last_synced_at));
      }
      return parts.join(" • ");
    },

    classifyStandard(result) {
      return SwimLib.classifyStandard(result, this.swimmer || {});
    },

    standardBadges(result) {
      const national = this.classifyStandard(result);
      const badges = [{ label: national.label || "None", cssClass: national.cssClass }];
      if (result.regional_qualified && national.label !== "Regionals") {
        badges.push({ label: "Regionals", cssClass: "cutoff-regional" });
      }
      if (result.age_group_qualified && national.label !== "Age Groups") {
        badges.push({ label: "Age Groups", cssClass: "cutoff-age-group" });
      }
      return badges;
    },

    formatTime(result) {
      return SwimLib.formatTime(result);
    },

    formatDate(value) {
      return SwimLib.formatDate(value);
    },

    seasonLabel(value) {
      return SwimLib.seasonLabel(value);
    },
  }));
});
