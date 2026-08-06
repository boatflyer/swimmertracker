document.addEventListener("alpine:init", () => {
  Alpine.data("meetListPage", () => ({
    init() {
      if (document.querySelector(".meets-page .callout[role='alert']")) {
        this.$nextTick(() => this.$refs.createDialog?.showModal());
      }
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
