const swimmerListViews = new WeakMap();
const meetOptionViews = new WeakMap();
const resultListViews = new WeakMap();
const resultPresentations = new WeakMap();
const swimmerCardTemplate = document.createElement("template");
swimmerCardTemplate.innerHTML = '<a class="swimmer-card" role="listitem" data-no-dynamic><div class="swimmer-meta"><span></span><span></span></div><strong class="swimmer-card-name"></strong><div class="swimmer-stats"><span></span><span></span><span></span></div></a>';
const resultRowTemplate = document.createElement("template");
const meetOptionTemplate = document.createElement("template");
meetOptionTemplate.innerHTML = '<label><input type="checkbox"><span><strong></strong><small></small></span></label>';
const resultPresentationFields = [
  "event_name", "event_course", "meet_name", "meet_date", "is_manual_pb", "time_seconds",
  "time_text", "round_name", "place_text", "flags", "standard_label", "standard_class",
  "regional_qualified", "regional_label", "age_group_qualified", "age_group_label",
  "age_group", "event_stroke", "event_distance", "group_age", "current_swimmer_age", "swimmer_age",
];

function presentationValues(result, swimmer) {
  const values = resultPresentationFields.map(field => result[field]);
  values.push(swimmer?.age_group, swimmer?.gender,
    result.insight?.key, result.insight?.improvementSeconds, result.insight?.sparklinePoints);
  const basis = result.standards_basis;
  values.push(basis?.kind, basis?.age_group, basis?.national?.source_season,
    ...(basis?.illinois || []).map(edition => edition.source_season));
  const appearanceValues = appearance => values.push(
    appearance?.color, appearance?.bold, appearance?.italic, appearance?.underline);
  appearanceValues(result.standard_appearance);
  appearanceValues(result.regional_appearance);
  appearanceValues(result.age_group_appearance);
  for (const cut of result.senior_cuts || []) {
    values.push(cut.label, cut.style, cut.qualified);
    appearanceValues(cut.appearance);
  }
  const comparison = result.current_comparison;
  values.push(comparison?.standard_label, comparison?.standard_class, comparison?.standard_profile);
  appearanceValues(comparison?.standard_appearance);
  for (const badge of comparison?.club_achievements || []) {
    values.push(badge.label, badge.css_class);
    appearanceValues(badge.appearance);
  }
  return values;
}

