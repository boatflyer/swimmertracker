document.addEventListener("alpine:init", () => {
  Alpine.data("shareLinksPage", () => ({
    searchText: "",
    scopeFilter: "all",
    statusFilter: "active",
    createScope: "results_page",
    allowedGender: "",
    allowedAgeGroup: "",

    init() {
      this.allowedGender = this.$root.dataset.defaultGender || "";
      this.allowedAgeGroup = this.$root.dataset.defaultAgeGroup || "";
    },

    get scopeDescription() {
      if (this.createScope === "spreadsheet_group") {
        return "Share one season, gender, and age-group sheet.";
      }
      if (this.createScope === "spreadsheet_all") {
        return "Share the group-sheet workspace and let the family choose any available group.";
      }
      return "Share the swimmer-results view. Optional filters can limit it to one gender or age group.";
    },

    matches(searchLabel, scopeKey, statusKey) {
      const needle = this.searchText.trim().toLocaleLowerCase();
      return (this.scopeFilter === "all" || this.scopeFilter === scopeKey)
        && (this.statusFilter === "all" || this.statusFilter === statusKey)
        && (!needle || searchLabel.includes(needle));
    },
  }));

  Alpine.data("contextShare", () => ({
    isOpen: false,
    creating: false,
    error: "",
    label: "",
    expiresOption: "7d",
    scopeLabel: "Results Page",
    scopeDescription: "Shares the full swimmer roster.",
    shareScope: "results_page",
    allowedSeasonId: "",
    allowedGender: "",
    allowedAgeGroup: "",
    createdLinkUrl: "",
    modalStyle: "",
    trigger: null,

    openModal(event) {
      this.resolveContext();
      this.trigger = event?.currentTarget || null;
      this.updateModalPosition(event?.currentTarget || null);
      this.error = "";
      this.createdLinkUrl = "";
      this.isOpen = true;
      this.$nextTick(() => this.$refs.closeButton?.focus());
    },

    closeModal() {
      this.isOpen = false;
      this.$nextTick(() => this.trigger?.focus());
    },

    updateModalPosition(anchor) {
      if (!anchor || typeof anchor.getBoundingClientRect !== "function") {
        this.modalStyle = "top: 56px; left: 16px;";
        return;
      }
      const rect = anchor.getBoundingClientRect();
      const modalWidth = Math.min(384, window.innerWidth - 24);
      const left = Math.max(12, Math.min(rect.left, window.innerWidth - modalWidth - 12));
      const top = Math.max(12, Math.min(rect.bottom + 8, window.innerHeight - 80));
      this.modalStyle = `top: ${top}px; left: ${left}px;`;
    },

    resolveContext() {
      const path = window.location.pathname || "/";
      const clubPrefix = window.SwimContext?.clubPrefix || "";
      const routePath = clubPrefix && path.startsWith(clubPrefix)
        ? path.slice(clubPrefix.length) || "/"
        : path;
      const sheetContext = window.SwimShareContext || {};
      if (routePath.startsWith("/spreadsheet") || routePath.startsWith("/team-results/group-sheet")) {
        if (sheetContext.hasFilters && sheetContext.seasonId && sheetContext.gender && sheetContext.ageGroup) {
          const genderLabel = sheetContext.gender === "M" ? "Boys" : "Girls";
          const courseLabel = { Y: "SCY", S: "SCM", L: "LCM" }[sheetContext.course] || "Course";
          this.shareScope = "spreadsheet_group";
          this.scopeLabel = `Group Times · ${sheetContext.ageGroup} ${genderLabel} ${courseLabel} ${sheetContext.seasonLabel || ""}`.trim();
          this.scopeDescription = "Shares only this season, gender, age group, and course.";
          this.allowedSeasonId = String(sheetContext.seasonId || "");
          this.allowedGender = String(sheetContext.gender || "");
          this.allowedAgeGroup = String(sheetContext.ageGroup || "");
        } else {
          this.shareScope = "spreadsheet_all";
          this.scopeLabel = "Group Times · all available groups";
          this.scopeDescription = "Lets the family choose among all available Group Times filters.";
          this.allowedSeasonId = "";
          this.allowedGender = "";
          this.allowedAgeGroup = "";
        }
        return;
      }

      if (sheetContext.page === "results") {
        this.shareScope = "results_page";
        this.scopeLabel = sheetContext.scopeLabel || "Results Page";
        this.scopeDescription = sheetContext.scopeDescription || "Shares the filtered swimmer roster.";
        this.allowedSeasonId = "";
        this.allowedGender = String(sheetContext.gender || "");
        this.allowedAgeGroup = String(sheetContext.ageGroup || "");
        return;
      }

      this.shareScope = "results_page";
      this.scopeLabel = "Results Page";
      this.scopeDescription = "Shares the full swimmer roster.";
      this.allowedSeasonId = "";
      this.allowedGender = "";
      this.allowedAgeGroup = "";
    },

    async createLink() {
      this.creating = true;
      this.error = "";
      const csrfToken = window.SwimContext?.csrfToken || "";
      const params = new URLSearchParams({
        label: this.label,
        expires_option: this.expiresOption,
        share_scope: this.shareScope,
      });

      if (this.shareScope === "spreadsheet_group" || this.shareScope === "results_page") {
        params.set("allowed_season_id", this.allowedSeasonId);
        params.set("allowed_gender", this.allowedGender);
        params.set("allowed_age_group", this.allowedAgeGroup);
      }

      try {
        const response = await fetch(SwimLib.clubUrl("/api/v1/access/family-links"), {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrfToken,
            "Idempotency-Key": crypto.randomUUID(),
          },
          body: JSON.stringify(Object.fromEntries(params)),
        });
        const payload = await response.json();
        if (!response.ok) {
          this.error = payload?.error?.message || `Failed to create link (${response.status})`;
          return;
        }
        this.createdLinkUrl = payload.data.created_link_url || "";
      } catch (error) {
        this.error = `Failed to create link: ${error.message}`;
      } finally {
        this.creating = false;
      }
    },

    async copyLink() {
      if (!this.createdLinkUrl) {
        return;
      }
      try {
        await navigator.clipboard.writeText(this.createdLinkUrl);
      } catch (error) {
        this.error = "Unable to copy link. You can still copy it manually.";
      }
    },
  }));
});
