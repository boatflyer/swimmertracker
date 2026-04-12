const state = {
  nationalStandards: new Map(),
  options: null,
  spreadsheet: null,
  selectedCell: { row: 0, col: 0 },
  wrapListenersBound: false,
  pendingRequestId: 0,
};

const elements = {
  page: document.body,
  season: document.getElementById("sheet-season"),
  gender: document.getElementById("sheet-gender"),
  ageGroup: document.getElementById("sheet-age-group"),
  form: document.getElementById("sheet-filters"),
  title: document.getElementById("sheet-title"),
  meta: document.getElementById("sheet-meta"),
  athleteCount: document.getElementById("sheet-athlete-count"),
  eventCount: document.getElementById("sheet-event-count"),
  course: document.getElementById("sheet-course"),
  empty: document.getElementById("sheet-empty"),
  wrap: document.getElementById("sheet-wrap"),
  head: document.getElementById("sheet-head"),
  body: document.getElementById("sheet-body"),
};

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

async function fetchJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }
  return response.json();
}

function standardsKey(ageGroup, gender, event, course) {
  return [ageGroup || "", gender || "", event || "", course || ""].join("|");
}

function loadNationalStandardsMap(rows) {
  state.nationalStandards = new Map(
    (rows || []).map((row) => [standardsKey(row.age_group, row.gender, row.event, row.course), row.standards || []]),
  );
}

function swimmerGenderLabel(gender) {
  if (gender === "M") {
    return "Male";
  }
  if (gender === "F") {
    return "Female";
  }
  return null;
}

function ageGroupForAge(age) {
  if (age === null || age === undefined || age === "") {
    return null;
  }
  const numericAge = Number(age);
  if (Number.isNaN(numericAge)) {
    return null;
  }
  if (numericAge <= 10) {
    return "10 & under";
  }
  if (numericAge <= 12) {
    return "11-12";
  }
  if (numericAge <= 14) {
    return "13-14";
  }
  if (numericAge <= 16) {
    return "15-16";
  }
  return "17-18";
}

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

function classifyCell(cell, event, gender, ageGroup) {
  const timeSeconds = parseCellSeconds(cell);
  if (!ageGroup || !gender || !event || timeSeconds === null) {
    return { label: null, className: "standard-none", emphasisClass: "" };
  }
  const key = standardsKey(ageGroup, swimmerGenderLabel(gender), event, "SCY");
  const candidates = state.nationalStandards.get(key) || [];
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
}

function formatTimeCell(cell) {
  if (!cell) {
    return "";
  }
  const secondsValue = parseCellSeconds(cell);
  if (secondsValue !== null) {
    const minutes = Math.floor(secondsValue / 60);
    const seconds = secondsValue - minutes * 60;
    if (minutes > 0) {
      return `${minutes}:${seconds.toFixed(2).padStart(5, "0")}`;
    }
    return seconds.toFixed(2);
  }
  return String(cell.time_text || "");
}

function formatMeetLabel(meet) {
  if (!meet.meet_date) {
    return meet.meet_name || "Meet";
  }
  const match = String(meet.meet_date).match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) {
    return `${meet.meet_name || "Meet"} ${meet.meet_date}`;
  }
  return `${meet.meet_name || "Meet"} ${match[2]}/${match[3]}/${match[1].slice(-2)}`;
}

function populateSelect(select, rows, valueKey = "value", labelKey = "label") {
  select.innerHTML = rows
    .map((row) => `<option value="${escapeHtml(row[valueKey])}">${escapeHtml(row[labelKey])}</option>`)
    .join("");
}

function populateSelectWithPlaceholder(
  select,
  rows,
  {
    valueKey = "value",
    labelKey = "label",
    placeholderValue = "",
    placeholderLabel = "Select...",
  } = {},
) {
  select.innerHTML =
    `<option value="${escapeHtml(placeholderValue)}">${escapeHtml(placeholderLabel)}</option>` +
    rows.map((row) => `<option value="${escapeHtml(row[valueKey])}">${escapeHtml(row[labelKey])}</option>`).join("");
  select.value = placeholderValue;
}

function hasCompleteFilters() {
  return Boolean(elements.season.value && elements.gender.value && elements.ageGroup.value);
}

async function loadOptions() {
  const [options, standards] = await Promise.all([
    fetchJson("/api/spreadsheet/options"),
    fetchJson("/api/national-standards"),
  ]);
  state.options = options;
  loadNationalStandardsMap(standards.standards);

  populateSelectWithPlaceholder(elements.season, options.seasons, {
    valueKey: "id",
    labelKey: "label",
    placeholderLabel: "Select season",
  });
  populateSelectWithPlaceholder(elements.gender, options.genders, {
    placeholderLabel: "Select gender",
  });
  populateSelectWithPlaceholder(
    elements.ageGroup,
    options.age_groups.map((ageGroup) => ({ value: ageGroup, label: ageGroup })),
    { placeholderLabel: "Select age group" },
  );
}

