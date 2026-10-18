function swimresultsMetaContent(name) {
  const node = document.querySelector(`meta[name="${name}"]`);
  return node ? node.getAttribute("content") || "" : "";
}

window.SwimContext = {
  csrfToken: swimresultsMetaContent("swimresults-csrf-token"),
  clubName: swimresultsMetaContent("swimresults-club-name"),
  clubShortName: swimresultsMetaContent("swimresults-club-short-name"),
  clubPrefix: swimresultsMetaContent("swimresults-club-prefix"),
  isCoach: swimresultsMetaContent("swimresults-is-coach") === "1",
};

function closeDisclosureMenus(outsideTarget = null) {
  for (const menu of document.querySelectorAll("details:is(.topnav-more, .split-menu)[open]")) {
    if (!outsideTarget || !menu.contains(outsideTarget)) menu.removeAttribute("open");
  }
}

document.addEventListener("click", async (event) => {
  if (!(event.target instanceof Element)) {
    return;
  }

  window.setTimeout(() => closeDisclosureMenus(event.target), 0);

  if (event.target instanceof HTMLDialogElement && event.target.open) {
    event.target.close();
    return;
  }

  const dialogTrigger = event.target.closest("[data-dialog-open]");
  if (dialogTrigger) {
    const dialogId = dialogTrigger.getAttribute("data-dialog-open") || "";
    const dialog = document.getElementById(dialogId);
    const currentDialog = dialogTrigger.closest("dialog");
    if (currentDialog instanceof HTMLDialogElement) {
      currentDialog.close();
    }
    if (dialog instanceof HTMLDialogElement && !dialog.open) {
      dialog.showModal();
    }
    return;
  }

  const dialogClose = event.target.closest("[data-dialog-close]");
  if (dialogClose) {
    const dialog = dialogClose.closest("dialog");
    if (dialog instanceof HTMLDialogElement) {
      dialog.close();
    }
    return;
  }

  const copyButton = event.target.closest("[data-copy-text]");
  if (copyButton) {
    const text = copyButton.getAttribute("data-copy-text") || "";
    if (text) {
      const originalText = copyButton.textContent || "Copy";
      try {
        await navigator.clipboard.writeText(text);
        copyButton.textContent = "Copied";
      } catch (error) {
        copyButton.textContent = "Copy failed";
      }
      window.setTimeout(() => {
        copyButton.textContent = originalText;
      }, 1800);
    }
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Tab") {
    const dialog = [...document.querySelectorAll("dialog[open]")].at(-1);
    if (!(dialog instanceof HTMLDialogElement)) return;
    const focusable = [...dialog.querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    )].filter((node) => node instanceof HTMLElement && node.offsetParent !== null);
    if (!focusable.length) {
      event.preventDefault();
      dialog.focus();
      return;
    }
    const first = focusable[0];
    const last = focusable.at(-1);
    if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
      event.preventDefault();
      first.focus();
    }
    return;
  }
  if (event.key !== "Escape") {
    return;
  }
  closeDisclosureMenus();
});

function hydrateNativeTooltips(root = document) {
  const nodes = root instanceof Element && root.matches("[aria-label]")
    ? [root, ...root.querySelectorAll("[aria-label]")]
    : [...root.querySelectorAll("[aria-label]")];
  for (const node of nodes) {
    if (!node.getAttribute("title")) {
      node.setAttribute("title", node.getAttribute("aria-label") || "");
    }
  }
}

let dialogLabelSequence = 0;

function hydrateDialogs(root = document) {
  const dialogs = root instanceof HTMLDialogElement
    ? [root, ...root.querySelectorAll("dialog")]
    : [...root.querySelectorAll("dialog")];
  for (const dialog of dialogs) {
    if (dialog.hasAttribute("aria-label") || dialog.hasAttribute("aria-labelledby")) continue;
    const heading = dialog.querySelector("h1, h2, h3");
    if (!heading) continue;
    if (!heading.id) heading.id = `app-dialog-title-${++dialogLabelSequence}`;
    dialog.setAttribute("aria-labelledby", heading.id);
  }
}

function focusPageFeedback(root = document) {
  const feedback = root.querySelector?.("[data-focus-on-load]");
  if (feedback instanceof HTMLElement) window.requestAnimationFrame(() => feedback.focus());
}

