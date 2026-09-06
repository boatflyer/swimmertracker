document.addEventListener("alpine:init", () => {
  Alpine.data("importJobStatus", () => ({
    timer: null, controller: null, message: "Checking your files…", previous: null, destroyed: false,
    init() { this.poll(); },
    destroy() { this.destroyed = true; clearTimeout(this.timer); this.controller?.abort(); },
    async poll() {
      this.controller = new AbortController();
      try {
        const ids = this.$root.dataset.jobIds.split(",").map(Number);
        const query = new URLSearchParams(ids.map(id => ["job_id", id]));
        const data = await SwimLib.fetchJson(SwimLib.clubUrl(`/api/query/import.jobs?${query}`), { signal: this.controller.signal });
        const jobs = data.jobs.filter(job => ids.includes(job.job_id));
        const state = jobs.map(job => job.status).join(",");
        const done = jobs.filter(job => ["needs_review", "completed", "failed", "cancelled"].includes(job.status)).length;
        this.message = `${done} of ${ids.length} files ready or finished. You can leave this page.`;
        if ((this.previous !== null && this.previous !== state) ||
            (jobs.length === ids.length && jobs.every(job => job.status === "needs_review" || job.status === "completed") && new Set(jobs.map(job => job.status)).size === 1)) {
          window.location.reload(); return;
        }
        this.previous = state;
      } catch (error) {
        if (error.name !== "AbortError") this.message = "Could not refresh progress. Your saved files are still available; retry by refreshing this page.";
      }
      if (!this.destroyed) this.timer = setTimeout(() => this.poll(), 2000);
    },
  }));
  Alpine.data("importCenter", () => ({
    xhr: null,
    uploadPercent: null,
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

    destroy() { this.xhr?.abort(); },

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
      event.preventDefault();
      event.stopImmediatePropagation();
      this.uploading = true;
      const xhr = new XMLHttpRequest();
      this.xhr = xhr;
      xhr.open("POST", event.target.action);
      xhr.setRequestHeader("X-Import-Upload", "1");
      xhr.upload.onprogress = (progress) => {
        this.uploadPercent = progress.lengthComputable ? Math.round(100 * progress.loaded / progress.total) : null;
      };
      xhr.onload = () => {
        this.uploading = false;
        try {
          const data = JSON.parse(xhr.responseText);
          if (xhr.status === 202 && data.location) { window.location.assign(data.location); return; }
        } catch (_) { /* Server validation may return an HTML form. */ }
        this.uploadError = "The files could not be accepted. Check the file limits and try again.";
      };
      xhr.onerror = () => { this.uploading = false; this.uploadError = "The upload was interrupted. Try again."; };
      xhr.send(new FormData(event.target));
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