function spreadsheetQuery() {
  const params = new URLSearchParams({
    season_id: elements.season.value,
    gender: elements.gender.value,
    age_group: elements.ageGroup.value,
  });
  return `/api/spreadsheet?${params.toString()}`;
}

function setImmersiveMode(enabled) {
  elements.page.classList.toggle("sheet-immersive", Boolean(enabled));
}

function syncImmersiveModeFromScroll() {
  setImmersiveMode(elements.wrap.scrollTop > 1 || elements.wrap.scrollLeft > 1);
}

function spreadsheetCells() {
  return Array.from(elements.body.querySelectorAll("td[data-row-index][data-col-index]"));
}

function spreadsheetCell(row, col) {
  return elements.body.querySelector(`td[data-row-index="${row}"][data-col-index="${col}"]`);
}

function clearSelectedCell() {
  spreadsheetCells().forEach((cell) => cell.classList.remove("sheet-selected-cell"));
}

function selectCell(row, col, { focusWrap = false, scroll = true } = {}) {
  const cell = spreadsheetCell(row, col);
  if (!cell) {
    return;
  }
  state.selectedCell = { row, col };
  clearSelectedCell();
  cell.classList.add("sheet-selected-cell");
  if (focusWrap) {
    elements.wrap.focus();
  }
  if (scroll) {
    cell.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
}

function bindSpreadsheetInteractions() {
  const cells = spreadsheetCells();
  cells.forEach((cell) => {
    cell.addEventListener("click", () => {
      selectCell(Number(cell.dataset.rowIndex), Number(cell.dataset.colIndex), { focusWrap: true });
    });
  });
  if (!spreadsheetCell(state.selectedCell.row, state.selectedCell.col) && cells.length) {
    state.selectedCell = {
      row: Number(cells[0].dataset.rowIndex),
      col: Number(cells[0].dataset.colIndex),
    };
  }
  selectCell(state.selectedCell.row, state.selectedCell.col, { scroll: false });
  if (!state.wrapListenersBound) {
    elements.wrap.addEventListener(
      "scroll",
      syncImmersiveModeFromScroll,
      { passive: true },
    );
    elements.wrap.addEventListener(
      "wheel",
      (event) => {
        if (event.deltaY < 0 && elements.wrap.scrollTop <= 1 && elements.wrap.scrollLeft <= 1) {
          setImmersiveMode(false);
          return;
        }
        if (event.deltaY !== 0 || event.deltaX !== 0) {
          setImmersiveMode(true);
        }
      },
      { passive: true },
    );
    elements.wrap.addEventListener(
      "touchstart",
      () => {
        setImmersiveMode(true);
      },
      { passive: true },
    );
    state.wrapListenersBound = true;
  }
  syncImmersiveModeFromScroll();
}

function handleSpreadsheetKeydown(event) {
  if (elements.wrap.classList.contains("hidden")) {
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
  let nextRow = state.selectedCell.row + rowDelta;
  let nextCol = state.selectedCell.col + colDelta;
  while (nextRow >= 0 && nextCol >= 0) {
    const candidate = spreadsheetCell(nextRow, nextCol);
    if (candidate) {
      event.preventDefault();
      selectCell(nextRow, nextCol, { focusWrap: true });
      return;
    }
    if (rowDelta !== 0) {
      nextRow += rowDelta;
    } else if (colDelta !== 0) {
      nextCol += colDelta;
    } else {
      break;
    }
  }
}

function renderSpreadsheet() {
  const sheet = state.spreadsheet;
  if (!sheet || !sheet.columns.length) {
    setImmersiveMode(false);
    elements.empty.classList.remove("hidden");
    elements.wrap.classList.add("hidden");
    elements.title.textContent = "Spreadsheet";
    elements.meta.textContent = "Choose season, gender, and age group to view a sheet.";
    elements.athleteCount.textContent = "0";
    elements.eventCount.textContent = "0";
    elements.course.textContent = "SCY";
    return;
  }

  elements.empty.classList.add("hidden");
  elements.wrap.classList.remove("hidden");
  elements.title.textContent = `${sheet.filters.age_group} ${sheet.filters.gender === "M" ? "Boys" : "Girls"} ${sheet.filters.season_label}`;
  elements.meta.textContent = `${sheet.filters.course} sheet across ${sheet.athletes.length} swimmers and the filtered FMC meet calendar`;
  elements.athleteCount.textContent = String(sheet.athletes.length);
  elements.eventCount.textContent = String(sheet.columns.length);
  elements.course.textContent = sheet.filters.course;

  elements.head.innerHTML = `
    <tr>
      <th class="sticky-col-1">Athlete</th>
      <th class="sticky-col-2">Row</th>
      ${sheet.columns.map((event) => `<th>${escapeHtml(event)}</th>`).join("")}
    </tr>
  `;

  const bodyRows = [];
  let rowIndex = 0;
  const cellMarkup = (cell, className = "sheet-time") =>
    `<td data-row-index="${rowIndex}" data-col-index="${cellMarkup.columnIndex++}" class="${escapeHtml(className)}">${escapeHtml(formatTimeCell(cell))}</td>`;
  for (const standardRow of sheet.standard_rows) {
    cellMarkup.columnIndex = 0;
    bodyRows.push(`
      <tr class="sheet-standard-row">
        <th class="sticky-col-1"></th>
        <th class="sticky-col-2 sheet-label-standard ${escapeHtml(`standard-${standardRow.label.toLowerCase()}`)}">${escapeHtml(standardRow.label)}</th>
        ${sheet.columns
          .map((event) => cellMarkup({ time_text: standardRow.cells[event] || "" }, `sheet-time ${escapeHtml(`standard-${standardRow.label.toLowerCase()}`)}`))
          .join("")}
      </tr>
    `);
    rowIndex += 1;
  }

  for (const cutRow of sheet.top_cut_rows || []) {
    cellMarkup.columnIndex = 0;
    bodyRows.push(`
      <tr class="sheet-cut-row ${escapeHtml(cutRow.style || "")}">
        <th class="sticky-col-1"></th>
        <th class="sticky-col-2 sheet-cut-label">${escapeHtml(cutRow.label)}</th>
        ${sheet.columns
          .map((event) => cellMarkup({ time_text: cutRow.cells[event] || "" }, `sheet-time ${escapeHtml(cutRow.style || "")}`))
          .join("")}
      </tr>
    `);
    rowIndex += 1;
  }

  for (const athlete of sheet.athletes) {
    cellMarkup.columnIndex = 0;
    bodyRows.push(`
      <tr class="sheet-athlete-row">
        <th class="sticky-col-1 sheet-athlete-name">${escapeHtml(athlete.name)}</th>
        <th class="sticky-col-2 sheet-best-label">Season Best</th>
        ${sheet.columns
          .map((event) => {
            const cell = athlete.season_best[event] || null;
            const classification = classifyCell(cell, event, sheet.filters.gender, athlete.age_group);
            return cellMarkup(cell, `sheet-time ${escapeHtml(`${classification.className} ${classification.emphasisClass}`.trim())}`);
          })
          .join("")}
      </tr>
    `);
    rowIndex += 1;

    for (const meet of athlete.meets) {
      cellMarkup.columnIndex = 0;
      bodyRows.push(`
        <tr class="${meet.participated ? "sheet-meet-row" : "sheet-meet-row sheet-meet-row-inactive"}">
          <th class="sticky-col-1"></th>
          <th class="sticky-col-2 sheet-meet-label">${escapeHtml(formatMeetLabel(meet))}</th>
          ${sheet.columns
            .map((event) => {
              const cell = meet.cells[event] || null;
              const classification = classifyCell(cell, event, sheet.filters.gender, athlete.age_group);
              return cellMarkup(cell, cell ? `sheet-time ${escapeHtml(`${classification.className} ${classification.emphasisClass}`.trim())}` : "sheet-empty-cell");
            })
            .join("")}
        </tr>
      `);
      rowIndex += 1;
    }
  }

  elements.body.innerHTML = bodyRows.join("");
  bindSpreadsheetInteractions();
}

async function loadSpreadsheet() {
  if (!hasCompleteFilters()) {
    state.spreadsheet = null;
    renderSpreadsheet();
    return;
  }

  const requestId = ++state.pendingRequestId;
  try {
    const payload = await fetchJson(spreadsheetQuery());
    if (requestId !== state.pendingRequestId) {
      return;
    }
    state.spreadsheet = payload;
    renderSpreadsheet();
  } catch (error) {
    if (requestId !== state.pendingRequestId) {
      return;
    }
    state.spreadsheet = null;
    renderSpreadsheet();
    elements.empty.innerHTML = `<h2>Error Loading Sheet</h2><p>${error.message}</p>`;
    elements.empty.classList.remove("hidden");
    elements.wrap.classList.add("hidden");
    console.error(error);
  }
}

elements.form.addEventListener("submit", (event) => {
  event.preventDefault();
  void loadSpreadsheet();
});

elements.season.addEventListener("change", () => {
  void loadSpreadsheet();
});

elements.gender.addEventListener("change", () => {
  void loadSpreadsheet();
});

elements.ageGroup.addEventListener("change", () => {
  void loadSpreadsheet();
});

window.addEventListener("keydown", handleSpreadsheetKeydown);

void (async () => {
  await loadOptions();
  renderSpreadsheet();
})();
