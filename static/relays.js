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

  function expectedRelaySplit(rawSeconds) {
    if (rawSeconds === null || rawSeconds === undefined) {
      return null;
    }
    return Math.max(Number(rawSeconds) - relayStartSavingsSeconds, 0);
  }

  function relayLeg(stroke, swimmerName, rawSeconds, sourceLabel) {
    const adjusted = expectedRelaySplit(rawSeconds);
    return {
      stroke,
      swimmer: swimmerName || null,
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
    relayTypes,

    async init() {
      try {
        this.options = await SwimLib.fetchJson("/api/spreadsheet/options");
        await this.autoSelectInitialRelay();
      } catch (error) {
        this.error = `Failed to load relay options: ${error.message}`;
      }
    },

    get hasFilters() {
      return Boolean(this.season && this.gender && this.ageGroup && this.relayType);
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

    isCompleteLineup(payload) {
      const legs = payload?.optimal?.legs || [];
      return legs.length === 4 && legs.every((leg) => Boolean(leg?.swimmer));
    },

    async fetchRelayPayload(seasonId, gender, ageGroup, relayType) {
      const params = new URLSearchParams({
        season_id: String(seasonId),
        gender: String(gender),
        age_group: String(ageGroup),
        relay_type: String(relayType),
      });
      return SwimLib.fetchJson(`/api/relays?${params.toString()}`);
    },

    setRelayCard(relayType, payload) {
      this.card = {
        key: relayType,
        payload,
        summary: payload?.optimal?.total_display || "No complete lineup",
      };
    },

    async autoSelectInitialRelay() {
      if (!this.options || this.hasFilters) {
        return;
      }
      const seasons = Array.isArray(this.options.seasons) ? this.options.seasons : [];
      const genders = Array.isArray(this.options.genders) ? this.options.genders : [];
      const ageGroups = Array.isArray(this.options.age_groups) ? this.options.age_groups : [];
      let fallback = null;

      this.loading = true;
      this.error = null;
      try {
        for (const season of seasons) {
          for (const gender of genders) {
            for (const ageGroup of ageGroups) {
              for (const relay of this.relayTypes) {
                const payload = await this.fetchRelayPayload(season.id, gender.value, ageGroup, relay.key);
                const candidate = {
                  season: String(season.id),
                  gender: String(gender.value),
                  ageGroup: String(ageGroup),
                  relayType: relay.key,
                  payload,
                };
                if (!fallback && payload?.optimal) {
                  fallback = candidate;
                }
                if (this.isCompleteLineup(payload)) {
                  this.season = candidate.season;
                  this.gender = candidate.gender;
                  this.ageGroup = candidate.ageGroup;
                  this.relayType = candidate.relayType;
                  this.setRelayCard(candidate.relayType, candidate.payload);
                  return;
                }
              }
            }
          }
        }
        if (fallback) {
          this.season = fallback.season;
          this.gender = fallback.gender;
          this.ageGroup = fallback.ageGroup;
          this.relayType = fallback.relayType;
          this.setRelayCard(fallback.relayType, fallback.payload);
        }
      } catch (error) {
        this.error = `Failed to build relay cards: ${error.message}`;
      } finally {
        this.loading = false;
      }
    },

    async generateRelay() {
      this.selectedSwimmer = null;
      this.selectedSwimmerKey = "";
      this.editedLineup = null;
      if (!this.hasFilters) {
        this.card = null;
        this.error = null;
        return;
      }

      this.loading = true;
      this.error = null;
      try {
        const response = await this.fetchRelayPayload(this.season, this.gender, this.ageGroup, this.relayType);
        this.setRelayCard(this.relayType, response);
      } catch (error) {
        this.card = null;
        this.error = `Failed to build relay cards: ${error.message}`;
      } finally {
        this.loading = false;
      }
    },

    openEditor() {
      const available = this.card?.payload?.available_swimmers || [];
      if (!available.length) {
        return;
      }
      const currentlySelected = new Set((this.displayLineup()?.legs || []).map((leg) => leg.swimmer).filter(Boolean));
      this.editorRows = available.map((swimmer) => ({
        name: swimmer.name,
        back: swimmer.back,
        breast: swimmer.breast,
        fly: swimmer.fly,
        free: swimmer.free,
        enabled: currentlySelected.has(swimmer.name),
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

      const customSecondsByName = new Map();
      for (const row of selectedRows) {
        const parsed = parseCustomSeconds(row.customTime);
        if (row.customTime && parsed === null) {
          this.editorError = `Custom time for ${row.name} is invalid. Use SS.ss or M:SS.ss.`;
          return;
        }
        if (parsed !== null) {
          customSecondsByName.set(row.name, parsed);
        }
      }

      const result = this.relayKind === "medley"
        ? this.buildEditedMedley(selectedRows, customSecondsByName)
        : this.buildEditedFree(selectedRows, customSecondsByName);

      if (!result) {
        this.editorError = "Unable to produce a full lineup from the selected swimmers.";
        return;
      }

      this.editedLineup = result;
      this.editorOpen = false;
      this.editorError = "";
    },

    buildEditedFree(rows, customSecondsByName) {
      const candidates = rows
        .map((row) => {
          const rawFree = customSecondsByName.get(row.name) ?? Number(row.free);
          return {
            row,
            rawSeconds: Number.isNaN(rawFree) || rawFree <= 0 ? null : rawFree,
            source: customSecondsByName.has(row.name) ? "Coach Custom" : "Season Best",
          };
        })
        .filter((entry) => entry.rawSeconds !== null)
        .sort((left, right) => Number(left.rawSeconds) - Number(right.rawSeconds));

      if (candidates.length < 4) {
        return null;
      }

      const ordered = freeLegOrder.map((index) => candidates[index]).filter(Boolean);
      const legs = ordered.map((entry) => relayLeg("Free", entry.row.name, entry.rawSeconds, entry.source));
      return {
        optimal: lineupFromLegs(legs),
        alternates: [],
      };
    },

    buildEditedMedley(rows, customSecondsByName) {
      const byStroke = {};
      for (const stroke of medleyStrokes) {
        const field = strokeField[stroke];
        byStroke[stroke] = rows
          .map((row) => {
            const raw = customSecondsByName.get(row.name) ?? Number(row[field]);
            return {
              row,
              rawSeconds: Number.isNaN(raw) || raw <= 0 ? null : raw,
              source: customSecondsByName.has(row.name) ? "Coach Custom" : "Season Best",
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
              const names = picks.map((pick) => pick.row.name);
              if ((new Set(names)).size < 4) {
                continue;
              }
              const total = picks.reduce((sum, pick) => sum + (expectedRelaySplit(pick.rawSeconds) || 0), 0);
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
          return relayLeg(stroke, pick.row.name, pick.rawSeconds, pick.source);
        });
        return lineupFromLegs(legs);
      });
      return {
        optimal: top[0],
        alternates: top.slice(1),
      };
    },

    showSwimmer(swimmerName) {
      if (!this.card || !swimmerName) {
        this.selectedSwimmer = null;
        this.selectedSwimmerKey = "";
        return;
      }
      const swimmers = this.card.payload?.available_swimmers || [];
      const selected = swimmers.find((swimmer) => swimmer.name === swimmerName) || null;
      this.selectedSwimmer = selected;
      this.selectedSwimmerKey = swimmerName;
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
