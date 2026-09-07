document.addEventListener("alpine:init", () => {
  Alpine.data("seasonSetupPage", () => ({
    seasonId: "",
    sourceRosterKey: "",
    courseType: "short",
    selectedMode: "upload",
    rosterSearch: "",
    rosterGender: "",
    rosterIdentity: "",
    additions: [],
    nextAdditionKey: 1,

    init() {
      this.seasonId = this.$root.dataset.seasonId || "";
      this.sourceRosterKey = this.$root.dataset.sourceRosterKey || "";
      this.courseType = this.$root.dataset.courseType || "short";
      this.selectedMode = this.$root.dataset.initialMode || "upload";
      this.additions = [this.newAddition()];
      if (this.$root.dataset.openRosterPreview === "1") {
        this.$nextTick(() => this.openRosterPreview());
      }
    },

    selectMode(mode) {
      this.selectedMode = mode;
    },

    openRosterPreview() {
      const dialog = this.$refs.rosterPreview;
      if (dialog instanceof HTMLDialogElement && !dialog.open) {
        dialog.showModal();
      }
    },

    previewClosed() {
      if (this.selectedMode !== "edit") {
        this.selectedMode = "copy";
      }
    },

    matchesRosterRow(row) {
      const search = this.rosterSearch.trim().toLowerCase();
      const rowSearch = String(row?.dataset?.rosterSearch || "").toLowerCase();
      const gender = String(row?.dataset?.rosterGender || "");
      const identity = String(row?.dataset?.rosterIdentity || "");
      return (!search || rowSearch.includes(search))
        && (!this.rosterGender || gender === this.rosterGender)
        && (!this.rosterIdentity || identity === this.rosterIdentity);
    },

    resetRosterFilters() {
      this.rosterSearch = "";
      this.rosterGender = "";
      this.rosterIdentity = "";
    },

    newAddition() {
      return {
        key: this.nextAdditionKey++,
        firstName: "",
        lastName: "",
        birthDate: "",
        gender: "",
        usaswimmingId: "",
        preferredName: "",
      };
    },

    addAddition() {
      this.additions.push(this.newAddition());
    },

    removeAddition(index) {
      if (this.additions.length === 1) {
        this.additions = [this.newAddition()];
        return;
      }
      this.additions.splice(index, 1);
    },
  }));
});
