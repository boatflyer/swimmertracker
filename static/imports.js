document.addEventListener("alpine:init", () => {
  Alpine.data("importCenter", () => ({
    dragging: false,
    uploading: false,
    fileNames: [],
    reviewSearch: "",
    modes: {},
    currentReview: 0,
    reviewCount: 0,
    maxUploadFiles: 100,
    maxUploadBytes: 100 * 1024 * 1024,
    uploadError: "",

    init() {
      this.reviewCount = Number(this.$root.dataset.reviewCount || 0);
      this.maxUploadFiles = Number(this.$root.dataset.maxUploadFiles || this.maxUploadFiles);
      this.maxUploadBytes = Number(this.$root.dataset.maxUploadBytes || this.maxUploadBytes);
    },

    setMode(index, value) {
      this.modes = { ...this.modes, [index]: value };
    },

    modeFor(index, fallback) {
      return this.modes[index] || fallback;
    },

    updateFiles(files) {
      const selectedFiles = Array.from(files || []);
      this.fileNames = selectedFiles.map((file) => file.name);
      this.uploadError = this.validateFiles(selectedFiles);
    },

    acceptDrop(event) {
      this.dragging = false;
      const files = event.dataTransfer?.files;
      if (!files?.length) return;
      this.$refs.fileInput.files = files;
      this.updateFiles(files);
    },

    startUpload(event) {
      if (!this.fileNames.length || this.uploadError) {
        event?.preventDefault();
        return;
      }
      this.uploading = this.fileNames.length > 0;
    },

    validateFiles(files) {
      if (files.length > this.maxUploadFiles) {
        return `This upload can't be imported because ${files.length} files were selected. Choose ${this.maxUploadFiles} or fewer files.`;
      }
      const unsupported = files.find((file) => !/\.(hy3|mdb|zip)$/i.test(file.name));
      if (unsupported) {
        return `This upload can't be imported because ${unsupported.name} is not an HY3, MDB, or ZIP file.`;
      }
      const empty = files.find((file) => file.size <= 0);
      if (empty) {
        return `This upload can't be imported because ${empty.name} is empty.`;
      }
      const totalBytes = files.reduce((total, file) => total + file.size, 0);
      if (totalBytes > this.maxUploadBytes) {
        const totalMb = (totalBytes / (1024 * 1024)).toFixed(1);
        const limitMb = Math.floor(this.maxUploadBytes / (1024 * 1024));
        return `This upload can't be imported because the selected files total ${totalMb} MB. The limit is ${limitMb} MB.`;
      }
      return "";
    },

    goToReview(index) {
      const nextIndex = Math.max(0, Math.min(Number(index), this.reviewCount - 1));
      if (!Number.isFinite(nextIndex) || nextIndex === this.currentReview) return;
      this.currentReview = nextIndex;
      this.reviewSearch = "";
      this.$nextTick(() => {
        this.$root.querySelector(`[data-review-index="${this.currentReview}"]`)?.scrollIntoView({ block: "start" });
      });
    },

    reviewPositionLabel() {
      return `Meet ${this.currentReview + 1} of ${this.reviewCount}`;
    },

    remainingReviewLabel() {
      const remaining = Math.max(0, this.reviewCount - this.currentReview - 1);
      return `${remaining} meet${remaining === 1 ? "" : "s"} remaining after this one`;
    },

    matchesReview(value) {
      const query = this.reviewSearch.trim().toLowerCase();
      return !query || String(value || "").toLowerCase().includes(query);
    },
  }));
});
