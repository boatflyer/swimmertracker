function swimresultsMetaContent(name) {
  const node = document.querySelector(`meta[name="${name}"]`);
  return node ? node.getAttribute("content") || "" : "";
}

window.SwimContext = {
  csrfToken: swimresultsMetaContent("swimresults-csrf-token"),
  clubName: swimresultsMetaContent("swimresults-club-name"),
  clubShortName: swimresultsMetaContent("swimresults-club-short-name"),
};

document.addEventListener("click", (event) => {
  if (!(event.target instanceof Element)) {
    return;
  }
  const copyButton = event.target.closest("[data-copy-text]");
  if (copyButton) {
    const text = copyButton.getAttribute("data-copy-text") || "";
    if (text && navigator.clipboard) {
      void navigator.clipboard.writeText(text);
    }
  }
});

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

window.SwimLib = {
  escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  },

  async fetchJson(url) {
    const response = await fetch(url);
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status}`);
    }
    return response.json();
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

  ageGroupForAge(age) {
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
  },

  standardsMap: new Map(),

  loadStandards(rows) {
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
      };
    }

    const ageGroup =
      this.ageGroupForAge(result?.current_swimmer_age) ||
      this.ageGroupForAge(result?.swimmer_age) ||
      swimmer?.age_group ||
      null;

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

    const courseMap = { Y: "SCY", L: "LCM", M: "LCM", S: "SCM" };
    const course = courseMap[result?.event_course] || null;

    const time = Number(result?.time_seconds);
    if (!ageGroup || !gender || !event || !course || Number.isNaN(time)) {
      return { label: null, cssClass: "standard-none" };
    }

    const key = [ageGroup, gender, event, course].join("|");
    const candidates = this.standardsMap.get(key) || [];
    const match = candidates.find((candidate) => time <= Number(candidate.seconds));
    const label = match ? match.label : null;
    return {
      label,
      cssClass: `standard-${String(label || "none").toLowerCase()}`,
    };
  },
};
