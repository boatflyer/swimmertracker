SwimLib.registerComponents(() => {
  Alpine.data("standardManager", () => ({
    standards: [], error: "", busy: false, deleteTarget: null, controller: null,
    init() { this.standards = JSON.parse(this.$root.querySelector("[data-standard-sets]").textContent); },
    destroy() { this.controller?.abort(); },
    copyUrl(item) { return SwimLib.clubUrl(`/manage/standards/new?copy_from=${encodeURIComponent(item.standard_set_id)}${item.scope === "global" ? "" : "&new_version=1"}`); },
    viewUrl(item) { return SwimLib.clubUrl(`/manage/standards/${encodeURIComponent(item.standard_set_id)}`); },
    get visibleStandards() { return this.standards.filter(item => !item.removed); },
    get removedStandards() { return this.standards.filter(item => item.removed); },
    confirmDelete(item) { this.deleteTarget = item; this.$refs.deleteDialog.showModal(); },
    cancelDelete() { this.$refs.deleteDialog.close(); this.deleteTarget = null; },
    async mutate(item, method, body) {
      this.busy = true;
      this.error = "";
      this.controller = new AbortController();
      try {
        const data = await SwimLib.apiRequest(`/api/v1/standard-sets/${encodeURIComponent(item.standard_set_id)}`, {
          method, body: {revision: item.revision, ...body}, key: crypto.randomUUID(), signal: this.controller.signal,
        });
        SwimLib.invalidateStandards();
        return data;
      } catch (error) {
        if (error.name !== "AbortError") this.error = error.message;
        return null;
      } finally { this.busy = false; }
    },
    async apply(item, enabled) {
      const previous = item.enabled;
      item.enabled = enabled;
      const data = await this.mutate(item, "PATCH", {enabled});
      if (data) {
        Object.assign(item, data);
      }
      else item.enabled = previous;
    },
    async remove() {
      const item = this.deleteTarget;
      if (!item) return;
      const data = await this.mutate(item, "DELETE", {});
      if (data) {
        if (data.removed) Object.assign(item, data);
        else this.standards = this.standards.filter(row => row.standard_set_id !== item.standard_set_id);
        this.deleteTarget = null;
        this.$refs.deleteDialog.close();
      }
    },
  }));

  Alpine.data("standardEditor", () => ({
    palette: [], colorGrid: [], colorTarget: null, colorFocus: 0, copySource: null, sourceUrls: [],
    ageDraft: [], removeAgeTarget: null,
    appliesFrom: "", appliesThrough: "", history: [], newVersion: false,
    name: "", standardId: null, revision: 0, readOnly: false,
    ageGroups: [], courses: [], events: {}, groups: [], tables: [], course: "SCY", activeKey: "",
    step: "selection", busy: false, error: "", controller: null, removeTarget: null,
    appearanceDefaults: {}, savedState: "", onBeforeNavigation: null, onBeforeUnload: null,
    init() {
      const data = JSON.parse(this.$root.querySelector("[data-standard-editor]").textContent);
      this.ageGroups = data.age_groups; this.courses = data.courses; this.events = data.events;
      this.appearanceDefaults = data.appearance_defaults;
      this.palette = data.palette;
      this.colorGrid = data.color_grid;
      this.copySource = data.copy_source;
      this.newVersion = data.new_version;
      this.history = data.history;
      this.appliesFrom = String(data.current_season);
      const item = data.standard || data.copy_source;
      if (item) {
        this.name = data.copy_source && !this.newVersion ? `${item.name} (club copy)` : item.name;
        this.appliesFrom = item.applies_from_season == null ? "" : String(item.applies_from_season);
        this.appliesThrough = item.applies_through_season == null ? "" : String(item.applies_through_season);
        if (this.newVersion) {
          this.appliesFrom = String(item.applies_through_season == null
            ? Math.max(data.current_season, item.applies_from_season ?? data.current_season) + 1
            : item.applies_through_season + 1);
          this.appliesThrough = "";
        }
        this.standardId = data.standard ? item.standard_set_id : null; this.revision = item.revision;
        this.readOnly = data.standard?.scope === "global";
        this.sourceUrls = item.source_urls || [];
        this.tables = item.tables;
        this.tables.forEach(tab => tab.rows.forEach(row => { row._key = crypto.randomUUID(); }));
        this.groups = [...new Set(this.tables.map(tab => `${tab.gender}|${tab.age_group}`))];
        this.step = "tables";
        this.selectCourse(this.tables.find(tab => tab.course === "SCY")?.course || this.tables[0]?.course || "SCY");
      }
      this.savedState = this.serializeState();
      this.onBeforeNavigation = event => {
        if (this.dirty && !window.confirm("Discard unsaved standard changes?")) event.preventDefault();
      };
      this.onBeforeUnload = event => {
        if (!this.dirty) return;
        event.preventDefault(); event.returnValue = "";
      };
      document.addEventListener("swimresults:before-navigation", this.onBeforeNavigation);
      window.addEventListener("beforeunload", this.onBeforeUnload);
    },
    destroy() {
      this.controller?.abort();
      document.removeEventListener("swimresults:before-navigation", this.onBeforeNavigation);
      window.removeEventListener("beforeunload", this.onBeforeUnload);
    },
    tablePayload() {
      return this.tables.map(tab => ({...tab, rows: tab.rows.map(row => ({
        label: row.label, times: row.times, ...(row.meet_level ? {meet_level: row.meet_level} : {}), ...(row.appearance ? {appearance: row.appearance} : {}),
      }))}));
    },
    serializeState() { return JSON.stringify({name: this.name, appliesFrom: this.appliesFrom, appliesThrough: this.appliesThrough, groups: this.groups, tables: this.tablePayload()}); },
    get dirty() { return !this.readOnly && this.savedState !== this.serializeState(); },
    tableKey(tab) { return `${tab.gender}|${tab.age_group}|${tab.course}`; },
    tabId(tab) { return `standard-age-${this.tableKey(tab).replace(/[^a-z0-9]/gi, '-')}`; },
    tableLabel(tab) { return `${tab.gender === 'M' ? 'Male' : 'Female'} ${tab.age_group}`; },
    get visibleTables() { return this.tables.filter(tab => tab.course === this.course); },
    get activeTable() { return this.visibleTables.find(tab => this.tableKey(tab) === this.activeKey) || null; },
    selectCourse(value) { this.course = value; this.activeKey = this.visibleTables[0] ? this.tableKey(this.visibleTables[0]) : ""; },
    navigateTabs(event, kind) {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      const tabs = [...event.currentTarget.querySelectorAll('[role="tab"]')];
      const index = tabs.indexOf(event.target);
      if (index < 0 || !tabs.length) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
        : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      if (kind === "course") this.selectCourse(this.courses[next]);
      else this.activeKey = this.tableKey(this.visibleTables[next]);
      this.$nextTick(() => tabs[next].focus());
    },
    copyUrl() { return SwimLib.clubUrl(`/manage/standards/new?copy_from=${encodeURIComponent(this.standardId)}${this.readOnly ? "" : "&new_version=1"}`); },
    colorName(row) {
      const color = this.appearanceFor(row).color;
      return color ? this.palette.find(item => item.color === color)?.label
        || this.colorGrid.find(item => item.color === color)?.label || "Custom color" : "No color";
    },
    openColor(row) {
      this.colorTarget = row;
      this.colorFocus = Math.max(0, this.colorGrid.findIndex(item => item.color === this.appearanceFor(row).color));
      this.$refs.colorDialog.showModal();
    },
    closeColor() { this.$refs.colorDialog.close(); this.colorTarget = null; },
    chooseColor(color) { this.setAppearance(this.colorTarget, 'color', color); this.closeColor(); },
    navigateColors(event) {
      const offsets = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -10, ArrowDown: 10};
      if (!(event.key in offsets) && !['Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      this.colorFocus = event.key === 'Home' ? 0 : event.key === 'End' ? this.colorGrid.length - 1
        : Math.max(0, Math.min(this.colorGrid.length - 1, this.colorFocus + offsets[event.key]));
      this.$nextTick(() => this.$refs.colorGrid.querySelectorAll('button')[this.colorFocus].focus());
    },
    get availableAges() {
      return this.ageGroups.flatMap(age => ['F', 'M'].map(gender => ({age_group: age, gender})))
        .filter(tab => !this.groups.includes(`${tab.gender}|${tab.age_group}`));
    },
    openAddAges() { this.ageDraft = []; this.$refs.addAgesDialog.showModal(); },
    closeAddAges() { this.$refs.addAgesDialog.close(); this.ageDraft = []; },
    addAges() {
      const previous = this.activeKey;
      const first = this.ageDraft[0];
      this.groups.push(...this.ageDraft);
      this.createTables();
      this.activeKey = first ? `${first}|${this.course}` : previous;
      this.closeAddAges();
      this.$nextTick(() => document.getElementById(this.tabId(this.activeTable))?.focus());
    },
    confirmRemoveAge(tab) { this.removeAgeTarget = tab; this.$refs.removeAgeDialog.showModal(); },
    cancelRemoveAge() { this.$refs.removeAgeDialog.close(); this.removeAgeTarget = null; },
    removeAge() {
      const target = this.removeAgeTarget;
      const key = `${target.gender}|${target.age_group}`;
      const index = this.visibleTables.findIndex(tab => tab === target);
      this.groups = this.groups.filter(group => group !== key);
      this.tables = this.tables.filter(tab => `${tab.gender}|${tab.age_group}` !== key);
      this.activeKey = this.visibleTables[Math.min(index, this.visibleTables.length - 1)]
        ? this.tableKey(this.visibleTables[Math.min(index, this.visibleTables.length - 1)]) : '';
      this.cancelRemoveAge();
      this.$nextTick(() => this.$refs.addAgesButton.focus());
    },
    confirmDiscard() {
      if (this.dirty) this.$refs.discardDialog.showModal();
      else this.discard();
    },
    async discard() {
      const previous = this.savedState;
      this.savedState = this.serializeState();
      this.$refs.discardDialog.close();
      try { await SwimNavigation.navigate(SwimLib.clubUrl('/manage?section=standards')); }
      catch (error) { this.savedState = previous; if (error.name !== 'AbortError') this.error = error.message; }
    },
    appearanceFor(row) { return row.appearance || this.appearanceDefaults[row.label] || this.appearanceDefaults[""]; },
    rowStyle(row) { return SwimLib.achievementStyle(this.appearanceFor(row)); },
    setAppearance(row, property, value) { row.appearance = {...this.appearanceFor(row), [property]: value}; },
    addAchievement(tab) {
      tab.rows.push({_key: crypto.randomUUID(), label: "", times: {}});
      this.$nextTick(() => this.$root.querySelector('.standards-edit-table tbody tr:last-child .standard-achievement-name input')?.focus());
    },
    confirmRemove(table, row) { this.removeTarget = {table, row}; this.$refs.removeDialog.showModal(); },
    cancelRemove() { this.$refs.removeDialog.close(); this.removeTarget = null; },
    removeAchievement() {
      const {table, row} = this.removeTarget;
      table.rows.splice(table.rows.indexOf(row), 1);
      this.cancelRemove();
    },
    createTables() {
      const existing = new Map(this.tables.map(tab => [this.tableKey(tab), tab]));
      this.tables = this.ageGroups.flatMap(age => ["F", "M"].flatMap(gender => this.groups.includes(`${gender}|${age}`)
        ? this.courses.map(course => existing.get(`${gender}|${age}|${course}`) || {age_group: age, gender, course, rows: []}) : []));
      this.step = "tables"; this.error = ""; this.selectCourse(this.course);
    },
    async save() {
      this.busy = true; this.error = ""; this.controller = new AbortController();
      try {
        const saved = await SwimLib.apiRequest(`/api/v1/standard-sets${this.standardId ? '/' + encodeURIComponent(this.standardId) : ''}`, {
          method: this.standardId ? "PUT" : "POST", body: {name: this.name, revision: this.revision, tables: this.tablePayload(),
            applies_from_season: this.appliesFrom === "" ? null : Number(this.appliesFrom),
            applies_through_season: this.appliesThrough === "" ? null : Number(this.appliesThrough),
            ...(this.newVersion ? {new_version: true} : {}),
            ...(this.copySource ? {copy_from: this.copySource.standard_set_id, copy_revision: this.copySource.revision} : {})},
          key: crypto.randomUUID(), signal: this.controller.signal,
        });
        SwimLib.invalidateStandards();
        this.standardId = saved.standard_set_id; this.revision = saved.revision; this.copySource = null;
        this.savedState = this.serializeState();
        await SwimNavigation.navigate(SwimLib.clubUrl("/manage?section=standards"));
      } catch (error) {
        if (error.name !== "AbortError") this.error = error.message;
      } finally { this.busy = false; }
    },
  }));
});
