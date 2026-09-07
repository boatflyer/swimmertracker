document.addEventListener("alpine:init", () => {
  Alpine.data("passwordReveal", () => ({
    visible: false,
    confirmVisible: false,
  }));

  Alpine.data("clubRegistrationSearch", () => ({
    search: "",
    clubNames: [],

    init() {
      this.clubNames = Array.from(this.$root.querySelectorAll("[data-club-name]"))
        .map((row) => row.dataset.clubName || "");
    },

    normalize(value) {
      return String(value || "").trim().toLocaleLowerCase();
    },

    matches(name) {
      const query = this.normalize(this.search);
      return !query || this.normalize(name).includes(query);
    },

    get hasMatches() {
      return this.clubNames.some((name) => this.matches(name));
    },
  }));
});
