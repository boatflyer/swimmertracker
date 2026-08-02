document.addEventListener("alpine:init", () => {
  Alpine.data("importCenter", () => ({
    dragging: false,
    fileNames: [],
    reviewSearch: "",
    modes: {},

    setMode(index, value) {
      this.modes = { ...this.modes, [index]: value };
    },

    modeFor(index, fallback) {
      return this.modes[index] || fallback;
    },

    updateFiles(files) {
      this.fileNames = Array.from(files || []).map((file) => file.name);
    },

    acceptDrop(event) {
      this.dragging = false;
      const files = event.dataTransfer?.files;
      if (!files?.length) return;
      this.$refs.fileInput.files = files;
      this.updateFiles(files);
    },

    matchesReview(value) {
      const query = this.reviewSearch.trim().toLowerCase();
      return !query || String(value || "").toLowerCase().includes(query);
    },
  }));
});
