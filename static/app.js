const state = {
  swimmers: [],
  selectedSwimmerId: null,
  detail: null,
  nationalStandards: new Map(),
};

const elements = {
  layout: document.querySelector(".layout"),
  swimmerCount: document.getElementById("swimmer-count"),
  swimmerList: document.getElementById("swimmer-list"),
  detailEmpty: document.getElementById("detail-empty"),
  detailView: document.getElementById("detail-view"),
  detailStatusLine: document.getElementById("detail-status-line"),
  detailName: document.getElementById("detail-name"),
  detailMeta: document.getElementById("detail-meta"),
  detailError: document.getElementById("detail-error"),
  summaryResults: document.getElementById("summary-results"),
  summaryEvents: document.getElementById("summary-events"),
  summaryMeets: document.getElementById("summary-meets"),
  resultsBody: document.getElementById("results-body"),
  search: document.getElementById("search"),
  gender: document.getElementById("gender"),
  ageGroup: document.getElementById("age-group"),
  eventSearch: document.getElementById("event-search"),
  courseFilter: document.getElementById("course-filter"),
  seasonFilter: document.getElementById("season-filter"),
  pbOnly: document.getElementById("pb-only"),
  mobileBack: document.getElementById("mobile-back"),
};

function isMobile() {
  return window.innerWidth <= 768;
}

function showMobileDetail() {
  if (elements.layout) {
    elements.layout.classList.add("detail-active");
  }
}

function hideMobileDetail() {
  if (elements.layout) {
    elements.layout.classList.remove("detail-active");
  }
}

function renderSkeletonCards(count = 5) {
  return Array.from({ length: count },
    () => `<div class="skeleton-card"><div class="skeleton-line"></div><div class="skeleton-line"></div><div class="skeleton-line"></div></div>`
  ).join("");
}

function resetRosterFilters() {
  elements.search.value = "";
  elements.gender.value = "";
  elements.ageGroup.value = "";
}

function debounce(fn, wait = 200) {
  let timeout = null;
  return (...args) => {
    window.clearTimeout(timeout);
    timeout = window.setTimeout(() => fn(...args), wait);
  };
}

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

function courseLabel(course) {
  if (course === "Y") {
    return "SCY";
  }
  if (course === "L") {
    return "LCM";
  }
  if (course === "S" || course === "M") {
    return "SCM";
  }
  return null;
}

function eventStrokeLabel(eventStroke) {
  return {
    "1": "FR",
    "2": "BK",
    "3": "BR",
    "4": "FL",
    "5": "IM",
    "6": "FR-R",
    "7": "MED-R",
  }[String(eventStroke ?? "")] || null;
}

