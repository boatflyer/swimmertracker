document.addEventListener("alpine:init", () => {
  Alpine.data("analysisPanel", () => ({
    open: false,
    swimmerId: null,
    swimmerName: "",
    loading: false,
    error: "",
    payload: null,
    selectedEventKey: "",     // "<event_name>|<course>"
    goalText: "",
    goalSeconds: null,

    init() {
      window.addEventListener("swimresults:open-analysis", (event) => {
        const detail = event.detail || {};
        this.openFor(detail.swimmerId, detail.swimmerName, detail.eventName, detail.course);
      });
    },

    clubPrefix() {
      const match = window.location.pathname.match(/^\/club\/[^/]+/);
      return match ? match[0] : "";
    },

    url(path) {
      return `${this.clubPrefix()}${path}`;
    },

    eventKey(eventName, course) {
      return `${eventName || ""}|${course || ""}`;
    },

    eventLabel(entry) {
      if (!entry) return "";
      return `${entry.event_name} · ${entry.course_label} (${entry.swim_count})`;
    },

    async openFor(swimmerId, swimmerName, eventName = "", course = "") {
      this.swimmerId = swimmerId;
      this.swimmerName = swimmerName || "";
      this.error = "";
      this.payload = null;
      this.goalText = "";
      this.goalSeconds = null;
      this.open = true;
      await this.loadPayload(eventName, course);
    },

    close() {
      this.open = false;
    },

    async loadPayload(eventName, course) {
      if (!this.swimmerId) return;
      this.loading = true;
      this.error = "";
      try {
        const params = new URLSearchParams();
        if (eventName) params.set("event_name", eventName);
        if (course) params.set("course", course);
        const path = `/api/swimmers/${this.swimmerId}/analysis${params.toString() ? "?" + params : ""}`;
        const data = await SwimLib.fetchJson(this.url(path));
        this.payload = data;
        const sel = data?.selection;
        this.selectedEventKey = sel ? this.eventKey(sel.event_name, sel.course) : "";
      } catch (err) {
        this.error = err.message || "Failed to load analysis.";
      } finally {
        this.loading = false;
      }
    },

    async onEventChange() {
      if (!this.selectedEventKey) return;
      const [eventName, course] = this.selectedEventKey.split("|");
      await this.loadPayload(eventName, course);
    },

    parseGoalInput(value) {
      // Accept "59.50" or "1:05.93".
      if (!value) return null;
      const text = String(value).trim();
      if (!text) return null;
      if (text.includes(":")) {
        const [m, s] = text.split(":", 2);
        const minutes = Number(m);
        const seconds = Number(s);
        if (!Number.isFinite(minutes) || !Number.isFinite(seconds)) return null;
        return minutes * 60 + seconds;
      }
      const seconds = Number(text);
      return Number.isFinite(seconds) ? seconds : null;
    },

    onGoalInput() {
      this.goalSeconds = this.parseGoalInput(this.goalText);
    },

    formatSeconds(seconds) {
      if (seconds === null || seconds === undefined || !Number.isFinite(Number(seconds))) {
        return "—";
      }
      const total = Number(seconds);
      if (total >= 60) {
        const minutes = Math.floor(total / 60);
        const remainder = total - minutes * 60;
        return `${minutes}:${remainder.toFixed(2).padStart(5, "0")}`;
      }
      return total.toFixed(2);
    },

    formatDate(value) {
      if (!value) return "";
      try {
        const d = new Date(`${value}T00:00:00`);
        if (Number.isNaN(d.valueOf())) return value;
        return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "2-digit" });
      } catch (_err) {
        return value;
      }
    },

    get pbSeconds() {
      const swims = this.payload?.swims || [];
      let best = null;
      for (const s of swims) {
        if (s.time_seconds !== null && s.time_seconds !== undefined) {
          if (best === null || s.time_seconds < best) best = s.time_seconds;
        }
      }
      return best;
    },

    get latestSwim() {
      const swims = this.payload?.swims || [];
      return swims.length ? swims[swims.length - 1] : null;
    },

    get goalGapText() {
      if (this.goalSeconds === null || this.pbSeconds === null) return "";
      const gap = this.pbSeconds - this.goalSeconds;
      if (gap <= 0) return `Goal already hit by ${this.formatSeconds(-gap)}.`;
      return `${gap.toFixed(2)}s faster than current PB needed.`;
    },

    get trendText() {
      const swims = (this.payload?.swims || []).filter((s) => s.time_seconds !== null);
      if (swims.length < 2) return "";
      const recent = swims.slice(-Math.min(3, swims.length));
      const first = recent[0].time_seconds;
      const last = recent[recent.length - 1].time_seconds;
      const delta = last - first;
      const direction = delta < 0 ? "improving" : delta > 0 ? "regressing" : "flat";
      return `Last ${recent.length} swims: ${direction} ${Math.abs(delta).toFixed(2)}s.`;
    },

    // -- chart geometry ------------------------------------------------

    chartWidth() { return 640; },
    chartHeight() { return 320; },
    chartPadding() { return { top: 18, right: 80, bottom: 32, left: 56 }; },

    get chartData() {
      const swims = (this.payload?.swims || []).filter((s) => s.time_seconds !== null);
      if (!swims.length) return null;

      const standards = this.payload?.national_standards || [];
      const cuts = this.payload?.illinois_cuts || {};
      const goal = this.goalSeconds;

      // Y range: include all swim times + standards + cuts + goal.
      const ys = [...swims.map((s) => s.time_seconds)];
      for (const s of standards) ys.push(s.seconds);
      if (cuts.regional) ys.push(cuts.regional.seconds);
      if (cuts.age_group) ys.push(cuts.age_group.seconds);
      if (goal !== null) ys.push(goal);
      const yMinRaw = Math.min(...ys);
      const yMaxRaw = Math.max(...ys);
      const yPad = Math.max(0.5, (yMaxRaw - yMinRaw) * 0.08);
      const yMin = Math.max(0, yMinRaw - yPad);
      const yMax = yMaxRaw + yPad;

      // X: time-since-first-swim in milliseconds, fall back to index when
      // dates are missing.
      const dateValues = swims.map((s) => Date.parse(s.meet_date || ""));
      const haveDates = dateValues.every((v) => Number.isFinite(v));
      const xMin = haveDates ? Math.min(...dateValues) : 0;
      const xMax = haveDates ? Math.max(...dateValues) : Math.max(swims.length - 1, 1);
      const xRange = Math.max(1, xMax - xMin);

      const pad = this.chartPadding();
      const w = this.chartWidth();
      const h = this.chartHeight();
      const innerW = w - pad.left - pad.right;
      const innerH = h - pad.top - pad.bottom;

      const xFor = (idx) => {
        const value = haveDates ? dateValues[idx] : idx;
        return pad.left + ((value - xMin) / xRange) * innerW;
      };
      const yFor = (seconds) =>
        // Inverted Y: faster (smaller seconds) maps to a smaller y value (top).
        pad.top + ((seconds - yMin) / (yMax - yMin)) * innerH;

      const points = swims.map((swim, idx) => ({
        ...swim,
        cx: xFor(idx),
        cy: yFor(swim.time_seconds),
      }));

      // Age-up vertical guides — find the first swim of each new age_group.
      const ageGuides = [];
      let prevGroup = null;
      for (let i = 0; i < swims.length; i += 1) {
        const ag = swims[i].age_group || null;
        if (ag && ag !== prevGroup) {
          if (prevGroup !== null) {
            ageGuides.push({
              x: xFor(i),
              from: prevGroup,
              to: ag,
              meet_name: swims[i].meet_name || "",
            });
          }
          prevGroup = ag;
        }
      }

      const standardLines = standards.map((std) => ({
        label: std.label,
        seconds: std.seconds,
        time: std.time,
        y: yFor(std.seconds),
        cssClass: `standard-${(std.label || "none").toLowerCase()}`,
      }));

      const illinoisLines = [];
      if (cuts.regional) {
        illinoisLines.push({
          label: `Regionals ${cuts.illinois_age_label || ""}`.trim(),
          seconds: cuts.regional.seconds,
          time: cuts.regional.time,
          y: yFor(cuts.regional.seconds),
          cssClass: "cutoff-regional",
        });
      }
      if (cuts.age_group) {
        illinoisLines.push({
          label: `Age Groups ${cuts.illinois_age_label || ""}`.trim(),
          seconds: cuts.age_group.seconds,
          time: cuts.age_group.time,
          y: yFor(cuts.age_group.seconds),
          cssClass: "cutoff-age-group",
        });
      }

      const goalLine = goal !== null
        ? { y: yFor(goal), seconds: goal, time: this.formatSeconds(goal) }
        : null;

      const linePath = points.map((p, i) => `${i === 0 ? "M" : "L"} ${p.cx.toFixed(1)} ${p.cy.toFixed(1)}`).join(" ");

      // Y-axis tick labels: 4 ticks across [yMin, yMax].
      const ticks = [];
      for (let i = 0; i <= 3; i += 1) {
        const seconds = yMin + ((yMax - yMin) * i) / 3;
        ticks.push({ y: yFor(seconds), label: this.formatSeconds(seconds) });
      }

      return {
        width: w,
        height: h,
        padding: pad,
        innerW,
        innerH,
        linePath,
        points,
        ageGuides,
        standardLines,
        illinoisLines,
        goalLine,
        yTicks: ticks,
        xAxisLabel: haveDates ? `${this.formatDate(swims[0].meet_date)} → ${this.formatDate(swims[swims.length - 1].meet_date)}` : "",
      };
    },

    pointShape(swim) {
      // Square for prelims, diamond for swim-off, circle for finals/other.
      if (swim.round_name === "Prelims") return "square";
      if (swim.round_name === "Swim-off") return "diamond";
      return "circle";
    },

    pointTooltip(swim) {
      const parts = [
        swim.meet_name || "Meet",
        this.formatDate(swim.meet_date),
        swim.time_text,
      ];
      if (swim.round_name) parts.push(swim.round_name);
      if (swim.swimmer_age) parts.push(`age ${swim.swimmer_age}`);
      if (swim.is_pb) parts.push("PB");
      return parts.filter(Boolean).join(" · ");
    },
  }));
});
