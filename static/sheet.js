function parseCellSeconds(cell) {
  if (!cell) {
    return null;
  }
  const numericSeconds = Number(cell.time_seconds);
  if (!Number.isNaN(numericSeconds) && numericSeconds > 0) {
    return numericSeconds;
  }
  const raw = String(cell.time_text || "").trim();
  if (!raw) {
    return null;
  }
  const parsed = Number(raw);
  if (!Number.isNaN(parsed) && parsed > 0) {
    return parsed;
  }
  return null;
}

function formatTimeCell(cell) {
  if (!cell) {
    return "";
  }
  const secondsValue = parseCellSeconds(cell);
  if (secondsValue !== null) {
    return SwimLib.formatTime({ time_seconds: secondsValue });
  }
  return String(cell.time_text || "");
}

function formatMeetLabel(meet) {
  if (!meet.meet_date) {
    return meet.meet_name || "Meet";
  }
  return `${meet.meet_name || "Meet"} ${SwimLib.formatDate(meet.meet_date)}`;
}

document.addEventListener("alpine:init", () => {
  Alpine.data("spreadsheetApp", () => ({
    options: null,
    season: "",
    gender: "",
    ageGroup: "",

    sheet: null,
    loading: false,
    error: null,

    immersive: false,
    fixedPaneCollapsed: false,
    selectedCell: { row: 0, col: 0 },
    wrapListenersBound: false,
    pendingRequestId: 0,
    fixedPaneStorageKey: "swimresults.sheetFixedPaneCollapsed",

    async init() {
      this.onKeydown = this.handleKeydown.bind(this);
      window.addEventListener("keydown", this.onKeydown);

      try {
        const [optionsPayload, standardsPayload] = await Promise.all([
          SwimLib.fetchJson("/api/spreadsheet/options"),
          SwimLib.fetchJson("/api/national-standards"),
        ]);
        this.options = optionsPayload;
        SwimLib.loadStandards(standardsPayload.standards);
      } catch (err) {
        this.error = `Error loading spreadsheet options: ${err.message}`;
      }

      try {
        this.fixedPaneCollapsed = window.localStorage.getItem(this.fixedPaneStorageKey) === "1";
      } catch (error) {
        this.fixedPaneCollapsed = false;
      }
    },

    destroy() {
      if (this.onKeydown) {
        window.removeEventListener("keydown", this.onKeydown);
      }
      this.setImmersiveMode(false);
    },

    get hasFilters() {
      return Boolean(this.season && this.gender && this.ageGroup);
    },

    get title() {
      if (!this.sheet) {
        return "Spreadsheet";
      }
      const filters = this.sheet.filters || {};
      return `${filters.age_group} ${filters.gender === "M" ? "Boys" : "Girls"} ${filters.season_label}`;
    },

    get meta() {
      if (!this.sheet) {
        return "Choose season, gender, and age group to view a sheet.";
      }
      const filters = this.sheet.filters || {};
      const athletes = Array.isArray(this.sheet.athletes) ? this.sheet.athletes : [];
      return `${filters.course || "SCY"} sheet across ${athletes.length} swimmers and the filtered FMC meet calendar`;
    },

    get athleteCount() {
      if (!this.sheet || !Array.isArray(this.sheet.athletes)) {
        return 0;
      }
      return this.sheet.athletes.length;
    },

    get eventCount() {
      if (!this.sheet || !Array.isArray(this.sheet.columns)) {
        return 0;
      }
      return this.sheet.columns.length;
    },

    get course() {
      return this.sheet?.filters?.course || "SCY";
    },

    normalizeSheetPayload(payload) {
      if (!payload || typeof payload !== "object") {
        return null;
      }
      const filters = payload.filters && typeof payload.filters === "object" ? payload.filters : {};
      return {
        filters: {
          season_id: filters.season_id ?? null,
          season_label: String(filters.season_label || ""),
          gender: String(filters.gender || ""),
          age_group: String(filters.age_group || ""),
          course: String(filters.course || "SCY"),
        },
        columns: Array.isArray(payload.columns) ? payload.columns : [],
        standard_rows: Array.isArray(payload.standard_rows) ? payload.standard_rows : [],
        top_cut_rows: Array.isArray(payload.top_cut_rows) ? payload.top_cut_rows : [],
        athletes: Array.isArray(payload.athletes) ? payload.athletes : [],
      };
    },

    classifyCell(cell, event, gender, ageGroup) {
      const timeSeconds = parseCellSeconds(cell);
      const genderLabel = gender === "M" ? "Male" : gender === "F" ? "Female" : null;
      if (!ageGroup || !genderLabel || !event || timeSeconds === null) {
        return { label: null, className: "standard-none", emphasisClass: "" };
      }
      const key = [ageGroup, genderLabel, event, "SCY"].join("|");
      const candidates = SwimLib.standardsMap.get(key) || [];
      const match = candidates.find((candidate) => timeSeconds <= Number(candidate.seconds));
      const label = match ? match.label : null;
      const emphasisClasses = [];
      if (cell?.regional_qualified) {
        emphasisClasses.push("cell-regional");
      }
      if (cell?.age_group_qualified) {
        emphasisClasses.push("cell-age-group");
      }
      return {
        label,
        className: `standard-${String(label || "none").toLowerCase()}`,
        emphasisClass: emphasisClasses.join(" "),
      };
    },

    async generate() {
      if (!this.hasFilters) {
        this.sheet = null;
        this.error = null;
        this.setImmersiveMode(false);
        this.$nextTick(() => this.renderTable());
        return;
      }

      const requestId = ++this.pendingRequestId;
      this.loading = true;
      this.error = null;

      try {
        const params = new URLSearchParams({
          season_id: this.season,
          gender: this.gender,
          age_group: this.ageGroup,
        });
        const payload = await SwimLib.fetchJson(`/api/spreadsheet?${params.toString()}`);
        if (requestId !== this.pendingRequestId) {
          return;
        }
        this.sheet = this.normalizeSheetPayload(payload);
        this.$nextTick(() => this.renderTable());
      } catch (err) {
        if (requestId !== this.pendingRequestId) {
          return;
        }
        this.sheet = null;
        this.error = `Error Loading Sheet: ${err.message}`;
        this.$nextTick(() => this.renderTable());
      } finally {
        if (requestId === this.pendingRequestId) {
          this.loading = false;
        }
      }
    },

    renderTable() {
      const tableHead = this.$refs.sheetHead;
      const tableBody = this.$refs.sheetBody;
      if (!tableHead || !tableBody) {
        return;
      }

      if (!this.sheet || !this.sheet.columns.length) {
        tableHead.innerHTML = "";
        tableBody.innerHTML = "";
        return;
      }

      const esc = SwimLib.escapeHtml;
      const sheet = this.sheet;
      const columns = Array.isArray(sheet.columns) ? sheet.columns : [];
      const standardRows = Array.isArray(sheet.standard_rows) ? sheet.standard_rows : [];
      const topCutRows = Array.isArray(sheet.top_cut_rows) ? sheet.top_cut_rows : [];
      const athletes = Array.isArray(sheet.athletes) ? sheet.athletes : [];

      tableHead.innerHTML = `
        <tr>
          <th class="sticky-col-1">Athlete</th>
          <th class="sticky-col-2">Row</th>
          ${columns.map((event) => `<th>${esc(event)}</th>`).join("")}
        </tr>
      `;

      const bodyRows = [];
      let rowIndex = 0;

      const cellMarkup = (cell, className = "sheet-time") => {
        const markup = `<td data-row-index="${rowIndex}" data-col-index="${cellMarkup.columnIndex}" class="${esc(className)}">${esc(formatTimeCell(cell))}</td>`;
        cellMarkup.columnIndex += 1;
        return markup;
      };

      for (const standardRow of standardRows) {
        cellMarkup.columnIndex = 0;
        const standardClass = `standard-${String(standardRow.label || "none").toLowerCase()}`;
        bodyRows.push(`
          <tr class="sheet-standard-row">
            <th class="sticky-col-1"></th>
            <th class="sticky-col-2 sheet-label-standard ${esc(standardClass)}">${esc(standardRow.label)}</th>
            ${columns
              .map((event) => cellMarkup({ time_text: standardRow.cells[event] || "" }, `sheet-time ${esc(standardClass)}`))
              .join("")}
          </tr>
        `);
        rowIndex += 1;
      }

      for (const cutRow of topCutRows) {
        cellMarkup.columnIndex = 0;
        bodyRows.push(`
          <tr class="sheet-cut-row ${esc(cutRow.style || "")}">
            <th class="sticky-col-1"></th>
            <th class="sticky-col-2 sheet-cut-label">${esc(cutRow.label)}</th>
            ${columns
              .map((event) => cellMarkup({ time_text: cutRow.cells[event] || "" }, `sheet-time ${esc(cutRow.style || "")}`))
              .join("")}
          </tr>
        `);
        rowIndex += 1;
      }

      for (const athlete of athletes) {
        cellMarkup.columnIndex = 0;
        const athleteName = athlete?.name || "Unknown athlete";
        const athleteAgeGroup = athlete?.age_group || "";
        const seasonBest = athlete && typeof athlete.season_best === "object" && athlete.season_best ? athlete.season_best : {};
        const meets = Array.isArray(athlete?.meets) ? athlete.meets : [];
        bodyRows.push(`
          <tr class="sheet-athlete-row">
            <th class="sticky-col-1 sheet-athlete-name">${esc(athleteName)}</th>
            <th class="sticky-col-2 sheet-best-label">Season Best</th>
            ${columns
              .map((event) => {
                const cell = seasonBest[event] || null;
                const classification = this.classifyCell(cell, event, sheet.filters.gender, athleteAgeGroup);
                return cellMarkup(cell, `sheet-time ${esc(`${classification.className} ${classification.emphasisClass}`.trim())}`);
              })
              .join("")}
          </tr>
        `);
        rowIndex += 1;

        for (const meet of meets) {
          cellMarkup.columnIndex = 0;
          const meetCells = meet && typeof meet.cells === "object" && meet.cells ? meet.cells : {};
          bodyRows.push(`
            <tr class="${meet.participated ? "sheet-meet-row" : "sheet-meet-row sheet-meet-row-inactive"}">
              <th class="sticky-col-1"></th>
              <th class="sticky-col-2 sheet-meet-label">${esc(formatMeetLabel(meet))}</th>
              ${columns
                .map((event) => {
                  const cell = meetCells[event] || null;
                  const classification = this.classifyCell(cell, event, sheet.filters.gender, athleteAgeGroup);
                  return cellMarkup(
                    cell,
                    cell ? `sheet-time ${esc(`${classification.className} ${classification.emphasisClass}`.trim())}` : "sheet-empty-cell",
                  );
                })
                .join("")}
            </tr>
          `);
          rowIndex += 1;
        }
      }

      tableBody.innerHTML = bodyRows.join("");
      this.bindSpreadsheetInteractions();
    },

    setImmersiveMode(enabled) {
      const nextValue = Boolean(enabled);
      if (this.immersive === nextValue) {
        return;
      }
      this.immersive = nextValue;
      document.body.classList.toggle("sheet-immersive", nextValue);
    },

    toggleFixedPane() {
      this.fixedPaneCollapsed = !this.fixedPaneCollapsed;
      try {
        window.localStorage.setItem(this.fixedPaneStorageKey, this.fixedPaneCollapsed ? "1" : "0");
      } catch (error) {
        /* Ignore localStorage failures. */
      }
    },

    spreadsheetCells() {
      return Array.from(this.$refs.sheetBody?.querySelectorAll("td[data-row-index][data-col-index]") || []);
    },

    spreadsheetCell(row, col) {
      return this.$refs.sheetBody?.querySelector(`td[data-row-index="${row}"][data-col-index="${col}"]`) || null;
    },

    clearSelectedCell() {
      this.spreadsheetCells().forEach((cell) => cell.classList.remove("sheet-selected-cell"));
    },

    selectCell(row, col, { focusWrap = false, scroll = true } = {}) {
      const cell = this.spreadsheetCell(row, col);
      if (!cell) {
        return;
      }
      this.selectedCell = { row, col };
      this.clearSelectedCell();
      cell.classList.add("sheet-selected-cell");
      if (focusWrap) {
        this.$refs.sheetWrap?.focus();
      }
      if (scroll) {
        cell.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
    },

    syncImmersiveModeFromScroll() {
      const wrap = this.$refs.sheetWrap;
      if (!wrap) {
        return;
      }
      this.setImmersiveMode(wrap.scrollTop > 1);
    },

    bindSpreadsheetInteractions() {
      const wrap = this.$refs.sheetWrap;
      if (!wrap) {
        return;
      }

      const cells = this.spreadsheetCells();
      for (const cell of cells) {
        cell.addEventListener("click", () => {
          this.selectCell(Number(cell.dataset.rowIndex), Number(cell.dataset.colIndex), { focusWrap: true });
        });
      }

      if (!this.spreadsheetCell(this.selectedCell.row, this.selectedCell.col) && cells.length) {
        this.selectedCell = {
          row: Number(cells[0].dataset.rowIndex),
          col: Number(cells[0].dataset.colIndex),
        };
      }
      this.selectCell(this.selectedCell.row, this.selectedCell.col, { scroll: false });

      if (!this.wrapListenersBound) {
        wrap.addEventListener("scroll", () => this.syncImmersiveModeFromScroll(), { passive: true });
        wrap.addEventListener(
          "wheel",
          (event) => {
            if (event.deltaY < 0 && wrap.scrollTop <= 1) {
              this.setImmersiveMode(false);
              return;
            }
            if (event.deltaY !== 0) {
              this.setImmersiveMode(true);
            }
          },
          { passive: true },
        );
        this.wrapListenersBound = true;
      }

      this.syncImmersiveModeFromScroll();
    },

    handleKeydown(event) {
      if (!this.sheet || !this.$refs.sheetWrap || this.$refs.sheetWrap.offsetParent === null) {
        return;
      }

      const target = event.target;
      if (target instanceof HTMLElement && ["INPUT", "SELECT", "TEXTAREA", "BUTTON"].includes(target.tagName)) {
        return;
      }

      const movement = {
        ArrowUp: [-1, 0],
        ArrowDown: [1, 0],
        ArrowLeft: [0, -1],
        ArrowRight: [0, 1],
      }[event.key];

      if (!movement) {
        return;
      }

      const [rowDelta, colDelta] = movement;
      const nextRow = this.selectedCell.row + rowDelta;
      const nextCol = this.selectedCell.col + colDelta;
      const maxRow = this.$refs.sheetBody ? this.$refs.sheetBody.querySelectorAll("tr").length - 1 : -1;
      const maxCol = (this.sheet?.columns?.length || 0) - 1;

      if (nextRow < 0 || nextCol < 0 || nextRow > maxRow || nextCol > maxCol) {
        return;
      }

      const candidate = this.spreadsheetCell(nextRow, nextCol);
      if (candidate) {
        event.preventDefault();
        this.selectCell(nextRow, nextCol, { focusWrap: true });
      }
    },
  }));
});