function standardsEventName(result) {
  const stroke = eventStrokeLabel(result.event_stroke);
  const distance = result.event_distance;
  if (!stroke || distance === null || distance === undefined || distance === "") {
    return null;
  }
  return `${distance} ${stroke}`;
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

function classifyStandard(result, swimmer) {
  if (
    result &&
    (Object.prototype.hasOwnProperty.call(result, "standard_label") ||
      Object.prototype.hasOwnProperty.call(result, "standard_class"))
  ) {
    return {
      standard_label: result.standard_label || null,
      standard_class: result.standard_class || "standard-none",
    };
  }
  const ageGroup = ageGroupForAge(result.swimmer_age) || ageGroupForAge(result.current_swimmer_age) || swimmer.age_group || null;
  const gender = swimmerGenderLabel(swimmer.gender);
  const event = standardsEventName(result);
  const course = courseLabel(result.event_course);
  const timeSeconds = Number(result.time_seconds);
  if (!ageGroup || !gender || !event || !course || Number.isNaN(timeSeconds)) {
    return { standard_label: null, standard_class: "standard-none" };
  }
  const key = standardsKey(ageGroup, gender, event, course);
  const candidates = state.nationalStandards.get(key) || [];
  const match = candidates.find((candidate) => timeSeconds <= Number(candidate.seconds));
  const label = match ? match.label : null;
  return {
    standard_label: label,
    standard_class: `standard-${String(label || "none").toLowerCase()}`,
  };
}

function formatTimeValue(result) {
  const secondsValue = Number(result.time_seconds);
  if (!Number.isNaN(secondsValue) && secondsValue > 0) {
    const minutes = Math.floor(secondsValue / 60);
    const seconds = secondsValue - minutes * 60;
    if (minutes > 0) {
      return `${minutes}:${seconds.toFixed(2).padStart(5, "0")}`;
    }
    return seconds.toFixed(2);
  }

  const raw = String(result.time_text || "").trim();
  if (!raw) {
    return "—";
  }
  const parsed = Number(raw);
  if (!Number.isNaN(parsed)) {
    return parsed >= 60 ? formatTimeValue({ time_seconds: parsed }) : parsed.toFixed(2);
  }
  return raw;
}

function formatDateTimeLabel(value) {
  if (!value) {
    return "—";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return String(value);
  }
  const hhmm = parsed.toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
  const month = parsed.toLocaleString("en-US", { month: "short" });
  return `${hhmm} ${month} ${parsed.getDate()}`;
}

function formatMeetResultDate(value) {
  if (!value) {
    return "—";
  }
  const match = String(value).match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (match) {
    return `${match[2]}/${match[3]}/${match[1].slice(-2)}`;
  }
  return String(value);
}

function seasonLabel(seasonId) {
  const numericSeasonId = Number(seasonId);
  if (Number.isNaN(numericSeasonId) || numericSeasonId < 1) {
    return String(seasonId ?? "");
  }
  const startYear = 1996 + numericSeasonId;
  const endYear = startYear + 1;
  return `${String(startYear).slice(-2)}-${String(endYear).slice(-2)}`;
}

function renderStandardBadges(result, swimmer) {
  const national = classifyStandard(result, swimmer);
  const primaryLabel = String(national.standard_label || "");
  const badges = [
    `<span class="status-pill ${escapeHtml(national.standard_class)}">${escapeHtml(national.standard_label || "None")}</span>`,
  ];
  if (result.regional_qualified && primaryLabel !== "Regionals") {
    badges.push(`<span class="status-pill cutoff-regional">Regionals</span>`);
  }
  if (result.age_group_qualified && primaryLabel !== "Age Groups") {
    badges.push(`<span class="status-pill cutoff-age-group">Age Groups</span>`);
  }
  return badges.join(" ");
}

function swimmerQuery() {
  const params = new URLSearchParams({
    search: elements.search.value.trim(),
    gender: elements.gender.value,
    age_group: elements.ageGroup.value,
  });
  return `/api/swimmers?${params.toString()}`;
}

function detailQuery(swimmerId) {
  const params = new URLSearchParams({
    event_search: elements.eventSearch.value.trim(),
    course: elements.courseFilter.value,
    season_id: elements.seasonFilter.value,
    pb_only: elements.pbOnly.checked ? "1" : "",
  });
  return `/api/swimmers/${swimmerId}?${params.toString()}`;
}

function renderSwimmerList() {
  elements.swimmerCount.textContent = `${state.swimmers.length} swimmers`;
  if (!state.swimmers.length) {
    elements.swimmerList.innerHTML = `<div class="empty-state"><p>No swimmers match the current filters.</p></div>`;
    return;
  }

  elements.swimmerList.innerHTML = state.swimmers
    .map((swimmer, index) => {
      const activeClass = swimmer.swimmer_id === state.selectedSwimmerId ? "active" : "";
      const delay = Math.min(index * 30, 300);
      return `
        <article class="swimmer-card ${activeClass}" data-swimmer-id="${swimmer.swimmer_id}" style="animation-delay: ${delay}ms">
          <div class="swimmer-meta">
            <span>${escapeHtml(swimmer.gender || "—")}</span>
            <span>${escapeHtml(swimmer.age_group || "Unknown age group")}</span>
          </div>
          <h3>${escapeHtml(swimmer.name)}</h3>
          <div class="swimmer-stats">
            <span>${swimmer.result_count} results</span>
            <span>${swimmer.event_count} events</span>
            <span>${swimmer.meet_count} meets</span>
          </div>
        </article>
      `;
    })
    .join("");

  elements.swimmerList.querySelectorAll("[data-swimmer-id]").forEach((node) => {
    node.addEventListener("click", () => {
      state.selectedSwimmerId = Number(node.dataset.swimmerId);
      renderSwimmerList();
      if (isMobile()) {
        showMobileDetail();
      }
      void loadSwimmerDetail();
    });
  });
}

function renderDetail() {
  if (!state.detail) {
    elements.detailEmpty.classList.remove("hidden");
    elements.detailView.classList.add("hidden");
    return;
  }

  const { swimmer, results, available_courses: availableCourses, available_seasons: availableSeasons } = state.detail;
  elements.detailEmpty.classList.add("hidden");
  elements.detailView.classList.remove("hidden");
  elements.detailStatusLine.textContent = "Ready results only";
  elements.detailName.textContent = swimmer.name;
  const formattedSyncTime = formatDateTimeLabel(swimmer.last_synced_at);
  elements.detailMeta.textContent = [swimmer.gender, formattedSyncTime].filter(Boolean).join(" • ");
  if (swimmer.age_group) {
    elements.detailMeta.textContent = [swimmer.gender, swimmer.age_group, formattedSyncTime].filter(Boolean).join(" • ");
  }
  elements.summaryResults.textContent = swimmer.result_count;
  elements.summaryEvents.textContent = swimmer.event_count;
  elements.summaryMeets.textContent = swimmer.meet_count;

  if (swimmer.last_error) {
    elements.detailError.textContent = swimmer.last_error;
    elements.detailError.classList.remove("hidden");
  } else {
    elements.detailError.textContent = "";
    elements.detailError.classList.add("hidden");
  }

  const currentCourse = elements.courseFilter.value;
  const currentSeason = elements.seasonFilter.value;

  elements.courseFilter.innerHTML =
    `<option value="">All</option>` +
    availableCourses
      .map((course) => `<option value="${escapeHtml(course)}"${course === currentCourse ? " selected" : ""}>${escapeHtml(course)}</option>`)
      .join("");
  elements.seasonFilter.innerHTML =
    `<option value="">All</option>` +
    availableSeasons
      .map((season) => `<option value="${escapeHtml(season)}"${String(season) === currentSeason ? " selected" : ""}>${escapeHtml(seasonLabel(season))}</option>`)
      .join("");

  if (!results.length) {
    elements.resultsBody.innerHTML = `<tr><td colspan="8">No results match the current filters.</td></tr>`;
    return;
  }

  elements.resultsBody.innerHTML = results
    .map((result) => {
      const standard = classifyStandard(result, swimmer);
      const courseClass = standard.standard_class;
      const flags = (result.flags || "")
        .split(",")
        .filter(Boolean)
        .map((flag) => `<span class="flag-pill">${escapeHtml(flag)}</span>`)
        .join(" ");
      const meetName = result.result_url
        ? `<a href="${escapeHtml(result.result_url)}" target="_blank" rel="noreferrer">${escapeHtml(result.meet_name || "Unknown meet")}</a>`
        : escapeHtml(result.meet_name || "Unknown meet");
      return `
        <tr class="${courseClass}">
          <td>${meetName}</td>
          <td>${escapeHtml(formatMeetResultDate(result.meet_date))}</td>
          <td><span class="course-pill">${escapeHtml(result.event_course || "—")}</span> ${escapeHtml(result.event_name || "—")}</td>
          <td>${escapeHtml(formatTimeValue(result))}</td>
          <td><div class="standard-badge-stack">${renderStandardBadges(result, swimmer)}</div></td>
          <td>${escapeHtml(result.round_name || "—")}</td>
          <td>${escapeHtml(result.place_text || "—")}</td>
          <td>${flags || "—"}</td>
        </tr>
      `;
    })
    .join("");
}

async function loadSwimmers() {
  elements.swimmerList.innerHTML = renderSkeletonCards(5);
  try {
    const data = await fetchJson(swimmerQuery());
    state.swimmers = data.swimmers;
    if (state.selectedSwimmerId && !state.swimmers.some((item) => item.swimmer_id === state.selectedSwimmerId)) {
      state.selectedSwimmerId = null;
    }
    renderSwimmerList();
    if (state.selectedSwimmerId) {
      await loadSwimmerDetail();
    } else {
      state.detail = null;
      renderDetail();
    }
  } catch (error) {
    state.swimmers = [];
    state.selectedSwimmerId = null;
    renderSwimmerList();
    elements.swimmerList.innerHTML = `<div class="empty-state"><p>Unable to load swimmers.</p></div>`;
    state.detail = null;
    renderDetail();
    console.error(error);
  }
}

async function loadNationalStandards() {
  const data = await fetchJson("/api/national-standards");
  loadNationalStandardsMap(data.standards);
}

async function loadSwimmerDetail() {
  if (!state.selectedSwimmerId) {
    state.detail = null;
    renderDetail();
    return;
  }
  try {
    state.detail = await fetchJson(detailQuery(state.selectedSwimmerId));
    renderDetail();
  } catch (error) {
    elements.detailError.textContent = `Failed to load swimmer detail: ${error.message}`;
    elements.detailError.classList.remove("hidden");
    console.error(error);
  }
}

const debouncedLoadSwimmers = debounce(() => {
  void loadSwimmers();
}, 200);

const debouncedLoadDetail = debounce(() => {
  void loadSwimmerDetail();
}, 200);

elements.search.addEventListener("input", debouncedLoadSwimmers);
elements.gender.addEventListener("change", () => void loadSwimmers());
elements.ageGroup.addEventListener("change", () => void loadSwimmers());
elements.eventSearch.addEventListener("input", debouncedLoadDetail);
elements.courseFilter.addEventListener("change", () => void loadSwimmerDetail());
elements.seasonFilter.addEventListener("change", () => void loadSwimmerDetail());
elements.pbOnly.addEventListener("change", () => void loadSwimmerDetail());

if (elements.mobileBack) {
  elements.mobileBack.addEventListener("click", () => {
    hideMobileDetail();
  });
}

resetRosterFilters();
void (async () => {
  await loadNationalStandards();
  await loadSwimmers();
})();
