document.addEventListener("alpine:init", () => {
  Alpine.data("contextShare", () => ({
    isOpen: false,
    creating: false,
    error: "",
    label: "",
    maxUses: "",
    expiresOption: "7d",
    scopeLabel: "Results Page",
    shareScope: "results_page",
    allowedSeasonId: "",
    allowedGender: "",
    allowedAgeGroup: "",
    createdLinkUrl: "",

    openModal() {
      this.resolveContext();
      this.error = "";
      this.createdLinkUrl = "";
      this.isOpen = true;
    },

    closeModal() {
      this.isOpen = false;
    },

    resolveContext() {
      const path = window.location.pathname || "/";
      const sheetContext = window.SwimShareContext || {};
      if (path.startsWith("/spreadsheet")) {
        if (sheetContext.hasFilters && sheetContext.seasonId && sheetContext.gender && sheetContext.ageGroup) {
          const genderLabel = sheetContext.gender === "M" ? "Boys" : "Girls";
          this.shareScope = "spreadsheet_group";
          this.scopeLabel = `Spreadsheet · ${sheetContext.ageGroup} ${genderLabel} ${sheetContext.seasonLabel || ""}`.trim();
          this.allowedSeasonId = String(sheetContext.seasonId || "");
          this.allowedGender = String(sheetContext.gender || "");
          this.allowedAgeGroup = String(sheetContext.ageGroup || "");
        } else {
          this.shareScope = "spreadsheet_all";
          this.scopeLabel = "Spreadsheet App";
          this.allowedSeasonId = "";
          this.allowedGender = "";
          this.allowedAgeGroup = "";
        }
        return;
      }

      this.shareScope = "results_page";
      this.scopeLabel = "Results Page";
      this.allowedSeasonId = "";
      this.allowedGender = "";
      this.allowedAgeGroup = "";
    },

    async createLink() {
      this.creating = true;
      this.error = "";
      const csrfToken = window.SwimContext?.csrfToken || "";
      const params = new URLSearchParams({
        csrf_token: csrfToken,
        label: this.label,
        expires_option: this.expiresOption,
        max_uses: this.maxUses,
        share_scope: this.shareScope,
      });

      if (this.shareScope === "spreadsheet_group") {
        params.set("allowed_season_id", this.allowedSeasonId);
        params.set("allowed_gender", this.allowedGender);
        params.set("allowed_age_group", this.allowedAgeGroup);
      }

      try {
        const response = await fetch("/api/share-links", {
          method: "POST",
          headers: {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-CSRF-Token": csrfToken,
          },
          body: params.toString(),
        });
        const payload = await response.json();
        if (!response.ok) {
          this.error = payload?.error || `Failed to create link (${response.status})`;
          return;
        }
        this.createdLinkUrl = payload.created_link_url || "";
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