SwimLib.registerComponents(() => {
  Alpine.data("adminAudit", () => ({
    observer: null,
    pending: null,
    message: "",

    init() {
      const more = this.$refs.more;
      if (!more || typeof IntersectionObserver !== "function") return;
      this.observer = new IntersectionObserver(([entry]) => {
        if (entry.isIntersecting) this.loadMore();
      }, { root: this.$refs.scroller });
      this.observer.observe(more);
    },

    destroy() {
      this.observer?.disconnect();
      this.pending?.abort();
    },

    async loadMore() {
      const more = this.$refs.more;
      if (!more || more.hidden || this.pending) return;
      this.observer?.unobserve(more);
      const controller = new AbortController();
      this.pending = controller;
      this.message = "Loading older entries…";
      try {
        const response = await fetch(more.href, {
          headers: { Accept: "text/html" },
          signal: controller.signal,
          cache: "no-store",
        });
        if (!response.ok || response.redirected) throw new Error("Audit page unavailable");
        const document = new DOMParser().parseFromString(await response.text(), "text/html");
        const stream = document.querySelector("[data-audit-stream]");
        const rows = stream?.querySelector("[data-audit-rows]");
        if (!rows) throw new Error("Audit page unavailable");
        if (controller.signal.aborted || !this.$root.isConnected) return;
        const older = stream.querySelector("[data-audit-next]");
        this.$refs.rows.append(...rows.querySelectorAll("[data-audit-entry]"));
        if (older) {
          more.href = older.getAttribute("href");
          this.observer?.observe(more);
        } else {
          more.remove();
        }
        this.message = older ? "" : "End of retained history.";
      } catch (error) {
        if (!controller.signal.aborted) this.message = "Couldn’t load older entries. Select the link to retry.";
      } finally {
        if (this.pending === controller) this.pending = null;
      }
    },
  }));
});
