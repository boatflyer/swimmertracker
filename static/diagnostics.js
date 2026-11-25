SwimLib.registerComponents(() => {
  Alpine.data("diagnosticsMetrics", () => ({
    averageResponse: "—",
    latestResponse: "—",
    cpuUsage: "—",
    cpuDetail: "Waiting for the first interval…",
    memoryUsage: "—",
    requestSamples: 0,
    responseTimes: [],
    lastUpdated: "",
    metricsError: "",
    refreshTimer: null,
    pending: null,
    visibilityHandler: null,

    init() {
      this.visibilityHandler = () => {
        if (document.visibilityState === "visible") {
          this.startPolling();
        } else {
          this.stopPolling();
        }
      };
      document.addEventListener("visibilitychange", this.visibilityHandler);
      this.startPolling();
    },

    destroy() {
      this.stopPolling();
      if (this.visibilityHandler) document.removeEventListener("visibilitychange", this.visibilityHandler);
    },

    startPolling() {
      if (document.visibilityState === "visible" && this.refreshTimer === null && !this.pending) {
        this.refreshMetrics();
      }
    },

    stopPolling() {
      window.clearTimeout(this.refreshTimer);
      this.refreshTimer = null;
      this.pending?.abort();
      this.pending = null;
    },

    async refreshMetrics() {
      const controller = new AbortController();
      this.pending = controller;
      const timeout = window.setTimeout(() => controller.abort(), 8000);
      try {
        const startedAt = performance.now();
        const metricsUrl = new URL(this.$root.dataset.metricsUrl, window.location.href);
        metricsUrl.searchParams.set("ping", String(Date.now()));
        const response = await fetch(metricsUrl, {
          headers: { Accept: "application/json" },
          cache: "no-store",
          signal: controller.signal,
        });
        if (!response.ok || response.redirected) throw new Error("Metrics unavailable");
        const payload = await response.json();
        if (this.pending !== controller || !this.$root.isConnected) return;
        const roundTripMs = performance.now() - startedAt;
        this.responseTimes.push(roundTripMs);
        if (this.responseTimes.length > 15) this.responseTimes.shift();
        const averageMs = this.responseTimes.reduce((total, value) => total + value, 0) / this.responseTimes.length;
        const updatedAt = new Intl.DateTimeFormat([], {
          hour: "numeric",
          minute: "2-digit",
          second: "2-digit",
        }).format(new Date());
        const cpuPercent = Number(payload.cpu_percent || 0);
        const cpuTimeMs = Number(payload.cpu_time_ms || 0);
        const intervalSeconds = Number(payload.sample_interval_ms || 0) / 1000;
        this.averageResponse = `${averageMs.toFixed(1)} ms`;
        this.latestResponse = `${roundTripMs.toFixed(1)} ms`;
        this.cpuUsage = cpuPercent > 0 && cpuPercent < 0.1 ? "<0.1%" : `${cpuPercent.toFixed(1)}%`;
        this.cpuDetail = `${cpuTimeMs.toFixed(3)} ms CPU over ${intervalSeconds.toFixed(1)} s · updated ${updatedAt}`;
        this.memoryUsage = `${Number(payload.memory_mb || 0).toFixed(1)} MB`;
        this.requestSamples += 1;
        this.lastUpdated = updatedAt;
        this.metricsError = "";
      } catch {
        if (this.pending === controller) this.metricsError = "Live metrics are temporarily unavailable.";
      } finally {
        window.clearTimeout(timeout);
        if (this.pending === controller) {
          this.pending = null;
          this.refreshTimer = window.setTimeout(() => {
            this.refreshTimer = null;
            this.startPolling();
          }, 2000);
        }
      }
    },
  }));
});
