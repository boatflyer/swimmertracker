async function submissionAction(component, id, action) {
  if (component.busy) return;
  component.busy = true;
  clearTimeout(component.timer);
  component.controller?.abort();
  component.controller = new AbortController();
  try {
    await SwimLib.apiRequest(`/api/v1/meet-results/submissions/${id}/${action}`, {
      method: "POST", body: {}, key: crypto.randomUUID(), signal: component.controller.signal,
    });
    await SwimNavigation.navigate(SwimLib.clubUrl(`/upload/jobs?ids=${id}`), { historyMode: "replace" });
  } catch (error) {
    if (error.name !== "AbortError") component.message = error.message;
  } finally {
    component.busy = false;
    if (!component.destroyed) component.timer = setTimeout(() => component.poll(), 2000);
  }
}

SwimLib.registerComponents(() => {
  Alpine.data("importJobStatus", () => ({
    timer: null, controller: null, message: "Checking your files…", renderedState: "", destroyed: false, busy: false,
    init() { this.renderedState = this.$root.dataset.jobStates; this.poll(); },
    act(id, action) { return submissionAction(this, id, action); },
    destroy() { this.destroyed = true; clearTimeout(this.timer); this.controller?.abort(); },
    async poll() {
      if (this.destroyed || this.busy) return;
      clearTimeout(this.timer);
      this.controller = new AbortController();
      try {
        const ids = this.$root.dataset.jobIds.split(",").map(Number);
        const query = new URLSearchParams(ids.map(id => ["id", id]));
        const data = await SwimLib.apiRequest(`/api/v1/meet-results/submissions?limit=100&${query}`, { signal: this.controller.signal });
        const jobs = ids.map(id => data.submissions.find(job => job.id === id)).filter(Boolean);
        const state = jobs.map(job => job.status).join(",");
        const done = jobs.filter(job => ["needs_review", "completed", "failed", "cancelled"].includes(job.status)).length;
        this.message = data.worker.available ? `${done} of ${ids.length} files ready or finished. You can leave this page.` : "Result processing is recovering. Your files are saved and will resume automatically. If this continues, contact your administrator.";
        if (this.renderedState !== state) {
          const navigation = await SwimNavigation.navigate(location.href, { historyMode: "replace", preserveScroll: true, background: true });
          if (!navigation.skipped) return;
        }
      } catch (error) {
        if (error.name !== "AbortError") this.message = "Could not refresh progress. Your saved files are still available; retry by refreshing this page.";
      }
      if (!this.destroyed && !this.busy) this.timer = setTimeout(() => this.poll(), 2000);
    },
  }));
  Alpine.data("importCenter", () => ({
    xhr: null,
    controller: null,
    message: "",
    uploadKey: null,
    reviewKey: null,
    reviewFingerprint: null,
    uploadPercent: null,
    dragging: false,
    uploading: false,
    fileNames: [],
    reviewSearch: "",
    currentReview: 0,
    reviewed: [],
    reviewCount: 0,
    maxUploadFiles: 100,
    maxUploadBytes: 100 * 1024 * 1024,
    uploadError: "",

    init() {
      this.reviewCount = Number(this.$root.dataset.reviewCount || 0);
      this.maxUploadFiles = Number(this.$root.dataset.maxUploadFiles || this.maxUploadFiles);
      this.maxUploadBytes = Number(this.$root.dataset.maxUploadBytes || this.maxUploadBytes);
    },

    destroy() { this.xhr?.abort(); this.controller?.abort(); },

    updateFiles(files) {
      this.uploadKey = crypto.randomUUID();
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

    async startUpload(event) {
      if (!this.fileNames.length || this.uploadError) {
        event?.preventDefault();
        return;
      }
      event.preventDefault();
      event.stopImmediatePropagation();
      this.uploading = true;
      this.controller?.abort();
      this.controller = new AbortController();
      try {
        await SwimLib.ensureCurrentBuild(this.controller.signal);
      } catch (error) {
        this.uploading = false;
        this.uploadError = error.message || "The site could not be checked before uploading.";
        return;
      }
      const xhr = new XMLHttpRequest();
      this.xhr = xhr;
      xhr.open("POST", event.target.action);
      xhr.setRequestHeader("Idempotency-Key", this.uploadKey ||= crypto.randomUUID());
      xhr.setRequestHeader("X-CSRF-Token", window.SwimContext.csrfToken);
      xhr.setRequestHeader("X-Swimresults-Build", SwimLib.buildId);
      xhr.upload.onprogress = (progress) => {
        this.uploadPercent = progress.lengthComputable ? Math.round(100 * progress.loaded / progress.total) : null;
      };
      xhr.onload = async () => {
        this.uploading = false;
        try {
          const data = JSON.parse(xhr.responseText);
          if (xhr.status === 202) {
            try { await SwimNavigation.navigate(data.data.location); }
            catch (error) { if (error.name !== "AbortError") this.uploadError = error.message; }
            return;
          }
          this.uploadError = data.error.message; return;
        } catch (_) { /* A proxy may return a non-JSON transport error. */ }
        this.uploadError = "The files could not be accepted. Check the file limits and try again.";
      };
      xhr.onerror = () => { this.uploading = false; this.uploadError = "The upload was interrupted. Try again."; };
      xhr.send(new FormData(event.target));
    },

    confirmReviews(event) {
      event.preventDefault();
      event.stopImmediatePropagation();
      return this.reviewAction('confirm');
    },

    async reviewAction(action) {
      if (this.uploading) return;
      this.uploading = true;
      this.message = '';
      this.controller = new AbortController();
      const panel = this.$root.querySelector(`[data-review-index="${this.currentReview}"]`);
      try {
        const path = `/api/v1/meet-results/submissions/${panel.dataset.submissionId}`;
        const planned = panel.querySelector('[data-meet-choice]')?.value || '';
        const body = action === 'cancel' ? {} : {
          mode: panel.querySelector('[data-import-mode]')?.value || '',
          planned_meet_id: /^\d+$/.test(planned) ? Number(planned) : null,
          create_meet: planned === 'new',
          decisions: Object.fromEntries(Array.from(panel.querySelectorAll('[data-source-key]'), el => [el.dataset.sourceKey, el.value])),
        };
        const revision = action === 'confirm' ? panel.dataset.revision : undefined;
        const fingerprint = JSON.stringify([path, action, revision, body]);
        if (fingerprint !== this.reviewFingerprint) {
          this.reviewFingerprint = fingerprint;
          this.reviewKey = crypto.randomUUID();
        }
        await SwimLib.apiRequest(`${path}/${action}`, {
          method: 'POST', key: this.reviewKey, revision, body, signal: this.controller.signal,
        });
        await this.finishReview();
      } catch (error) {
        if (error.name === 'AbortError') return;
        this.message = error.message;
        if (error.code === 'stale_review') {
          try {
            const review = await SwimLib.apiRequest(`/api/v1/meet-results/submissions/${panel.dataset.submissionId}/review`, { signal: this.controller.signal });
            panel.dataset.revision = review.revision;
            this.message = 'Swimmer information changed. Check your choices, then add this meet again.';
          } catch (refreshError) { this.message = refreshError.message; }
        }
        this.$nextTick(() => this.$refs.reviewError.scrollIntoView({ block: 'center' }));
      } finally { this.uploading = false; }
    },

    async restartReview(submissionId) {
      if (this.uploading || !submissionId) return;
      this.uploading = true;
      this.message = "";
      this.controller = new AbortController();
      try {
        await SwimLib.apiRequest(`/api/v1/meet-results/submissions/${submissionId}/reopen`, {
          method: "POST", key: crypto.randomUUID(), body: {}, signal: this.controller.signal,
        });
        await SwimNavigation.navigate(SwimLib.clubUrl(`/upload/jobs?ids=${submissionId}`));
      } catch (error) {
        if (error.name !== "AbortError") this.message = error.message;
      } finally { this.uploading = false; }
    },

    nextReview(direction) {
      let index = this.currentReview + direction;
      while (index >= 0 && index < this.reviewCount && this.reviewed.includes(index)) index += direction;
      return index >= 0 && index < this.reviewCount ? index : null;
    },

    showReview(index) {
      if (index !== null) {
        this.currentReview = index;
        this.reviewSearch = '';
        this.message = '';
        this.$nextTick(() => this.$root.querySelector(`[data-review-index="${index}"]`).scrollIntoView({ block: 'start' }));
      }
    },

    async finishReview() {
      this.reviewed.push(this.currentReview);
      const next = Array.from({ length: this.reviewCount }, (_, i) => i).find(i => !this.reviewed.includes(i));
      if (next === undefined) await SwimNavigation.navigate(SwimLib.clubUrl('/upload/jobs'));
      else this.showReview(next);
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

    matchesReview(value) {
      const query = this.reviewSearch.trim().toLowerCase();
      return !query || String(value || "").toLowerCase().includes(query);
    },
  }));
});
