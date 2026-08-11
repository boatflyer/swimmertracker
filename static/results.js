document.addEventListener("alpine:init", () => {
  Alpine.data("resultsApp", () => ({
    swimmers: [],
    swimmersLoading: true,
    selectedId: null,

    search: "",
    gender: "",
    ageGroupsSelected: [],

    detail: null,
    detailLoading: false,
    detailError: null,

    eventSearch: "",
    courseFilter: "",
    seasonFilter: "",
    pbOnly: false,

    detailActive: false,
    pendingDetailRequestId: 0,
    initAbortController: null,
    detailAbortController: null,
    resultInsights: [],
    standardsWarning: "",

    async init() {
      this.initAbortController = new AbortController();
      const { signal } = this.initAbortController;
      const initialParams = new URLSearchParams(window.location.search);
      this.gender = initialParams.get("gender") || "";
      this.ageGroupsSelected = [...new Set(initialParams.getAll("age_group"))];
      this.seasonFilter = initialParams.get("season_id") || "";
      this.courseFilter = initialParams.get("course") || "";
      const initialSwimmerId = Number(initialParams.get("swimmer_id") || 0);
      try {
        const standards = await SwimLib.fetchJson(
          SwimLib.clubUrl("/api/national-standards"),
          { signal },
        );
        SwimLib.loadStandards(standards.standards);
      } catch (error) {
        if (error?.name === "AbortError") return;
        this.standardsWarning = "Standards data could not be loaded — standard colors may be missing.";
        console.error(error);
      }
      if (signal.aborted) return;
      this.updateShareContext();
      await this.loadSwimmers();
      if (signal.aborted) return;
      if (initialSwimmerId && this.swimmers.some((swimmer) => swimmer.swimmer_id === initialSwimmerId)) {
        this.selectSwimmer(initialSwimmerId);
      }
    },

    groupSheetUrl() {
      const params = new URLSearchParams();
      if (this.gender) params.set("gender", this.gender);
      for (const ageGroup of this.ageGroupsSelected) params.append("age_group", ageGroup);
      const query = params.toString();
      return SwimLib.clubUrl(`/team-results/group-sheet${query ? `?${query}` : ""}`);
    },

    updateShareContext() {
      const parts = [];
      if (this.gender) {
        parts.push(this.gender === "M" ? "Boys" : "Girls");
      }
      if (this.ageGroupsSelected.length) {
        parts.push(this.ageGroupsSelected.join(", "));
      }
      window.SwimShareContext = {
        page: "results",
        hasResultsFilters: Boolean(this.gender || this.ageGroupsSelected.length === 1),
        gender: this.gender,
        ageGroup: this.ageGroupsSelected.length === 1 ? this.ageGroupsSelected[0] : "",
        scopeLabel: parts.length ? `Results · ${parts.join(" · ")}` : "Results Page",
      };
    },

    swimmerQuery() {
      const params = new URLSearchParams({ search: this.search.trim(), gender: this.gender });
      for (const ageGroup of this.ageGroupsSelected) params.append("age_group", ageGroup);
      return SwimLib.clubUrl(`/api/swimmers?${params.toString()}`);
    },

    async loadSwimmers() {
      this.updateShareContext();
      this.swimmersLoading = true;
      const signal = this.initAbortController?.signal;
      try {
        const data = await SwimLib.fetchJson(this.swimmerQuery(), signal ? { signal } : {});
        if (signal?.aborted) return;
        this.swimmers = data.swimmers || [];
        if (this.selectedId && !this.swimmers.some((swimmer) => swimmer.swimmer_id === this.selectedId)) {
          this.selectedId = null;
        }
        if (this.selectedId) {
          await this.loadDetail();
        } else {
          this.detail = null;
          this.detailError = null;
        }
      } catch (error) {
        if (error?.name === "AbortError") return;
        this.swimmers = [];
        this.selectedId = null;
        this.detail = null;
        this.detailError = "Unable to load swimmers.";
        console.error(error);
      } finally {
        if (!signal?.aborted) this.swimmersLoading = false;
      }
    },

    selectSwimmer(id) {
      this.selectedId = Number(id);
      this.detailActive = true;
      void this.loadDetail();
    },

    openAnalysis(eventName = "", course = "") {
      if (!this.swimmer || !this.swimmer.swimmer_id) return;
      window.dispatchEvent(new CustomEvent("swimresults:open-analysis", {
        detail: {
          swimmerId: this.swimmer.swimmer_id,
          swimmerName: this.swimmer.name,
          eventName,
          course,
          ageGroups: [...this.ageGroupsSelected],
        },
      }));
    },

    openAnalysisForResult(result) {
      if (!result) return;
      this.openAnalysis(result.event_name || "", result.event_course || "");
    },

    backToRoster() {
      this.detailActive = false;
    },

    closeSwimmer() {
      this.selectedId = null;
      this.detail = null;
      this.detailError = null;
      this.detailActive = false;
      this.resultInsights = [];
    },

    detailQuery() {
      const params = new URLSearchParams({
        event_search: this.eventSearch.trim(),
        course: this.courseFilter,
        season_id: this.seasonFilter,
        pb_only: this.pbOnly ? "1" : "",
      });
      for (const ageGroup of this.ageGroupsSelected) params.append("age_group", ageGroup);
      return SwimLib.clubUrl(`/api/swimmers/${this.selectedId}?${params.toString()}`);
    },

    async loadDetail() {
      if (!this.selectedId) {
        this.detail = null;
        this.detailError = null;
        return;
      }
      const requestId = ++this.pendingDetailRequestId;
      this.detailAbortController?.abort();
      const controller = new AbortController();
      this.detailAbortController = controller;
      this.detailLoading = true;
      this.detailError = null;
      try {
        const payload = await SwimLib.fetchJson(this.detailQuery(), { signal: controller.signal });
        if (requestId !== this.pendingDetailRequestId) {
          return;
        }
        this.detail = payload;
        this.rebuildResultInsights();
        const availableCourses = payload.available_courses || [];
        const availableSeasons = payload.available_seasons || [];
        if (this.courseFilter && !availableCourses.includes(this.courseFilter)) {
          this.courseFilter = "";
        }
        if (this.seasonFilter && !availableSeasons.map(String).includes(String(this.seasonFilter))) {
          this.seasonFilter = "";
        }
      } catch (error) {
        if (requestId !== this.pendingDetailRequestId || error?.name === "AbortError") {
          return;
        }
        this.detail = null;
        this.resultInsights = [];
        this.detailError = "We couldn't load this swimmer's results. Refresh the page and try again.";
        console.error(error);
      } finally {
        if (requestId === this.pendingDetailRequestId) {
          this.detailLoading = false;
          if (this.detailAbortController === controller) this.detailAbortController = null;
        }
      }
    },

    destroy() {
      this.initAbortController?.abort();
      this.detailAbortController?.abort();
      this.pendingDetailRequestId += 1;
    },

    get swimmer() {
      return this.detail?.swimmer || null;
    },

    get results() {
      return this.detail?.results || [];
    },

    eventKey(result) {
      if (result?.event_id) {
        return String(result.event_id);
      }
      return [result?.event_name || "", result?.event_course || ""].join("|");
    },

    buildSparklinePoints(secondsValues) {
      if (!Array.isArray(secondsValues) || secondsValues.length < 2) {
        return "";
      }
      const width = 56;
      const height = 18;
      const min = Math.min(...secondsValues);
      const max = Math.max(...secondsValues);
      return secondsValues
        .map((value, index) => {
          const x = (index / (secondsValues.length - 1)) * width;
          const y = max === min ? height / 2 : 1 + ((value - min) / (max - min)) * (height - 2);
          return `${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(" ");
    },

    rebuildResultInsights() {
      const results = this.results;
      this.resultInsights = results.map(() => ({ improvementSeconds: null, sparklinePoints: "" }));

      // Same-day prelims always swim before finals, so order rounds
      // chronologically when meet dates tie.
      const roundOrder = (name) => {
        switch (name) {
          case "Prelims": return 0;
          case "Swim-off": return 1;
          case "Finals": return 2;
          default: return 3;
        }
      };

      const groupedByEvent = new Map();
      results.forEach((result, index) => {
        const seconds = Number(result?.time_seconds);
        if (Number.isNaN(seconds) || seconds <= 0) {
          return;
        }
        const key = this.eventKey(result);
        const parsedDate = Date.parse(String(result?.meet_date || ""));
        groupedByEvent.set(key, [...(groupedByEvent.get(key) || []), {
          index,
          seconds,
          timestamp: Number.isNaN(parsedDate) ? null : parsedDate,
          roundRank: roundOrder(result?.round_name),
        }]);
      });

      for (const entries of groupedByEvent.values()) {
        entries.sort((left, right) => {
          if (left.timestamp === null && right.timestamp === null) {
            if (left.roundRank !== right.roundRank) return left.roundRank - right.roundRank;
            return left.index - right.index;
          }
          if (left.timestamp === null) {
            return -1;
          }
          if (right.timestamp === null) {
            return 1;
          }
          if (left.timestamp !== right.timestamp) {
            return left.timestamp - right.timestamp;
          }
          if (left.roundRank !== right.roundRank) return left.roundRank - right.roundRank;
          return left.index - right.index;
        });

        for (let index = 1; index < entries.length; index += 1) {
          const previous = entries[index - 1];
          const current = entries[index];
          this.resultInsights[current.index] = {
            ...this.resultInsights[current.index],
            improvementSeconds: previous.seconds - current.seconds,
          };
        }

        const sparklineValues = entries.slice(-5).map((entry) => entry.seconds);
        const sparklinePoints = this.buildSparklinePoints(sparklineValues);
        for (const entry of entries) {
          this.resultInsights[entry.index] = {
            ...this.resultInsights[entry.index],
            sparklinePoints,
          };
        }
      }
    },

    resultInsight(index) {
      return this.resultInsights[index] || { improvementSeconds: null, sparklinePoints: "" };
    },

    improvementLabel(index) {
      const delta = Number(this.resultInsight(index).improvementSeconds);
      if (Number.isNaN(delta) || Math.abs(delta) < 0.01) {
        return "";
      }
      const direction = delta > 0 ? "↓" : "↑";
      return `${direction} ${Math.abs(delta).toFixed(2)}s`;
    },

    improvementClass(index) {
      const delta = Number(this.resultInsight(index).improvementSeconds);
      if (Number.isNaN(delta) || Math.abs(delta) < 0.01) {
        return "";
      }
      return delta > 0 ? "faster" : "slower";
    },

    sparklinePoints(index) {
      return this.resultInsight(index).sparklinePoints || "";
    },

    standardTooltip(label) {
      const descriptions = {
        AAAA: "AAAA is an elite national cut for this age group.",
        AAA: "AAA is a top-tier national cut for this age group.",
        AA: "AA is a strong national-level cut for this age group.",
        A: "A is above-average national performance for this age group.",
        BB: "BB is a developing national benchmark for this age group.",
        B: "B is an entry national benchmark for this age group.",
        Regionals: "Regional qualifier for Illinois championship standards.",
        "Age Groups": "Age Groups qualifier for Illinois championship standards.",
        None: "No national standard is shown for this swim.",
      };
      if (String(label || "").includes("Senior")) return `${label} qualifying time.`;
      if (String(label || "").includes("Regionals")) return `${label} qualifying time.`;
      return descriptions[label] || descriptions.None;
    },

    get availableCourses() {
      return this.detail?.available_courses || [];
    },

    get availableSeasons() {
      return this.detail?.available_seasons || [];
    },

    swimmerMeta(swimmer) {
      const groups = Array.isArray(swimmer?.current_groups) ? swimmer.current_groups : [];
      const parts = [swimmer?.gender, groups.join(", ") || swimmer?.age_group].filter(Boolean);
      if (swimmer?.last_synced_at) {
        parts.push(SwimLib.formatDateTime(swimmer.last_synced_at));
      }
      return parts.join(" • ");
    },

    classifyStandard(result) {
      return SwimLib.classifyStandard(result, this.swimmer || {});
    },

    standardBadges(result) {
      const national = this.classifyStandard(result);
      const badges = [{ label: national.label || "None", cssClass: national.cssClass }];
      if (result.regional_qualified && !result.age_group_qualified) {
        badges.push({ label: "Regionals", cssClass: "cutoff-regional" });
      }
      if (result.age_group_qualified && national.label !== "Age Groups") {
        badges.push({ label: "Age Groups", cssClass: "cutoff-age-group" });
      }
      const seniorChampionshipQualified = (result.senior_cuts || []).some(
        (cut) => cut.qualified && cut.style === "cutoff-age-group",
      );
      for (const cut of (result.senior_cuts || [])) {
        if (seniorChampionshipQualified && cut.style === "cutoff-regional") continue;
        if (cut.qualified) {
          badges.push({ label: cut.label, cssClass: cut.style || "cutoff-age-group" });
        }
      }
      return badges;
    },

    formatTime(result) {
      return SwimLib.formatTime(result);
    },

    formatDate(value) {
      return SwimLib.formatDate(value);
    },

    seasonLabel(value) {
      return SwimLib.seasonLabel(value);
    },
  }));
});
