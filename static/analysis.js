SwimLib.registerComponents(() => {
  Alpine.data("analysisPanel", () => ({
    open: false,
    swimmerId: null,
    swimmerName: "",
    ageGroups: [],
    rosterKey: "",
    loading: false,
    error: "",
    payload: null,
    payloadAbortController: null,
    payloadRequestId: 0,
    selectedEventKey: "",     // "<event_name>|<course>"
    goalText: "",
    goalSeconds: null,
    hoverPoint: null,         // { swim, screenX, screenY } for tooltip

    init() {
      this.openAnalysisListener = (event) => {
        const detail = event.detail || {};
        this.openFor(detail.swimmerId, detail.swimmerName, detail.eventName, detail.course, detail.ageGroups, detail.rosterKey);
      };
      window.addEventListener("swimresults:open-analysis", this.openAnalysisListener);
    },

    destroy() {
      this.close();
      if (this.openAnalysisListener) {
        window.removeEventListener("swimresults:open-analysis", this.openAnalysisListener);
      }
      this.payloadAbortController?.abort();
      this.payloadRequestId += 1;
    },

    eventKey(eventName, course) {
      return `${eventName || ""}|${course || ""}`;
    },

    eventLabel(entry) {
      if (!entry) return "";
      return `${entry.event_name} · ${entry.course_label} (${entry.swim_count})`;
    },

    async openFor(swimmerId, swimmerName, eventName = "", course = "", ageGroups = [], rosterKey = "") {
      this.swimmerId = swimmerId;
      this.rosterKey = rosterKey || "";
      this.swimmerName = swimmerName || "";
      this.ageGroups = Array.isArray(ageGroups) ? [...new Set(ageGroups.map(String))] : [];
      this.error = "";
      this.payload = null;
      this.goalText = "";
      this.goalSeconds = null;
      this.open = true;
      this.$nextTick(() => { if (!this.$refs.dialog.open) this.$refs.dialog.showModal(); });
      await this.loadPayload(eventName, course);
    },

    close() {
      this.open = false;
      if (this.$refs.dialog?.open) this.$refs.dialog.close();
    },

    async loadPayload(eventName, course) {
      if (!this.swimmerId) return;
      const requestId = ++this.payloadRequestId;
      this.payloadAbortController?.abort();
      const controller = new AbortController();
      this.payloadAbortController = controller;
      this.loading = true;
      this.error = "";
      this.hoverPoint = null;
      try {
        const params = new URLSearchParams();
        if (eventName) params.set("event_name", eventName);
        if (course) params.set("course", course);
        for (const ageGroup of this.ageGroups) params.append("age_group", ageGroup);
        if (this.rosterKey) params.set("roster_key", this.rosterKey);
        params.set("include", "history,standards");
        const path = `/api/v1/athletes/${this.swimmerId}?${params}`;
        const data = await SwimLib.fetchJson(
          SwimLib.clubUrl(path),
          { signal: controller.signal },
        );
        if (requestId !== this.payloadRequestId) return;
        this.payload = data.history;
        let best = Infinity;
        for (const swim of this.payload.swims) {
          swim.is_pb = Number.isFinite(swim.time_seconds) && swim.time_seconds < best;
          if (swim.is_pb) best = swim.time_seconds;
        }
        const sel = this.payload?.selection;
        // Wait for x-for to mount the new <option> list before assigning
        // x-model — otherwise the browser's native <select> falls back to
        // showing the first option since our value matches nothing yet.
        await this.$nextTick();
        if (requestId !== this.payloadRequestId) return;
        this.selectedEventKey = sel ? this.eventKey(sel.event_name, sel.course) : "";
      } catch (err) {
        if (requestId !== this.payloadRequestId || err?.name === "AbortError") return;
        this.error = err.message || "Failed to load analysis.";
      } finally {
        if (requestId === this.payloadRequestId) {
          this.loading = false;
          if (this.payloadAbortController === controller) this.payloadAbortController = null;
        }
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

    isPbSwim(swim) {
      const pb = this.pbSeconds;
      if (pb === null) return false;
      return Number(swim.time_seconds) === pb;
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
    chartHeight() { return 380; },
    // Padding leaves room for: rotated y-axis title + tick labels on the
    // left, the standards / cuts / goal labels on the right, and the
    // x-axis tick labels + axis title on the bottom.
    chartPadding() { return { top: 16, right: 80, bottom: 60, left: 76 }; },

    get chartData() {
      const swims = (this.payload?.swims || []).filter((s) => s.time_seconds !== null);
      if (!swims.length) return null;

      const standards = this.payload?.national_standards || [];
      const cuts = this.payload?.illinois_cuts || {};
      const goal = this.goalSeconds;

      // Y range: scaled to swim times only; reference lines (standards,
      // cuts, goal) are drawn only when they fall inside this range.
      const swimYs = swims.map((s) => s.time_seconds);
      const yMinRaw = Math.min(...swimYs);
      const yMaxRaw = Math.max(...swimYs);
      // Keep the band tight around the actual swim spread so a 0.25s
      // difference is visually obvious; only fall back to a 0.1s minimum
      // when every swim is at the same time.
      const yPad = Math.max(0.1, (yMaxRaw - yMinRaw) * 0.15);
      const yMin = Math.max(0, yMinRaw - yPad);
      const yMax = yMaxRaw + yPad;
      const inYRange = (seconds) => seconds >= yMin && seconds <= yMax;

      // X: time-since-first-swim in milliseconds, fall back to index when
      // dates are missing or all swims happened on the same day.
      const dateValues = swims.map((s) => Date.parse(s.meet_date || ""));
      const allDatesFinite = dateValues.every((v) => Number.isFinite(v));
      const dateMin = allDatesFinite ? Math.min(...dateValues) : null;
      const dateMax = allDatesFinite ? Math.max(...dateValues) : null;
      const haveDateRange = dateMin !== null && dateMax !== null && dateMax > dateMin;
      const xMin = haveDateRange ? dateMin : 0;
      const xMax = haveDateRange ? dateMax : Math.max(swims.length - 1, 1);
      const xRange = Math.max(1, xMax - xMin);

      const pad = this.chartPadding();
      const w = this.chartWidth();
      const h = this.chartHeight();
      const innerW = w - pad.left - pad.right;
      const innerH = h - pad.top - pad.bottom;

      const xFor = (idx) => {
        const value = haveDateRange ? dateValues[idx] : idx;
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

      const standardLines = standards
        .filter((std) => inYRange(std.seconds))
        .map((std) => ({
          label: std.label,
          seconds: std.seconds,
          time: std.time,
          y: yFor(std.seconds),
          cssClass: SwimLib.standardClass(std.label),
          appearance: std.appearance || null,
        }));

      const illinoisLines = [];
      if (cuts.regional && inYRange(cuts.regional.seconds)) {
        illinoisLines.push({
          label: `${cuts.regional.label || 'Regionals'} ${cuts.illinois_age_label || ""}`.trim(),
          appearance: cuts.regional.appearance || null,
          seconds: cuts.regional.seconds,
          time: cuts.regional.time,
          y: yFor(cuts.regional.seconds),
          cssClass: "cutoff-regional",
        });
      }
      if (cuts.age_group && inYRange(cuts.age_group.seconds)) {
        illinoisLines.push({
          label: `${cuts.age_group.label || 'Age Groups'} ${cuts.illinois_age_label || ""}`.trim(),
          appearance: cuts.age_group.appearance || null,
          seconds: cuts.age_group.seconds,
          time: cuts.age_group.time,
          y: yFor(cuts.age_group.seconds),
          cssClass: "cutoff-age-group",
        });
      }
      for (const cut of (cuts.senior || [])) {
        if (!inYRange(cut.seconds)) continue;
        illinoisLines.push({
          label: cut.label,
          appearance: cut.appearance || null,
          seconds: cut.seconds,
          time: cut.time,
          y: yFor(cut.seconds),
          cssClass: cut.css_class || "cutoff-age-group",
        });
      }

      const goalLine = goal !== null && inYRange(goal)
        ? { y: yFor(goal), seconds: goal, time: this.formatSeconds(goal) }
        : null;

      const linePath = points.map((p, i) => `${i === 0 ? "M" : "L"} ${p.cx.toFixed(1)} ${p.cy.toFixed(1)}`).join(" ");

      // Y-axis tick labels: 4 ticks across [yMin, yMax].
      const yTicks = [];
      for (let i = 0; i <= 3; i += 1) {
        const seconds = yMin + ((yMax - yMin) * i) / 3;
        yTicks.push({ y: yFor(seconds), label: this.formatSeconds(seconds) });
      }

      // X-axis tick labels: when we have a real date range, sample 3-4
      // evenly-spaced dates; otherwise fall back to per-point labels.
      const xTicks = [];
      if (haveDateRange) {
        const tickCount = Math.min(4, Math.max(2, swims.length));
        for (let i = 0; i < tickCount; i += 1) {
          const ts = xMin + ((xMax - xMin) * i) / (tickCount - 1);
          const x = pad.left + ((ts - xMin) / xRange) * innerW;
          xTicks.push({
            x,
            label: this.formatDate(new Date(ts).toISOString().slice(0, 10)),
          });
        }
      } else {
        points.forEach((p) => {
          xTicks.push({ x: p.cx, label: this.formatDate(p.meet_date) });
        });
      }

      // Axis titles: "Time" (rotated) on the y-axis, "Date" centered
      // below the x-axis tick row.
      const yAxisTitle = {
        x: 16,
        y: pad.top + innerH / 2,
        label: "Time",
      };
      const xAxisTitle = {
        x: pad.left + innerW / 2,
        y: h - 6,
        label: "Date",
      };

      // Alpine's `<template x-for>` inside an `<svg>` doesn't render
      // because <template> is parsed in the HTML namespace, so cloned
      // children aren't real SVG nodes. We pre-build the dynamic SVG as
      // strings and inject them via x-html on a parent `<g>` (innerHTML
      // on an SVG element parses children in the SVG namespace).
      const esc = (value) =>
        String(value ?? "")
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");

      const innerRight = pad.left + innerW;
      const innerBottom = pad.top + innerH;

      const yTicksSvg = yTicks
        .map(
          (t) =>
            `<line class="analysis-grid" x1="${pad.left}" x2="${innerRight}" y1="${t.y.toFixed(1)}" y2="${t.y.toFixed(1)}"/>` +
            `<text class="analysis-axis-label" text-anchor="end" x="${pad.left - 6}" y="${(t.y + 3).toFixed(1)}">${esc(t.label)}</text>`,
        )
        .join("");

      const xTicksSvg = xTicks
        .map(
          (t) =>
            `<line class="analysis-grid" x1="${t.x.toFixed(1)}" x2="${t.x.toFixed(1)}" y1="${innerBottom}" y2="${innerBottom + 4}"/>` +
            `<text class="analysis-axis-label" text-anchor="middle" x="${t.x.toFixed(1)}" y="${innerBottom + 16}">${esc(t.label)}</text>`,
        )
        .join("");

      const standardsSvg = standardLines
        .map(
          (line) =>
            `<line class="analysis-standard-line ${esc(line.cssClass)}" style="${esc(SwimLib.achievementStyle(line.appearance, 'chart'))}" x1="${pad.left}" x2="${innerRight}" y1="${line.y.toFixed(1)}" y2="${line.y.toFixed(1)}"/>` +
            `<text class="analysis-axis-label analysis-standard-label ${esc(line.cssClass)}" style="${esc(SwimLib.achievementStyle(line.appearance, 'chart'))}" x="${innerRight + 4}" y="${(line.y + 3).toFixed(1)}">${esc(line.label)}</text>`,
        )
        .join("");

      const illinoisSvg = illinoisLines
        .map(
          (line) =>
            `<line class="analysis-standard-line analysis-il-line ${esc(line.cssClass)}" style="${esc(SwimLib.achievementStyle(line.appearance, 'chart'))}" x1="${pad.left}" x2="${innerRight}" y1="${line.y.toFixed(1)}" y2="${line.y.toFixed(1)}"/>` +
            `<text class="analysis-axis-label analysis-standard-label ${esc(line.cssClass)}" style="${esc(SwimLib.achievementStyle(line.appearance, 'chart'))}" x="${innerRight + 4}" y="${(line.y + 3).toFixed(1)}">${esc(line.label)}</text>`,
        )
        .join("");

      const ageGuidesSvg = ageGuides
        .map(
          (g) =>
            `<line class="analysis-age-guide" x1="${g.x.toFixed(1)}" x2="${g.x.toFixed(1)}" y1="${pad.top}" y2="${innerBottom}"/>` +
            `<text class="analysis-axis-label analysis-age-label" x="${(g.x + 2).toFixed(1)}" y="${pad.top + 12}">→ ${esc(g.to)}</text>`,
        )
        .join("");

      const pbSecondsValue = this.pbSeconds;
      const goalLineSvg = goalLine
        ? `<line class="analysis-goal-line" x1="${pad.left}" x2="${innerRight}" y1="${goalLine.y.toFixed(1)}" y2="${goalLine.y.toFixed(1)}"/>` +
          `<text class="analysis-axis-label analysis-goal-label" x="${innerRight + 4}" y="${(goalLine.y + 3).toFixed(1)}">Goal ${esc(goalLine.time || "")}</text>`
        : "";

      // Uniform filled dots — accent for a regular swim, gold for the
      // absolute PB. The new analysis CSS targets `.point` / `.point-pb`
      // for the fill colors. Round (Prelims / Finals / Swim-off) is
      // surfaced through the hover tooltip rather than the marker shape.
      const pointsSvg = points
        .map((p) => {
          const isPb = pbSecondsValue !== null && Number(p.time_seconds) === pbSecondsValue;
          const cls = isPb ? "point point-pb" : "point";
          const radius = isPb ? 4.5 : 3.5;
          const tooltip = esc(this.pointTooltip(p));
          return `<circle class="${cls}" cx="${p.cx.toFixed(1)}" cy="${p.cy.toFixed(1)}" r="${radius}"><title>${tooltip}</title></circle>`;
        })
        .join("");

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
        yTicks,
        xTicks,
        yAxisTitle,
        xAxisTitle,
        yTicksSvg,
        xTicksSvg,
        standardsSvg,
        illinoisSvg,
        ageGuidesSvg,
        goalLineSvg,
        pointsSvg,
      };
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

    onChartMove(event) {
      const data = this.chartData;
      if (!data || !data.points?.length) return;
      const svg = event.currentTarget;
      const rect = svg.getBoundingClientRect();
      // Translate cursor position from screen pixels to viewBox units.
      const scaleX = data.width / rect.width;
      const scaleY = data.height / rect.height;
      const vx = (event.clientX - rect.left) * scaleX;
      const vy = (event.clientY - rect.top) * scaleY;
      let nearest = null;
      let bestDist = Infinity;
      for (const p of data.points) {
        const dx = p.cx - vx;
        const dy = p.cy - vy;
        const dist = dx * dx + dy * dy;
        if (dist < bestDist) {
          bestDist = dist;
          nearest = p;
        }
      }
      if (!nearest) return;
      this.hoverPoint = {
        swim: nearest,
        // Anchor tooltip at the point's screen position so it tracks the
        // marker even as the chart resizes.
        screenX: rect.left + nearest.cx / scaleX,
        screenY: rect.top + nearest.cy / scaleY,
      };
    },

    onChartLeave() {
      this.hoverPoint = null;
    },

    hoverRingSvg() {
      const hp = this.hoverPoint;
      if (!hp?.swim) return "";
      const cx = Number(hp.swim.cx).toFixed(1);
      const cy = Number(hp.swim.cy).toFixed(1);
      return `<circle class="analysis-hover-ring" cx="${cx}" cy="${cy}" r="9"/>`;
    },

    hoverTooltipStyle(tipEl) {
      // Position the floating tooltip above the hovered point, but clamp
      // its center horizontally so it never overflows the chart-wrap (the
      // last swim is always at the right edge of the plot, and without
      // clamping the tooltip would spill past the analysis pane).
      if (!this.hoverPoint || !tipEl) return "";
      const wrap = tipEl.parentElement;
      if (!wrap) return "";
      const wrapRect = wrap.getBoundingClientRect();
      // Use the rendered tooltip width when available; fall back to a
      // reasonable estimate for the very first frame.
      const tipWidth = tipEl.offsetWidth || 240;
      const half = tipWidth / 2;
      const margin = 6;
      const rawX = this.hoverPoint.screenX - wrapRect.left;
      const minX = half + margin;
      const maxX = wrapRect.width - half - margin;
      const clampedX = Math.max(minX, Math.min(maxX, rawX));
      const localY = this.hoverPoint.screenY - wrapRect.top;
      return `left:${clampedX}px;top:${localY}px;`;
    },

    hoverTooltipLines() {
      if (!this.hoverPoint?.swim) return [];
      const s = this.hoverPoint.swim;
      const lines = [];
      // First line carries the time and the PB pill. Use isPbSwim() (only
      // the absolute fastest) — the chart's `is_pb` flags every cumulative
      // milestone, which would mark every early swim as PB too.
      lines.push({ kind: "time", text: s.time_text, isPb: this.isPbSwim(s) });
      lines.push({ kind: "date", text: this.formatDate(s.meet_date) });
      if (s.meet_name) lines.push({ kind: "meet", text: s.meet_name });
      const meta = [];
      if (s.round_name) meta.push(s.round_name);
      if (s.swimmer_age) meta.push(`age ${s.swimmer_age}`);
      if (meta.length) lines.push({ kind: "meta", text: meta.join(" · ") });
      return lines;
    },
  }));
});
