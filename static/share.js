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
        return "Share one year, gender, and age group across Short and Long Course.";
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
    creating: false,
    error: "",
    label: "",
    expiresOption: "never",
    scopeLabel: "Results Page",
    scopeDescription: "Shares the full swimmer roster.",
    shareScope: "results_page",
    allowedSeasonId: "",
    allowedGender: "",
    allowedAgeGroup: "",
    createdLinkUrl: "",
    blockedReason: "",

    openModal(event) {
      this.resolveContext();
      this.error = "";
      this.createdLinkUrl = "";
      this.$refs.dialog.showModal();
    },

    closeModal() {
      if (this.$refs.dialog?.open) this.$refs.dialog.close();
    },

    destroy() {
      this.closeModal();
    },

    resolveContext() {
      const path = window.location.pathname || "/";
      const clubPrefix = window.SwimContext?.clubPrefix || "";
      const routePath = clubPrefix && path.startsWith(clubPrefix)
        ? path.slice(clubPrefix.length) || "/"
        : path;
      const sheetContext = window.SwimShareContext || {};
      this.blockedReason = (sheetContext.ageGroups || []).length > 1
        ? "Quick Share supports one age group. Choose one group, or explicitly choose access in Family Access."
        : "";
      if (routePath.startsWith("/spreadsheet") || routePath.startsWith("/team-results/group-sheet")) {
        if (sheetContext.hasFilters && sheetContext.seasonId && sheetContext.gender && sheetContext.ageGroup) {
          const genderLabel = sheetContext.gender === "M" ? "Boys" : "Girls";
          this.shareScope = "spreadsheet_group";
          this.scopeLabel = `Group Times · ${sheetContext.ageGroup} ${genderLabel} ${String(sheetContext.seasonLabel || "").replace(/ (Short|Long) Course$/, "")}`.trim();
          this.scopeDescription = "Shares this year, gender and age group across Short and Long Course. The recipient can choose either course season.";
          this.allowedSeasonId = String(sheetContext.seasonId || "");
          this.allowedGender = String(sheetContext.gender || "");
          this.allowedAgeGroup = String(sheetContext.ageGroup || "");
        } else {
          this.blockedReason ||= "Choose a gender and one age group first, or explicitly create all-group access in Family Access.";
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
      if (this.blockedReason) return;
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