document.addEventListener("DOMContentLoaded", () => {
  hydrateNativeTooltips();
  hydrateDialogs();
  focusPageFeedback();
});
document.addEventListener("swimresults:navigation", () => {
  hydrateDialogs();
  focusPageFeedback();
});
new MutationObserver((mutations) => {
  for (const mutation of mutations) {
    for (const node of mutation.addedNodes) {
      if (node instanceof Element) {
        hydrateNativeTooltips(node);
        hydrateDialogs(node);
      }
    }
  }
}).observe(document.documentElement, { childList: true, subtree: true });

document.addEventListener("submit", (event) => {
  const submitter = event.submitter;
  if (!submitter || !submitter.matches("[data-confirm]")) {
    return;
  }
  const message = submitter.getAttribute("data-confirm") || "Continue?";
  if (!window.confirm(message)) {
    event.preventDefault();
  }
});

document.addEventListener("submit", (event) => {
  if (event.defaultPrevented || !(event.target instanceof HTMLFormElement)) {
    return;
  }
  const form = event.target;
  if (!form.matches("[data-pending-form]")) {
    return;
  }
  if (form.dataset.pending === "true") {
    event.preventDefault();
    return;
  }

  form.dataset.pending = "true";
  form.setAttribute("aria-busy", "true");
  const buttons = [...form.querySelectorAll('button[type="submit"], input[type="submit"]')];
  const originalStates = buttons.map((button) => ({
    button,
    disabled: button.disabled,
    value: button instanceof HTMLInputElement ? button.value : button.textContent,
  }));
  const submitter = event.submitter;
  if (submitter instanceof HTMLButtonElement && submitter.dataset.pendingLabel) {
    submitter.textContent = submitter.dataset.pendingLabel;
  } else if (submitter instanceof HTMLInputElement && submitter.dataset.pendingLabel) {
    submitter.value = submitter.dataset.pendingLabel;
  }
  window.setTimeout(() => {
    for (const button of buttons) {
      button.disabled = true;
    }
  }, 0);

  const timeout = Number(form.dataset.pendingTimeout || 60000);
  window.setTimeout(() => {
    if (!document.contains(form)) {
      return;
    }
    form.dataset.pending = "false";
    form.setAttribute("aria-busy", "false");
    for (const state of originalStates) {
      state.button.disabled = state.disabled;
      if (state.button instanceof HTMLInputElement) {
        state.button.value = state.value || "";
      } else {
        state.button.textContent = state.value || "";
      }
    }
  }, Number.isFinite(timeout) && timeout > 0 ? timeout : 60000);
});

let alpineReady = false;
document.addEventListener("alpine:init", () => { alpineReady = true; }, { once: true });
const pageAssetRequests = new Map(Array.from(document.querySelectorAll("[data-page-asset]"), (node) => [
  node.src || node.href, Promise.resolve(),
]));

