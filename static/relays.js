document.addEventListener("alpine:init", () => {
  const relayTypes = [
    { key: "200_free", label: "4x50 Free Relay", kind: "free" },
    { key: "400_free", label: "4x100 Free Relay", kind: "free" },
    { key: "800_free", label: "4x200 Free Relay", kind: "free" },
    { key: "200_medley", label: "4x50 Medley Relay", kind: "medley" },
    { key: "400_medley", label: "4x100 Medley Relay", kind: "medley" },
  ];
  const medleyStrokes = ["Back", "Breast", "Fly", "Free"];
  const freeLegOrder = [1, 2, 3, 0];
  const relayStartSavingsSeconds = 0.5;

  const strokeField = {
    Back: "back",
    Breast: "breast",
    Fly: "fly",
    Free: "free",
  };

  function parseCustomSeconds(value) {
    const text = String(value || "").trim();
    if (!text) {
      return null;
    }
    if (text.includes(":")) {
      const [minutesText, secondsText] = text.split(":", 2);
      const minutes = Number(minutesText);
      const seconds = Number(secondsText);
      if (Number.isNaN(minutes) || Number.isNaN(seconds) || seconds < 0) {
        return null;
      }
      return (minutes * 60) + seconds;
    }
    const parsed = Number(text);
    if (Number.isNaN(parsed) || parsed <= 0) {
      return null;
    }
    return parsed;
  }

  function expectedRelaySplit(rawSeconds, leadOff = false) {
    if (rawSeconds === null || rawSeconds === undefined) {
      return null;
    }
    if (leadOff) return Number(rawSeconds);
    return Math.max(Number(rawSeconds) - relayStartSavingsSeconds, 0);
  }

  function relayLeg(stroke, swimmer, rawSeconds, sourceLabel, leadOff = false) {
    const adjusted = expectedRelaySplit(rawSeconds, leadOff);
    return {
      stroke,
      swimmer_id: swimmer?.swimmer_id || null,
      swimmer: swimmer?.name || null,
      time_seconds: adjusted === null ? null : Number(adjusted.toFixed(2)),
      time_display: adjusted === null ? null : SwimLib.formatTime({ time_seconds: adjusted }),
      meet_name: sourceLabel || null,
    };
  }

  function lineupFromLegs(legs) {
    const totalSeconds = legs.reduce((sum, leg) => sum + (Number(leg.time_seconds) || 0), 0);
    return {
      total_seconds: Number(totalSeconds.toFixed(2)),
      total_display: SwimLib.formatTime({ time_seconds: totalSeconds }),
      legs,
    };
  }

  Alpine.data("relayApp", () => ({
    options: null,
    season: "",
    gender: "",
    ageGroup: "",
    course: "",
    relayType: "",
    loading: false,
    error: null,
    card: null,
    selectedSwimmer: null,
    selectedSwimmerKey: "",
    editedLineup: null,
    editorOpen: false,
    editorRows: [],
    editorError: "",
    pendingRequestId: 0,
    initAbortController: null,
    requestAbortController: null,
    relayTypes,

    selectionStorageKey() {
      return `swimresults.relaySelections:${window.SwimContext?.clubPrefix || "default"}`;
    },

    savedSelections() {
      try {
        const saved = JSON.parse(window.localStorage.getItem(this.selectionStorageKey()) || "{}");
        return saved && typeof saved === "object" ? saved : {};
      } catch (error) {
        return {};
      }
    },

    persistSelections() {
      try {
        window.localStorage.setItem(this.selectionStorageKey(), JSON.stringify({
          season: this.season,
          gender: this.gender,
          ageGroup: this.ageGroup,
          course: this.course,
          relayType: this.relayType,
        }));
      } catch (error) {
        return;
      }
    },

    async init() {
      this.initAbortController = new AbortController();
      try {
        this.options = await SwimLib.fetchJson(
          SwimLib.clubUrl("/api/spreadsheet/options"),
          { signal: this.initAbortController.signal },
        );
      } catch (error) {
        if (error?.name === "AbortError") return;
        this.error = "We couldn't load the relay choices. Refresh the page and try again.";
        return;
      }
      if (this.initAbortController.signal.aborted) return;

      const saved = this.savedSelections();
      const validSeasons = new Set((this.options?.seasons || []).map((row) => String(row.id)));
      const validGenders = new Set((this.options?.genders || []).map((row) => String(row.value)));
      const validAgeGroups = new Set((this.options?.age_groups || []).map(String));
      const validCourses = new Set((this.options?.courses || []).map((row) => String(row.value)));
      const validRelayTypes = new Set(this.relayTypes.map((row) => row.key));
      const defaultSeason = validSeasons.has(String(this.options?.default_season_id || ""))
        ? String(this.options.default_season_id)
        : "";
      const defaultCourse = validCourses.has(String(this.options?.default_course || ""))
        ? String(this.options.default_course)
        : "";
      this.season = validSeasons.has(String(saved.season || "")) ? String(saved.season) : defaultSeason;
      this.gender = validGenders.has(String(saved.gender || "")) ? String(saved.gender) : "";
      this.ageGroup = validAgeGroups.has(String(saved.ageGroup || "")) ? String(saved.ageGroup) : "";
      this.course = validCourses.has(String(saved.course || "")) ? String(saved.course) : defaultCourse;
      this.relayType = validRelayTypes.has(String(saved.relayType || "")) ? String(saved.relayType) : "";
      if (this.hasFilters) await this.generateRelay();
    },

    get hasFilters() {
      return Boolean(this.season && this.gender && this.ageGroup && this.course && this.relayType);
    },

    get relayKind() {
      return this.relayTypes.find((relay) => relay.key === this.relayType)?.kind || "free";
    },

    displayLineup() {
      return this.editedLineup?.optimal || this.card?.payload?.optimal || null;
    },

    displayAlternates() {
      return this.editedLineup?.alternates || this.card?.payload?.alternates || [];
    },

    async fetchRelayPayload(seasonId, gender, ageGroup, relayType, signal) {
      const params = new URLSearchParams({
        season_id: String(seasonId),
        gender: String(gender),
        age_group: String(ageGroup),
        course: String(this.course),
        relay_type: String(relayType),
      });
      return SwimLib.fetchJson(
        SwimLib.clubUrl(`/api/relays?${params.toString()}`),
        signal ? { signal } : {},
      );
    },

    setRelayCard(relayType, payload) {
      this.card = {
        key: relayType,
        payload,
        summary: payload?.optimal?.total_display || "No complete lineup",
      };
    },

    async generateRelay() {
      const requestId = ++this.pendingRequestId;
      this.requestAbortController?.abort();
      const controller = new AbortController();
      this.requestAbortController = controller;
      this.persistSelections();
      this.selectedSwimmer = null;
      this.selectedSwimmerKey = "";
      this.editedLineup = null;
      if (!this.hasFilters) {
        this.card = null;
        this.error = null;
        this.loading = false;
        return;
      }

      this.loading = true;
      this.error = null;
      try {
        const response = await this.fetchRelayPayload(
          this.season,
          this.gender,
          this.ageGroup,
          this.relayType,
          controller.signal,
        );
        if (requestId !== this.pendingRequestId) return;
        this.setRelayCard(this.relayType, response);
      } catch (error) {
        if (requestId !== this.pendingRequestId || error?.name === "AbortError") return;
        this.card = null;
        this.error = "The relay lineup could not be built for these choices. Try another course, group, or event.";
      } finally {
        if (requestId === this.pendingRequestId) {
          this.loading = false;
          if (this.requestAbortController === controller) this.requestAbortController = null;
        }
      }
    },

    destroy() {
      this.initAbortController?.abort();
      this.requestAbortController?.abort();
      this.pendingRequestId += 1;
    },

    openEditor() {
      const available = this.card?.payload?.available_swimmers || [];
      if (!available.length) {
        return;
      }
      const currentlySelected = new Set((this.displayLineup()?.legs || []).map((leg) => Number(leg.swimmer_id)).filter(Boolean));
      this.editorRows = available.map((swimmer) => ({
        swimmer_id: Number(swimmer.swimmer_id),
        name: swimmer.name,
        back: swimmer.back,
        breast: swimmer.breast,
        fly: swimmer.fly,
        free: swimmer.free,
        enabled: currentlySelected.has(Number(swimmer.swimmer_id)),
        customTime: "",
      }));
      this.editorError = "";
      this.editorOpen = true;
    },

    closeEditor() {
      this.editorOpen = false;
    },

    resetEditedLineup() {
      this.editedLineup = null;
      this.editorError = "";
    },

    applyEditedLineup() {
      const selectedRows = this.editorRows.filter((row) => row.enabled);
      if (selectedRows.length < 4) {
        this.editorError = "Select at least four swimmers to build a lineup.";
        return;
      }

      const customSecondsById = new Map();
      if (this.relayKind === "free") {
        for (const row of selectedRows) {
          const parsed = parseCustomSeconds(row.customTime);
          if (row.customTime && parsed === null) {
            this.editorError = `Custom time for ${row.name} is invalid. Use SS.ss or M:SS.ss.`;
            return;
          }
          if (parsed !== null) {
            customSecondsById.set(row.swimmer_id, parsed);
          }
        }
      }

      const result = this.relayKind === "medley"
        ? this.buildEditedMedley(selectedRows)
        : this.buildEditedFree(selectedRows, customSecondsById);

      if (!result) {
        this.editorError = "Unable to produce a full lineup from the selected swimmers.";
        return;
      }

      this.editedLineup = result;
      this.editorOpen = false;
      this.editorError = "";
    },

    buildEditedFree(rows, customSecondsById) {
      const candidates = rows
        .map((row) => {
          const rawFree = customSecondsById.get(row.swimmer_id) ?? Number(row.free);
          return {
            row,
            rawSeconds: Number.isNaN(rawFree) || rawFree <= 0 ? null : rawFree,
            source: customSecondsById.has(row.swimmer_id) ? "Coach Custom" : "Season Best",
          };
        })
        .filter((entry) => entry.rawSeconds !== null)
        .sort((left, right) => Number(left.rawSeconds) - Number(right.rawSeconds));

      if (candidates.length < 4) {
        return null;
      }

      const ordered = freeLegOrder.map((index) => candidates[index]).filter(Boolean);
      const legs = ordered.map((entry, index) => relayLeg("Free", entry.row, entry.rawSeconds, entry.source, index === 0));
      return {
        optimal: lineupFromLegs(legs),
        alternates: [],
      };
    },

    buildEditedMedley(rows) {
      const byStroke = {};
      for (const stroke of medleyStrokes) {
        const field = strokeField[stroke];
        byStroke[stroke] = rows
          .map((row) => {
            const raw = Number(row[field]);
            return {
              row,
              rawSeconds: Number.isNaN(raw) || raw <= 0 ? null : raw,
              source: "Season Best",
            };
          })
          .filter((entry) => entry.rawSeconds !== null)
          .sort((left, right) => Number(left.rawSeconds) - Number(right.rawSeconds))
          .slice(0, 4);
      }

      if (medleyStrokes.some((stroke) => byStroke[stroke].length === 0)) {
        return null;
      }

      const assignments = [];
      for (const back of byStroke.Back) {
        for (const breast of byStroke.Breast) {
          for (const fly of byStroke.Fly) {
            for (const free of byStroke.Free) {
              const picks = [back, breast, fly, free];
              const swimmerIds = picks.map((pick) => pick.row.swimmer_id);
              if ((new Set(swimmerIds)).size < 4) {
                continue;
              }
              const total = picks.reduce(
                (sum, pick, index) => sum + (expectedRelaySplit(pick.rawSeconds, index === 0) || 0),
                0,
              );
              assignments.push({
                total,
                picks,
              });
            }
          }
        }
      }

      assignments.sort((left, right) => left.total - right.total);
      if (!assignments.length) {
        return null;
      }

      const top = assignments.slice(0, 3).map((assignment) => {
        const legs = medleyStrokes.map((stroke, index) => {
          const pick = assignment.picks[index];
          return relayLeg(stroke, pick.row, pick.rawSeconds, pick.source, index === 0);
        });
        return lineupFromLegs(legs);
      });
      return {
        optimal: top[0],
        alternates: top.slice(1),
      };
    },

    showSwimmer(swimmerId) {
      if (!this.card || !swimmerId) {
        this.selectedSwimmer = null;
        this.selectedSwimmerKey = "";
        return;
      }
      const swimmers = this.card.payload?.available_swimmers || [];
      const selected = swimmers.find((swimmer) => Number(swimmer.swimmer_id) === Number(swimmerId)) || null;
      this.selectedSwimmer = selected;
      this.selectedSwimmerKey = String(swimmerId);
    },

    formatSeconds(seconds) {
      const value = Number(seconds);
      if (Number.isNaN(value) || value <= 0) {
        return "—";
      }
      return SwimLib.formatTime({ time_seconds: value });
    },
  }));
});