SwimLib.registerComponents(() => {
  Alpine.data("resultsApp", () => ({
    swimmers: [],
    swimmersLoading: true,
    selectedId: null,

    search: "",
    gender: "",
    ageGroupsSelected: [],
    rosterSeasonOptions: [],
    defaultRosterSeasonKey: "",
    rosterSeasonKey: "",

    detail: null,
    detailLoading: false,
    detailError: null,

    eventSearch: "",
    resultSeasonKey: "",
    selectedMeetIds: [],
    contextMeetId: "",
    contextMeetPublicId: "",
    meetPageIds: {},
    contextMeetIds: [],
    meetMenuOpen: false,
    meetMenuMounted: false,
    meetSearch: "",
    pbOnly: false,

    detailActive: false,
    pendingDetailRequestId: 0,
    mobileLayout: false,
    layoutQuery: null,
    layoutListener: null,
    detailAbortController: null,
    listAbortController: null,
    pendingListRequestId: 0,
    navigationRequestId: 0,
    loadedListKey: "",
    loadedDetailKey: "",
    pendingDetailKey: "",
    initialization: null,
    destroyed: false,

    init() {
      this.layoutQuery = window.matchMedia("(max-width: 768px)");
      this.mobileLayout = this.layoutQuery.matches;
      this.layoutListener = (event) => { this.mobileLayout = event.matches; };
      this.layoutQuery.addEventListener("change", this.layoutListener);
      const pageData = SwimBootstrap.pageData(this.$root);
      this.rosterSeasonOptions = Array.isArray(pageData.roster_seasons) ? pageData.roster_seasons : [];
      this.defaultRosterSeasonKey = String(pageData.default_roster_season_key || "");
      if (pageData.context_meet?.public_id) this.meetPageIds[pageData.context_meet.id] = pageData.context_meet.public_id;
      const bootstrap = SwimBootstrap.prepare(this.$root, window.location.href);
      this.initialization = this.loadNavigationSelection(this.readNavigationState(bootstrap?.url || window.location.href));
    },

    groupSheetUrl() {
      return SwimLib.clubUrl("/team-results/group-sheet");
    },

    swimmerUrl(swimmerId) {
      const params = new URLSearchParams();
      if (this.gender) params.set("gender", this.gender);
      for (const ageGroup of this.ageGroupsSelected) params.append("age_group", ageGroup);
      if (this.rosterSeasonKey) params.set("roster_key", this.rosterSeasonKey);
      if (this.resultSeasonKey) params.set("result_season_key", this.resultSeasonKey);
      if (this.contextMeetId) params.set("planned_meet_id", this.contextMeetId);
      if (this.contextMeetId && this.contextMeetPublicId) params.set("meet_page_id", this.contextMeetPublicId);
      for (const meetId of this.selectedMeetIds) params.append("meet_id", meetId);
      params.set("swimmer_id", swimmerId);
      return SwimLib.clubUrl(`/team-results/swimmers?${params.toString()}`);
    },

    activateSwimmerLink(event) {
      const link = event.target.closest("[data-swimmer-id]");
      if (!link) return;
      const swimmerId = Number(link.dataset.swimmerId);
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      this.selectSwimmer(swimmerId);
      const url = new URL(this.swimmerUrl(swimmerId), window.location.origin);
      window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}`);
    },

    async applyNavigationUrl(value) {
      await this.initialization;
      if (!this.destroyed) await this.applyResultsUrl(value);
    },

    async applyResultsUrl(value) {
      await this.loadNavigationSelection(this.readNavigationState(value));
    },

    readNavigationState(value) {
      const navigationId = ++this.navigationRequestId;
      const state = SwimBootstrap.selection(value, this);
      this.search = "";
      this.eventSearch = "";
      this.gender = state.gender;
      this.ageGroupsSelected = state.ageGroupsSelected;
      this.rosterSeasonKey = state.rosterSeasonKey;
      this.contextMeetId = state.contextMeetId;
      this.contextMeetPublicId = state.contextMeetPublicId;
      if (this.contextMeetId && this.contextMeetPublicId) this.meetPageIds[this.contextMeetId] = this.contextMeetPublicId;
      this.contextMeetIds = state.contextMeetIds;
      return { navigationId, swimmerId: state.selectedId, resultSeason: state.resultSeasonKey, meetIds: state.selectedMeetIds };
    },

    async loadNavigationSelection({ navigationId, swimmerId, resultSeason, meetIds }) {
      if (this.destroyed || navigationId !== this.navigationRequestId) return;
      let selectionReady = null;
      if (this.loadedListKey !== this.swimmerQuery()) {
        this.closeSwimmer();
        selectionReady = this.loadSwimmers();
      }
      this.resultSeasonKey = resultSeason;
      this.selectedMeetIds = meetIds;
      if (!swimmerId || (!selectionReady && !this.swimmers.some((swimmer) => swimmer.swimmer_id === swimmerId))) {
        this.closeSwimmer();
        await selectionReady;
        return;
      }
      this.selectedId = swimmerId;
      this.pbOnly = false;
      this.detailActive = true;
      this.updateShareContext();
      await this.loadDetail({ selectionReady });
    },

    updateShareContext() {
      const parts = [];
      if (this.gender) {
        parts.push(this.gender === "M" ? "Boys" : "Girls");
      }
      if (this.ageGroupsSelected.length === 1) {
        parts.push(`age ${this.ageGroupsSelected[0]}`);
      }
      const selectedName = this.swimmers.find((swimmer) => swimmer.swimmer_id === this.selectedId)?.name || "";
      const exactFilter = Boolean(this.gender || this.ageGroupsSelected.length === 1);
      window.SwimShareContext = {
        ageGroups: [...this.ageGroupsSelected],
        page: "results",
        hasResultsFilters: Boolean(this.gender || this.ageGroupsSelected.length === 1),
        gender: this.gender,
        ageGroup: this.ageGroupsSelected.length === 1 ? this.ageGroupsSelected[0] : "",
        scopeLabel: parts.length ? `Individual Times · ${parts.join(" · ")}` : "Individual Times · all swimmers",
        scopeDescription: selectedName
          ? `Shares the ${exactFilter ? "filtered" : "full"} swimmer roster, not only ${selectedName}.`
          : `Shares the ${exactFilter ? "filtered" : "full"} swimmer roster.`,
      };
    },

    swimmerQuery() {
      return SwimBootstrap.swimmerQuery(this);
    },

    async loadSwimmers() {
      this.updateShareContext();
      const requestId = ++this.pendingListRequestId;
      this.listAbortController?.abort();
      const controller = new AbortController();
      this.listAbortController = controller;
      const query = this.swimmerQuery();
      this.swimmersLoading = true;
      try {
        const data = await SwimBootstrap.request(this.$root, query, { signal: controller.signal });
        if (this.destroyed || controller.signal.aborted || requestId !== this.pendingListRequestId) return false;
        this.swimmers = data.swimmers || [];
        this.loadedListKey = query;
        if (this.selectedId && !this.swimmers.some((swimmer) => swimmer.swimmer_id === this.selectedId)) this.closeSwimmer();
        this.updateShareContext();
        return true;
      } catch (error) {
        if (this.destroyed || requestId !== this.pendingListRequestId || error?.name === "AbortError") return false;
        this.swimmers = [];
        this.loadedListKey = "";
        this.closeSwimmer();
        this.detailError = "Unable to load swimmers.";
        console.error(error);
        return false;
      } finally {
        if (requestId === this.pendingListRequestId && !this.destroyed) {
          this.swimmersLoading = false;
          this.listAbortController = null;
        }
      }
    },

    async handleScopeChange() {
      this.navigationRequestId += 1;
      this.invalidateDetail();
      this.replacePageUrl();
      if (await this.loadSwimmers() && this.selectedId) await this.loadDetail();
    },

    async selectSwimmer(id) {
      if (this.selectedId !== Number(id)) {
        if (this.selectedMeetIds.length !== this.contextMeetIds.length
            || this.selectedMeetIds.some((meetId, index) => meetId !== this.contextMeetIds[index])) {
          this.selectedMeetIds = [...this.contextMeetIds];
        }
        this.meetMenuOpen = false;
      }
      this.selectedId = Number(id);
      this.detailActive = true;
      this.updateShareContext();
      await this.loadDetail();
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
          rosterKey: this.rosterSeasonKey,
        },
      }));
    },

    openAnalysisForResult(result) {
      if (!result) return;
      this.openAnalysis(result.event_name || "", result.event_course || "");
    },

    handleResultClick(event) {
      const button = event.target.closest("[data-analyze-result]");
      if (button) this.openAnalysisForResult(this.results[Number(button.dataset.analyzeResult)]);
    },

    backToRoster() {
      this.detailActive = false;
    },

    closeSwimmer() {
      this.invalidateDetail();
      this.selectedId = null;
      this.detail = null;
      this.detailError = null;
      this.detailActive = false;
      this.selectedMeetIds = [...this.contextMeetIds];
      this.meetMenuOpen = false;
      this.updateShareContext();
    },

    detailQuery() {
      return SwimBootstrap.detailQuery(this);
    },

    handleRosterSeasonChange() {
      this.closeSwimmer();
      void this.handleScopeChange();
    },

    handleResultSeasonChange(value = this.resultSeasonKey) {
      this.resultSeasonKey = String(value || "");
      this.contextMeetIds = [];
      this.selectedMeetIds = [];
      this.meetMenuOpen = false;
      this.replacePageUrl();
      void this.loadDetail();
    },

    replacePageUrl() {
      const params = new URLSearchParams();
      if (this.rosterSeasonKey) params.set("roster_key", this.rosterSeasonKey);
      if (this.resultSeasonKey) params.set("result_season_key", this.resultSeasonKey);
      if (this.gender) params.set("gender", this.gender);
      for (const ageGroup of this.ageGroupsSelected) params.append("age_group", ageGroup);
      if (this.selectedId) params.set("swimmer_id", this.selectedId);
      if (this.contextMeetId) params.set("planned_meet_id", this.contextMeetId);
      if (this.contextMeetId && this.contextMeetPublicId) params.set("meet_page_id", this.contextMeetPublicId);
      for (const meetId of this.selectedMeetIds) params.append("meet_id", meetId);
      const query = params.toString();
      window.history.replaceState(window.history.state, "", `${window.location.pathname}${query ? `?${query}` : ""}`);
    },

    handleMeetFilterChange(event) {
      const input = event.target;
      if (!(input instanceof HTMLInputElement)) return;
      const id = input.value;
      this.selectedMeetIds = this.selectedMeetIds.filter((meetId) => String(meetId) !== id);
      if (input.checked) this.selectedMeetIds.push(id);
      this.replacePageUrl();
    },

    toggleMeetMenu() {
      this.meetMenuMounted = true;
      this.meetMenuOpen = !this.meetMenuOpen;
    },

    clearMeetFilter() {
      if (!this.selectedMeetIds.length) return;
      this.contextMeetIds = [];
      this.selectedMeetIds = [];
      this.replacePageUrl();
    },

    meetFilterLabel() {
      if (!this.selectedMeetIds.length) return "All meets";
      if (this.selectedMeetIds.length === 1) {
        const selected = this.availableMeets.find(
          (meet) => String(meet.meet_id) === String(this.selectedMeetIds[0]),
        );
        return selected?.name || "1 meet selected";
      }
      return `${this.selectedMeetIds.length} meets selected`;
    },

    invalidateDetail() {
      this.pendingDetailRequestId += 1;
      this.detailAbortController?.abort();
      this.detailAbortController = null;
      this.pendingDetailKey = "";
      this.loadedDetailKey = "";
      this.detail = null;
      this.detailLoading = false;
      this.detailError = null;
    },

    async loadDetail({ selectionReady = null } = {}) {
      if (!this.selectedId) {
        this.invalidateDetail();
        return;
      }
      const query = this.detailQuery();
      if ((this.detail && this.loadedDetailKey === query) || (this.detailAbortController && this.pendingDetailKey === query)) return;
      const requestId = ++this.pendingDetailRequestId;
      this.detailAbortController?.abort();
      const controller = new AbortController();
      this.detailAbortController = controller;
      this.pendingDetailKey = query;
      this.detailLoading = true;
      this.detail = null;
      this.loadedDetailKey = "";
      this.detailError = null;
      try {
        const payload = await SwimBootstrap.request(this.$root, query, { signal: controller.signal });
        if (selectionReady && !await selectionReady) return;
        if (this.destroyed || controller.signal.aborted || requestId !== this.pendingDetailRequestId) {
          return;
        }
        this.rebuildResultInsights(payload.results || []);
        this.detail = payload;
        this.loadedDetailKey = query;
        const seasonValues = new Set(
          (payload.available_season_options || []).map((option) => String(option.value)),
        );
        if (this.resultSeasonKey && !seasonValues.has(String(this.resultSeasonKey))) {
          this.resultSeasonKey = "";
          this.selectedMeetIds = [...this.contextMeetIds];
          this.replacePageUrl();
          void this.loadDetail();
          return;
        }
        const meetValues = new Set((payload.available_meets || []).map((meet) => String(meet.meet_id)));
        const validMeetIds = this.selectedMeetIds.filter((meetId) => meetValues.has(String(meetId)));
        if (!this.contextMeetIds.length && validMeetIds.length !== this.selectedMeetIds.length) {
          this.selectedMeetIds = validMeetIds;
          this.replacePageUrl();
        }
      } catch (error) {
        if (requestId !== this.pendingDetailRequestId || error?.name === "AbortError") {
          return;
        }
        this.detail = null;
        this.detailError = "We couldn't load this swimmer's results. Refresh the page and try again.";
        console.error(error);
      } finally {
        if (requestId === this.pendingDetailRequestId) {
          this.detailLoading = false;
          if (this.detailAbortController === controller) {
            this.detailAbortController = null;
            this.pendingDetailKey = "";
          }
        }
      }
    },

    destroy() {
      this.destroyed = true;
      const rosterView = swimmerListViews.get(this.$refs.swimmerList);
      if (rosterView?.frame) window.cancelAnimationFrame(rosterView.frame);
      resultPresentations.delete(this.$root);
      SwimBootstrap.discard(this.$root);
      this.navigationRequestId += 1;
      this.pendingListRequestId += 1;
      this.listAbortController?.abort();
      this.layoutQuery?.removeEventListener("change", this.layoutListener);
      this.invalidateDetail();
    },

    get swimmer() {
      return this.detail?.swimmer || null;
    },

    get results() {
      return this.detail?.results || [];
    },

    get displaySwimmers() {
      const query = this.search.trim().toLocaleLowerCase();
      return query ? this.swimmers.filter((swimmer) => String(swimmer.name || "").toLocaleLowerCase().includes(query)) : this.swimmers;
    },

    renderSwimmerList() {
      const list = this.$refs.swimmerList;
      if (!list) return;
      const swimmers = this.displaySwimmers;
      const view = swimmerListViews.get(list) || { cards: new Map(), selectedId: null, frame: null };
      if (view.frame) window.cancelAnimationFrame(view.frame);
      view.frame = null;
      const previous = view.cards;
      const next = new Map();
      const urlPrefix = this.swimmerUrl("");
      const hideCounts = Boolean(this.contextMeetId);
      const entries = swimmers.map(swimmer => ({ id: swimmer.swimmer_id,
        values: [swimmer.gender || "—", swimmer.age_group || "Unknown age group", swimmer.name,
          `${swimmer.result_count} results`, `${swimmer.event_count} events`, `${swimmer.meet_count} meets`] }));
      const renderCard = ({ id, values }) => {
        let card = previous.get(id);
        const isNew = !card;
        if (!card) {
          const element = swimmerCardTemplate.content.firstElementChild.cloneNode(true);
          element.dataset.swimmerId = id;
          const [meta, name, stats] = element.children;
          card = { element, fields: [...meta.children, name, ...stats.children] };
        }
        const href = `${urlPrefix}${id}`;
        if (card.href !== href) {
          card.element.setAttribute("href", href);
          card.href = href;
        }
        for (let index = 0; index < values.length; index += 1) {
          const value = values[index];
          if (isNew || card.fields[index].textContent !== String(value)) card.fields[index].textContent = value;
        }
        if (card.fields[4].hidden !== hideCounts) card.fields[4].hidden = hideCounts;
        if (card.fields[5].hidden !== hideCounts) card.fields[5].hidden = hideCounts;
        next.set(id, card);
        return card.element;
      };
      view.cards = next;
      swimmerListViews.set(list, view);
      if (!previous.size && entries.length > 24) {
        const appendBatch = (start) => {
          view.frame = null;
          if (this.destroyed || !list.isConnected) return;
          const size = start === 0 || this.layoutQuery.matches ? 24 : 96;
          const limit = Math.min(start + size, entries.length);
          const deadline = size === 96 ? performance.now() + 4 : Infinity;
          const nodes = [];
          let end = start;
          while (end < limit) {
            nodes.push(renderCard(entries[end++]));
            if (size === 96 && nodes.length % 8 === 0 && performance.now() >= deadline) break;
          }
          Alpine.mutateDom(() => list.append(...nodes));
          this.$nextTick(() => { if (!this.destroyed && list.isConnected) this.updateSwimmerSelection(); });
          if (end < entries.length) view.frame = window.requestAnimationFrame(() => appendBatch(end));
        };
        appendBatch(0);
      } else {
        const nodes = entries.map(renderCard);
        if (list.children.length !== nodes.length || nodes.some((node, index) => list.children[index] !== node)) {
          Alpine.mutateDom(() => list.replaceChildren(...nodes));
        }
        this.$nextTick(() => { if (!this.destroyed) this.updateSwimmerSelection(); });
      }
    },

    updateSwimmerSelection() {
      const selectedId = this.selectedId;
      const view = swimmerListViews.get(this.$refs.swimmerList);
      if (!view) return;
      if (view.selectedId !== selectedId) view.cards.get(view.selectedId)?.element.classList.remove("active");
      const selected = view.cards.get(selectedId)?.element;
      if (selected && !selected.classList.contains("active")) selected.classList.add("active");
      view.selectedId = selectedId;
    },

    get displayResults() {
      const query = this.eventSearch.trim().toLocaleLowerCase();
      if (!query && !this.selectedMeetIds.length) return this.results;
      const meets = new Set(this.selectedMeetIds.map(String));
      return this.results.filter((result) =>
        (!meets.size || meets.has(String(result.meet_id)))
        && (!query || String(result.event_name || "").toLocaleLowerCase().includes(query)));
    },

    renderResultList(mobile) {
      const list = mobile ? this.$refs.mobileResults : this.$refs.desktopResults;
      if (!list || (this.mobileLayout !== mobile && !list.firstChild)) return;
      const results = this.mobileLayout === mobile ? this.displayResults : [];
      const previous = resultListViews.get(list) || new Map();
      const next = new Map();
      const pending = [];
      const badgeStyles = new Map();
      const badgeStyle = (appearance) => {
        if (!appearance) return "";
        const key = `${appearance.color || ""}|${appearance.bold === true}|${appearance.italic === true}|${appearance.underline === true}`;
        if (!badgeStyles.has(key)) badgeStyles.set(key, SwimLib.achievementStyle(appearance, "badge"));
        return badgeStyles.get(key);
      };
      const rows = results.map((result) => {
        const raw = Alpine.raw(result);
        const presentation = this.resultPresentation(result, mobile, badgeStyle);
        let row = previous.get(raw);
        if (!row) {
          row = { element: null, html: presentation.html };
          pending.push(row);
        } else if (row.html !== presentation.html) {
          row.element.innerHTML = presentation.html;
          row.html = presentation.html;
        }
        next.set(raw, row);
        return { row, presentation };
      });
      if (pending.length) {
        const tag = mobile ? "article" : "tr";
        resultRowTemplate.innerHTML = pending.map(row => `<${tag}>${row.html}</${tag}>`).join("");
        pending.forEach((row, index) => { row.element = resultRowTemplate.content.children[index]; });
      }
      const nodes = rows.map(({ row, presentation }) => {
        const className = `${mobile ? "result-mobile-card " : ""}${presentation.cssClass}`;
        if (row.element.className !== className) row.element.className = className;
        if (row.element.getAttribute("style") !== presentation.style) row.element.setAttribute("style", presentation.style);
        return row.element;
      });
      if (this.mobileLayout === mobile && !results.length) {
        const empty = previous.get("empty") || document.createElement(mobile ? "p" : "tr");
        if (!empty.firstChild) {
          if (mobile) empty.textContent = "No results match the current filters.";
          else empty.innerHTML = '<td colspan="8">No results match the current filters.</td>';
        }
        next.set("empty", empty);
        nodes.push(empty);
      }
      if (list.children.length !== nodes.length || nodes.some((node, index) => list.children[index] !== node)) {
        Alpine.mutateDom(() => list.replaceChildren(...nodes));
      }
      resultListViews.set(list, next);
    },

    resultPresentation(result, mobile, badgeStyle) {
      let cache = resultPresentations.get(this.$root);
      if (!cache) {
        cache = new WeakMap();
        resultPresentations.set(this.$root, cache);
      }
      const signature = result.result_id || `${result.event_id}:${result.round_name}:${result.time_seconds}`;
      const values = presentationValues(result, this.swimmer);
      const raw = Alpine.raw(result);
      let entry = cache.get(raw);
      if (!entry || entry.signature !== signature || entry.values.length !== values.length
          || values.some((value, index) => !Object.is(value, entry.values[index]))) {
        const standard = this.classifyStandard(raw);
        entry = { signature, values, standard, cssClass: standard.cssClass,
          style: SwimLib.achievementStyle(standard.appearance, "indicator") };
        cache.set(raw, entry);
      }
      const key = mobile ? "mobileHtml" : "desktopHtml";
      entry[key] ??= this.buildResultHtml(raw, mobile, entry.standard, badgeStyle);
      return { html: entry[key], cssClass: entry.cssClass, style: entry.style };
    },

    get visibleMeetCount() {
      return this.contextMeetId || this.selectedMeetIds.length
        ? new Set(this.displayResults.map((result) => result.meet_id).filter(Boolean)).size
        : this.swimmer?.meet_count || 0;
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

    rebuildResultInsights(results) {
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
      const insights = results.map((result, index) => {
        const insight = { key: index, improvementSeconds: null, sparklinePoints: "" };
        const seconds = Number(result?.time_seconds);
        if (Number.isNaN(seconds) || seconds <= 0) {
          return insight;
        }
        const key = this.eventKey(result);
        const parsedDate = Date.parse(String(result?.meet_date || ""));
        let entries = groupedByEvent.get(key);
        if (!entries) {
          entries = [];
          groupedByEvent.set(key, entries);
        }
        entries.push({
          index,
          insight,
          seconds,
          timestamp: Number.isNaN(parsedDate) ? null : parsedDate,
          roundRank: roundOrder(result?.round_name),
        });
        return insight;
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
          current.insight.improvementSeconds = previous.seconds - current.seconds;
        }

        const sparklineValues = entries.slice(-5).map((entry) => entry.seconds);
        const sparklinePoints = this.buildSparklinePoints(sparklineValues);
        for (const entry of entries) {
          entry.insight.sparklinePoints = sparklinePoints;
        }
      }
      results.forEach((result, index) => { result.insight = insights[index]; });
    },

    resultInsight(result) {
      return result?.insight || { improvementSeconds: null, sparklinePoints: "" };
    },

    improvementLabel(result) {
      const delta = Number(this.resultInsight(result).improvementSeconds);
      if (Number.isNaN(delta) || Math.abs(delta) < 0.01) {
        return "";
      }
      const direction = delta > 0 ? "↓" : "↑";
      return `${direction} ${Math.abs(delta).toFixed(2)}s`;
    },

    improvementClass(result) {
      const delta = Number(this.resultInsight(result).improvementSeconds);
      if (Number.isNaN(delta) || Math.abs(delta) < 0.01) {
        return "";
      }
      return delta > 0 ? "faster" : "slower";
    },

    sparklinePoints(result) {
      return this.resultInsight(result).sparklinePoints || "";
    },

    standardTooltip(label, profile) {
      if (profile === "current_comparison") return "Compared with the club's current cuts and competition age; this is not the swim's historical rating.";
      if (profile === "club_standard") return `${label} club achievement time.`;
      const descriptions = {
        AAAA: "AAAA is an elite national cut for this age group.",
        AAA: "AAA is a top-tier national cut for this age group.",
        AA: "AA is a strong national-level cut for this age group.",
        A: "A is above-average national performance for this age group.",
        BB: "BB is a developing national benchmark for this age group.",
        B: "B is an entry national benchmark for this age group.",
        Regionals: "Regional qualifier for Illinois championship standards.",
        "Age Groups": "Age Groups qualifier for Illinois championship standards.",
        None: "No applied standard is shown for this swim.",
      };
      if (String(label || "").includes("Senior")) return `${label} qualifying time.`;
      if (String(label || "").includes("Regionals")) return `${label} qualifying time.`;
      return descriptions[label] || (label ? `${label} achievement time.` : descriptions.None);
    },

    get availableSeasonOptions() {
      return this.detail?.available_season_options || [];
    },

    get availableMeets() {
      return this.detail?.available_meets || [];
    },

    get filteredAvailableMeets() {
      return SwimLib.filterMeets(this.availableMeets, this.meetSearch);
    },

    renderMeetOptions() {
      const list = this.$refs.meetOptions;
      if (!list) return;
      const previous = meetOptionViews.get(list) || new Map();
      const next = new Map();
      const checkedIds = new Set(this.selectedMeetIds.map(String));
      const nodes = this.filteredAvailableMeets.map((meet) => {
        const key = Alpine.raw(meet);
        const id = String(meet.meet_id);
        let option = previous.get(key);
        if (!option) {
          const label = meetOptionTemplate.content.firstElementChild.cloneNode(true);
          const [input, text] = label.children;
          const [name, date] = text.children;
          input.value = id;
          option = { label, input, name, date };
        }
        const name = String(meet.name ?? "");
        const date = this.formatDate(meet.start_date);
        if (option.name.textContent !== name) option.name.textContent = name;
        if (option.date.textContent !== date) option.date.textContent = date;
        option.input.checked = checkedIds.has(id);
        next.set(key, option);
        return option.label;
      });
      if (list.children.length !== nodes.length || nodes.some((node, index) => list.children[index] !== node)) {
        const focused = list.contains(document.activeElement) ? document.activeElement : null;
        Alpine.mutateDom(() => list.replaceChildren(...nodes));
        if (focused && list.contains(focused)) focused.focus({ preventScroll: true });
      }
      meetOptionViews.set(list, next);
    },

    swimmerMeta(swimmer) {
      if (this.contextMeetId) return "";
      const groups = Array.isArray(swimmer?.current_groups) ? swimmer.current_groups : [];
      const parts = [swimmer?.gender, groups.join(", ") || swimmer?.age_group].filter(Boolean);
      if (swimmer?.last_synced_at) {
        parts.push(`Updated ${SwimLib.formatDateTime(swimmer.last_synced_at)}`);
      }
      return parts.join(" • ");
    },

    classifyStandard(result) {
      return SwimLib.classifyStandard(result, this.swimmer || {});
    },

    standardBadges(result, national) {
      const badges = [{ label: national.label || "None", cssClass: national.cssClass, appearance: national.appearance }];
      if (result.regional_qualified && !result.age_group_qualified) {
        badges.push({ label: result.regional_label || "Regionals", cssClass: "cutoff-regional", appearance: result.regional_appearance });
      }
      if (result.age_group_qualified && national.label !== "Age Groups") {
        badges.push({ label: result.age_group_label || "Age Groups", cssClass: "cutoff-age-group", appearance: result.age_group_appearance });
      }
      const seniorChampionshipQualified = (result.senior_cuts || []).some(
        (cut) => cut.qualified && cut.style === "cutoff-age-group",
      );
      for (const cut of (result.senior_cuts || [])) {
        if (seniorChampionshipQualified && cut.style === "cutoff-regional") continue;
        if (cut.qualified) {
          badges.push({ label: cut.label, cssClass: cut.style || "cutoff-age-group", appearance: cut.appearance });
        }
      }
      for (const badge of (result.current_comparison?.club_achievements || [])) {
        badges.push({ label: `Current: ${badge.label}`, cssClass: badge.css_class,
          appearance: badge.appearance, profile: "current_comparison" });
      }
      return badges;
    },

    buildResultHtml(result, mobile, standard, badgeStyle) {
      const esc = SwimLib.escapeHtml;
      const event = esc(result.event_name || "Unknown event");
      const course = `<span class="course-pill">${esc(result.event_course || "—")}</span>`;
      const meet = esc(result.is_manual_pb ? "—" : (result.meet_name || "Unknown meet"));
      const date = esc(result.is_manual_pb ? "—" : this.formatDate(result.meet_date));
      const time = esc(this.formatTime(result));
      const round = esc(result.round_name || "—");
      const place = esc(result.place_text || "—");
      const improvement = this.improvementLabel(result);
      const delta = improvement ? `<span class="time-delta ${esc(this.improvementClass(result))}">${esc(improvement)}</span>` : "";
      const badges = this.standardBadges(result, standard).map((badge) => {
        const description = this.standardTooltip(badge.label, badge.profile);
        const basis = result.standards_basis;
        const historical = basis?.kind === "historical" && badge.profile !== "current_comparison";
        const edition = badge.cssClass?.startsWith("cutoff-")
          ? [...new Set((basis?.illinois || []).map(item => item.source_season))].join(", ")
          : basis?.national?.source_season;
        const tooltip = esc(historical ? `${description} Season group ${basis.age_group}${edition ? ` · ${edition}` : ''}.` : description);
        return `<span class="status-pill standard-tip ${esc(badge.cssClass)}" style="${esc(badgeStyle(badge.appearance))}" data-tooltip="${tooltip}" title="${tooltip}" tabindex="0">${esc(badge.label)}</span>`;
      }).join("");
      const key = result.insight.key;
      if (mobile) {
        return `<div><strong>${event}</strong>${course}</div><p><span>${time}</span>${delta}</p>
          <dl><div><dt>Meet</dt><dd>${meet}</dd></div><div><dt>Date</dt><dd>${date}</dd></div><div><dt>Round</dt><dd>${round}</dd></div><div><dt>Place</dt><dd>${place}</dd></div></dl>
          <div class="result-mobile-status"><div class="standard-badge-stack">${badges}</div><span>${esc(result.flags || 'No flags')}</span></div>
          ${result.is_manual_pb ? '' : `<button type="button" class="button-secondary" data-analyze-result="${key}">Analyze this event</button>`}`;
      }
      const eventMain = `<span class="event-cell-main">${course}<span>${event}</span></span>`;
      const points = this.sparklinePoints(result);
      const sparkline = points ? `<svg class="event-sparkline" viewBox="0 0 56 18" preserveAspectRatio="none"><polyline points="${esc(points)}"></polyline></svg>` : "";
      const eventCell = result.is_manual_pb ? eventMain : `<button type="button" class="event-cell event-cell-button" data-analyze-result="${key}" title="${esc(`Open analysis for ${result.event_name || 'this event'}`)}">${eventMain}${sparkline}</button>`;
      const flags = result.flags ? String(result.flags).split(',').filter(Boolean).map(flag => `<span class="flag-pill">${esc(flag)}</span>`).join('') : '—';
      return `<td><span>${meet}</span></td><td>${date}</td><td>${eventCell}</td><td><div class="time-cell"><span>${time}</span>${delta}</div></td><td><div class="standard-badge-stack">${badges}</div></td><td>${round}</td><td>${place}</td><td>${flags}</td>`;
    },

    formatTime(result) {
      return SwimLib.formatTime(result);
    },

    formatDate(value) {
      return SwimLib.formatDate(value);
    },

  }));
});