window.SwimLib = {
  registerComponents(register) {
    if (alpineReady) register();
    else document.addEventListener("alpine:init", register, { once: true });
  },

  async loadPageAssets(pageDocument, signal) {
    signal?.throwIfAborted();
    await Promise.all(Array.from(pageDocument.querySelectorAll("[data-page-asset]"), (source) => {
      const url = new URL(source.getAttribute("src") || source.getAttribute("href"), location.origin);
      if (url.origin !== location.origin || !url.pathname.startsWith("/static/")) {
        throw new Error("That page requested an invalid asset.");
      }
      const key = url.href;
      if (!pageAssetRequests.has(key)) {
        const stylesheet = source.matches('link[rel="stylesheet"]');
        const node = document.createElement(stylesheet ? "link" : "script");
        node.dataset.pageAsset = "";
        if (stylesheet) { node.rel = "stylesheet"; node.href = key; }
        else node.src = key;
        const request = new Promise((resolve, reject) => {
          node.addEventListener("load", resolve, { once: true });
          node.addEventListener("error", () => {
            node.remove();
            pageAssetRequests.delete(key);
            reject(new Error("A page asset could not be loaded. Please try again."));
          }, { once: true });
        });
        pageAssetRequests.set(key, request);
        document.head.append(node);
      }
      return pageAssetRequests.get(key);
    }));
    signal?.throwIfAborted();
  },

  buildId: swimresultsMetaContent("swimresults-build"),

  requireCurrentBuild(response) {
    const serverBuild = response.headers.get("X-Swimresults-Build");
    if (!serverBuild || serverBuild === this.buildId) return;
    let notice = document.querySelector("[data-build-notice]");
    if (!notice) {
      notice = document.createElement("div");
      notice.className = "app-build-notice";
      notice.dataset.buildNotice = "";
      notice.setAttribute("role", "alert");
      notice.textContent = "The site was updated. Reload this page before saving changes. ";
      const reload = document.createElement("button");
      reload.type = "button";
      reload.textContent = "Reload page";
      reload.addEventListener("click", () => window.location.reload());
      notice.append(reload);
      document.body.prepend(notice);
    }
    const error = new Error("The site was updated. Reload this page before saving changes.");
    error.code = "client_outdated";
    throw error;
  },

  async ensureCurrentBuild(signal) {
    const response = await fetch("/health", { method: "HEAD", cache: "no-store", signal });
    if (!response.ok) throw new Error("The site could not be checked before saving. Try again.");
    if (!response.headers.get("X-Swimresults-Build")) throw new Error("The site could not verify its version. Reload this page before saving.");
    this.requireCurrentBuild(response);
  },

  clubUrl(path) {
    const rawPath = String(path || "");
    const prefix = String(window.SwimContext?.clubPrefix || "").replace(/\/+$/, "");
    if (!prefix || !rawPath || /^(?:[a-z][a-z\d+.-]*:)?\/\//i.test(rawPath)) {
      return rawPath;
    }
    if (rawPath === prefix || rawPath.startsWith(`${prefix}/`) || rawPath.startsWith(`${prefix}?`)) {
      return rawPath;
    }
    return `${prefix}${rawPath.startsWith("/") ? "" : "/"}${rawPath}`;
  },

  escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  },

  personNameSortKey(value) {
    const name = String(value || "").trim().replace(/\s+/g, " ");
    if (!name) return ["", "", ""];
    const suffixes = new Set(["ii", "iii", "iv", "jr", "jr.", "sr", "sr."]);
    if (name.includes(",")) {
      const [lastName, ...givenParts] = name.split(",");
      return [lastName.trim().toLocaleLowerCase(), givenParts.join(",").trim().toLocaleLowerCase(), name.toLocaleLowerCase()];
    }
    const parts = name.split(" ");
    const lastIndex = parts.length > 1 && suffixes.has(parts.at(-1).toLocaleLowerCase()) ? parts.length - 2 : parts.length - 1;
    const lastName = parts[lastIndex] || "";
    const givenNames = parts.filter((_part, index) => index !== lastIndex).join(" ");
    return [lastName.toLocaleLowerCase(), givenNames.toLocaleLowerCase(), name.toLocaleLowerCase()];
  },

  normalizedSearch(value) {
    return String(value || "").trim().toLocaleLowerCase();
  },

  matchesSearch(query, values) {
    const needle = this.normalizedSearch(query);
    return !needle || values.some((value) => this.normalizedSearch(value).includes(needle));
  },

  sortRows(rows, direction, valueForRow, tieValueForRow = () => "") {
    const multiplier = direction === "desc" ? -1 : 1;
    return [...rows].sort((left, right) => {
      const primary = String(valueForRow(left)).localeCompare(
        String(valueForRow(right)), undefined, { numeric: true, sensitivity: "base" },
      );
      if (primary) return primary * multiplier;
      return String(tieValueForRow(left)).localeCompare(
        String(tieValueForRow(right)), undefined, { numeric: true, sensitivity: "base" },
      );
    });
  },

  nextTableSort(currentKey, currentDirection, key) {
    return currentKey === key
      ? { key, direction: currentDirection === "asc" ? "desc" : "asc" }
      : { key, direction: "asc" };
  },

  tableSortAria(currentKey, direction, key) {
    return currentKey === key ? (direction === "asc" ? "ascending" : "descending") : "none";
  },

  tableSortIndicator(currentKey, direction, key) {
    return currentKey === key ? (direction === "asc" ? "↑" : "↓") : "";
  },

  filterMeets(meets, query) {
    return this.sortRows((meets || []).filter((meet) => this.matchesSearch(query, [
      meet.name, meet.venue, meet.start_date, meet.date_label,
    ])), "desc", (meet) => meet.start_date || "", (meet) => meet.name || "");
  },

  async apiRequest(path, { method = "GET", body, key, revision, signal } = {}) {
    const headers = { Accept: "application/json" };
    if (method !== "GET") {
      await this.ensureCurrentBuild(signal);
      headers["Content-Type"] = "application/json";
      headers["X-CSRF-Token"] = window.SwimContext.csrfToken;
      headers["Idempotency-Key"] = key;
      headers["X-Swimresults-Build"] = this.buildId;
    }
    if (revision) headers["If-Match"] = `"${revision}"`;
    const response = await fetch(this.clubUrl(path), { method, headers, body: body === undefined ? undefined : JSON.stringify(body), signal });
    this.requireCurrentBuild(response);
    const payload = await response.json();
    if (!response.ok) {
      const error = new Error(payload.error.message);
      error.code = payload.error.code;
      error.requestId = payload.meta.request_id;
      throw error;
    }
    return payload.data;
  },

  standardsRequest: null,
  standardsController: null,
  standardsLoadedAt: 0,
  standardsClub: "",

  invalidateStandards() {
    this.standardsController?.abort();
    this.standardsController = null;
    this.standardsRequest = null;
    this.standardsLoadedAt = 0;
    this.standardsMap.clear();
    this.standardAgeGroups.clear();
  },

  fetchStandards() {
    const club = this.clubUrl("/api/v1/standards");
    if (club !== this.standardsClub) this.invalidateStandards();
    this.standardsClub = club;
    if (!this.standardsRequest || Date.now() - this.standardsLoadedAt > 3600000) {
      this.standardsController?.abort();
      const controller = new AbortController();
      this.standardsController = controller;
      this.standardsLoadedAt = Date.now();
      const request = this.fetchJson(club, { signal: controller.signal })
        .catch(error => {
          if (this.standardsRequest === request) this.standardsRequest = null;
          throw error;
        });
      this.standardsRequest = request;
    }
    return this.standardsRequest;
  },

  async fetchJson(url, options = {}) {
    const response = await fetch(url, options);
    this.requireCurrentBuild(response);
    let payload = null;
    try {
      payload = await response.json();
    } catch (error) {
      payload = null;
    }
    if (!response.ok) {
      throw new Error(payload?.error?.message || `Request failed: ${response.status}`);
    }
    return Object.hasOwn(payload || {}, "data") ? payload.data : payload;
  },

  debounce(fn, wait = 200) {
    let timeout = null;
    return (...args) => {
      window.clearTimeout(timeout);
      timeout = window.setTimeout(() => fn(...args), wait);
    };
  },

  formatTime(result) {
    const secondsValue = Number(result?.time_seconds);
    if (!Number.isNaN(secondsValue) && secondsValue > 0) {
      const minutes = Math.floor(secondsValue / 60);
      const seconds = secondsValue - minutes * 60;
      if (minutes > 0) {
        return `${minutes}:${seconds.toFixed(2).padStart(5, "0")}`;
      }
      return seconds.toFixed(2);
    }

    const raw = String(result?.time_text || "").trim();
    if (!raw) {
      return "—";
    }
    const parsed = Number(raw);
    if (!Number.isNaN(parsed)) {
      return parsed >= 60 ? this.formatTime({ time_seconds: parsed }) : parsed.toFixed(2);
    }
    return raw;
  },

  formatDateTime(value) {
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
  },

  formatDate(value) {
    if (!value) {
      return "—";
    }
    const match = String(value).match(/^(\d{4})-(\d{2})-(\d{2})/);
    return match ? `${match[2]}/${match[3]}/${match[1].slice(-2)}` : String(value);
  },

  seasonLabel(seasonId) {
    const numericSeasonId = Number(seasonId);
    if (Number.isNaN(numericSeasonId) || numericSeasonId < 1) {
      return String(seasonId ?? "");
    }
    const startYear = 1996 + numericSeasonId;
    const endYear = startYear + 1;
    return `${String(startYear).slice(-2)}-${String(endYear).slice(-2)}`;
  },

  coachAgeBandForAge(age) {
    if (age === null || age === undefined || age === "") {
      return null;
    }
    const numericAge = Number(age);
    if (Number.isNaN(numericAge)) {
      return null;
    }
    if (numericAge <= 9) return "9 & under";
    if (numericAge <= 14) return String(Math.trunc(numericAge));
    if (numericAge <= 16) return "15-16";
    return "17-18";
  },

  standardsMap: new Map(),
  standardAgeGroups: new Set(),

  achievementStyle(appearance, role = "cell") {
    if (!appearance) return "";
    const formats = `font-weight:${appearance.bold === true ? 700 : 400};font-style:${appearance.italic === true ? 'italic' : 'normal'};text-decoration:${appearance.underline === true ? 'underline' : 'none'};`;
    const color = /^#[0-9a-f]{6}$/i.test(appearance.color || "") ? appearance.color.toLowerCase() : null;
    if (role === "chart" && !color) return `--achievement-color:#6b675c;${formats}`;
    if (role === "indicator") return `--achievement-color:${color || 'transparent'};`;
    if (!color) return `color:#16140f;${formats}`;
    const rgb = [1, 3, 5].map(offset => parseInt(color.slice(offset, offset + 2), 16));
    const light = rgb[0] * 299 + rgb[1] * 587 + rgb[2] * 114 >= 145000;
    if (role === "badge" || role === "chart") {
      const fill = light ? 0.6 : 0.15;
      const tint = rgb.map((value, index) => Math.round(value * fill + [255, 253, 250][index] * (1 - fill)));
      const luminance = values => values.map(value => {
        const channel = value / 255;
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
      }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0);
      const background = luminance(tint);
      let tone = rgb;
      for (let shade = 1; (background + 0.05) / (luminance(tone) + 0.05) < 4.5; shade++) {
        tone = rgb.map(value => Math.round(value * Math.max(0, 1 - shade * 0.02)));
      }
      const accent = `rgb(${tone.join(',')})`;
      if (role === "chart") return `--achievement-color:${accent};${formats}`;
      return `background-color:rgb(${tint.join(',')});color:${accent};border-color:${accent};${formats}`;
    }
    return `background-color:${color};color:${light ? '#16140f' : '#fffdfa'};${formats}`;
  },

  colorSwatchStyle(color) {
    return /^#[0-9a-f]{6}$/i.test(color || "") ? `background-color:${color};` : "";
  },

  achievementPresentation(candidates, time) {
    const achieved = candidates.filter(candidate => time <= Number(candidate.seconds));
    const match = achieved[0];
    const colored = achieved.find(candidate => candidate.appearance?.color);
    const appearance = match?.appearance ? {...match.appearance} : null;
    if (appearance) appearance.color = colored?.appearance?.color || null;
    return {label: match?.label || null, cssClass: this.standardClass(colored?.label), appearance};
  },

  standardClass(label) {
    return ["B", "BB", "A", "AA", "AAA", "AAAA"].includes(label) ? `standard-${label.toLowerCase()}` : label ? "standard-custom" : "standard-none";
  },

  standardCandidates(ageGroup, gender, event, course, age) {
    const number = age === null || age === undefined || age === "" ? NaN : Number(age);
    const keys = Number.isFinite(number) && number >= 0
      ? [...this.standardAgeGroups].filter(group => {
        const range = group.match(/^(\d+)-(\d+)$/);
        const under = group.match(/^(\d+) & under$/);
        const over = group.match(/^>(\d+)$/);
        if (range) return number >= Number(range[1]) && number <= Number(range[2]);
        if (under) return number <= Number(under[1]);
        if (over) return number > Number(over[1]);
        return /^\d+$/.test(group) && number === Number(group);
      }) : [ageGroup];
    return [...keys].flatMap(group => this.standardsMap.get([group, gender, event, course].join("|")) || [])
      .sort((left, right) => Number(left.seconds) - Number(right.seconds));
  },

  loadStandards(rows) {
    this.standardAgeGroups = new Set((rows || []).map(row => row.age_group));
    this.standardsMap = new Map(
      (rows || []).map((row) => [
        [row.age_group, row.gender, row.event, row.course].join("|"),
        row.standards || [],
      ]),
    );
  },

  classifyStandard(result, swimmer) {
    if (result && (result.standard_label || result.standard_class)) {
      return {
        label: result.standard_label || null,
        cssClass: result.standard_class || "standard-none",
        appearance: result.standard_appearance || null,
      };
    }

    const ageGroup = result?.age_group || swimmer?.age_group || null;

    const genderMap = { M: "Male", F: "Female" };
    const gender = genderMap[swimmer?.gender] || null;

    const strokeMap = {
      1: "FR",
      2: "BK",
      3: "BR",
      4: "FL",
      5: "IM",
      6: "FR-R",
      7: "MED-R",
    };
    const stroke = strokeMap[Number(result?.event_stroke)] || null;
    const distance = result?.event_distance;
    const event = stroke && distance !== null && distance !== undefined && distance !== "" ? `${distance} ${stroke}` : null;

    const courseMap = { Y: "SCY", M: "SCM", S: "SCM", L: "LCM" };
    const course = courseMap[result?.event_course] || null;

    const time = Number(result?.time_seconds);
    if (!ageGroup || !gender || !event || !course || Number.isNaN(time)) {
      return { label: null, cssClass: "standard-none" };
    }

    const candidates = this.standardCandidates(ageGroup, gender, event, course, result?.competition_age ?? result?.group_age ?? result?.current_swimmer_age ?? result?.swimmer_age);
    return this.achievementPresentation(candidates, time);
  },
};
