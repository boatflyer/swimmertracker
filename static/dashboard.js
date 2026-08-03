document.addEventListener("alpine:init", () => {
  Alpine.data("coachDashboard", () => ({
    activeArea: "all",
    lastAction: null,
    meetWindow: "upcoming",
    suggestionIndex: 0,
    suggestionCount: 0,
    suggestionsPaused: false,
    suggestionTimer: null,

    init() {
      const validAreas = new Set(["all", "plan", "results", "team", "share"]);
      const savedArea = sessionStorage.getItem(this.areaStorageKey());
      if (
        validAreas.has(savedArea)
        && (savedArea === "all" || this.$root.querySelector(`[data-dashboard-filter="${savedArea}"]`))
      ) {
        this.activeArea = savedArea;
      }

      try {
        const savedAction = JSON.parse(localStorage.getItem(this.actionStorageKey()) || "null");
        if (savedAction?.href && savedAction?.label) {
          const savedUrl = new URL(savedAction.href, location.href);
          const prefix = String(window.SwimContext?.clubPrefix || "").replace(/\/+$/, "");
          if (savedUrl.origin === location.origin && savedUrl.pathname.startsWith(`${prefix}/`)) {
            this.lastAction = { ...savedAction, href: savedUrl.href };
          } else {
            localStorage.removeItem(this.actionStorageKey());
          }
        }
      } catch {
        localStorage.removeItem(this.actionStorageKey());
      }

      this.$nextTick(() => {
        this.suggestionCount = this.$root.querySelectorAll("[data-dashboard-suggestion]").length;
        this.startSuggestionAutoplay();
      });
    },

    destroy() {
      window.clearInterval(this.suggestionTimer);
    },

    areaStorageKey() {
      return `swimresults:${window.SwimContext?.clubPrefix || "club"}:dashboard-area`;
    },

    actionStorageKey() {
      return `swimresults:${window.SwimContext?.clubPrefix || "club"}:dashboard-action`;
    },

    selectArea(area) {
      this.activeArea = area;
      sessionStorage.setItem(this.areaStorageKey(), area);
    },

    shows(area) {
      return this.activeArea === "all" || this.activeArea === area;
    },

    rememberAction(event) {
      const link = event.currentTarget;
      const action = {
        label: link.dataset.dashboardLabel || link.textContent.trim(),
        detail: link.dataset.dashboardDetail || "",
        href: link.href,
      };
      localStorage.setItem(this.actionStorageKey(), JSON.stringify(action));
      this.lastAction = action;
    },

    goToSuggestion(index) {
      const track = this.$refs.suggestionTrack;
      if (!track || !this.suggestionCount) return;
      this.suggestionIndex = (index + this.suggestionCount) % this.suggestionCount;
      track.scrollTo({ left: this.suggestionIndex * track.clientWidth, behavior: "smooth" });
    },

    startSuggestionAutoplay() {
      window.clearInterval(this.suggestionTimer);
      if (this.suggestionCount < 2 || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      this.suggestionTimer = window.setInterval(() => {
        if (!this.suggestionsPaused && !document.hidden) this.goToSuggestion(this.suggestionIndex + 1);
      }, 6500);
    },

    syncSuggestionIndex() {
      const track = this.$refs.suggestionTrack;
      if (!track?.clientWidth) return;
      this.suggestionIndex = Math.max(
        0,
        Math.min(this.suggestionCount - 1, Math.round(track.scrollLeft / track.clientWidth)),
      );
    },
  }));
});
