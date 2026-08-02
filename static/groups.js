document.addEventListener("alpine:init", () => {
  Alpine.data("groupsManager", () => ({
    groups: [],
    swimmers: [],
    swimmersLoaded: false,

    editorOpen: false,
    editorMode: "create", // "create" | "edit"
    editorError: "",
    editingGroupId: null,
    editorName: "",
    editorDescription: "",
    editorTrigger: null,
    bodyOverflowBeforeEditor: "",

    selectedIds: new Set(),
    membersLoading: false,
    membersLoaded: false,
    membersLoadVersion: 0,
    savingMembers: false,
    message: "",
    error: "",

    searchText: "",
    filterGender: "",
    filterAgeGroup: "",
    filterMembership: "all",

    init() {
      // Initial groups list is rendered server-side into a JSON island so
      // the page works even before the swimmers fetch completes.
      const node = document.getElementById("groups-bootstrap-data");
      if (node) {
        try {
          const parsed = JSON.parse(node.textContent || "[]");
          if (Array.isArray(parsed)) {
            this.groups = parsed;
          }
        } catch (_err) {
          /* ignore — we'll refresh from the API anyway */
        }
      }
      this.loadSwimmers();
    },

    destroy() {
      this.membersLoadVersion += 1;
      if (this.editorOpen) {
        document.body.style.overflow = this.bodyOverflowBeforeEditor;
      }
    },

    csrf() {
      if (window.SwimContext?.csrfToken) {
        return window.SwimContext.csrfToken;
      }
      const input = document.querySelector('input[name="csrf_token"]');
      return input ? input.value : "";
    },

    async loadSwimmers() {
      if (this.swimmersLoaded) return true;
      try {
        const data = await SwimLib.fetchJson(SwimLib.clubUrl("/api/swimmers"));
        this.swimmers = Array.isArray(data?.swimmers) ? data.swimmers : [];
        this.swimmersLoaded = true;
        return true;
      } catch (err) {
        this.error = "We couldn't load the swimmer roster. Refresh the page and try again.";
        return false;
      }
    },

    async refreshGroups() {
      try {
        const data = await SwimLib.fetchJson(SwimLib.clubUrl("/manage/groups"));
        this.groups = Array.isArray(data?.groups) ? data.groups : [];
      } catch (err) {
        this.error = "We couldn't refresh the groups. Try again in a moment.";
      }
    },

    openCreate(trigger = null) {
      this.editorMode = "create";
      this.editingGroupId = null;
      this.editorName = "";
      this.editorDescription = "";
      this.selectedIds = new Set();
      this.membersLoadVersion += 1;
      this.membersLoading = false;
      this.membersLoaded = false;
      this.editorError = "";
      this.showEditor(trigger);
    },

    openEdit(group, trigger = null) {
      this.editorMode = "edit";
      this.editingGroupId = group.group_id;
      this.editorName = group.name || "";
      this.editorDescription = group.description || "";
      this.editorError = "";
      this.showEditor(trigger);
      void this.loadMembers(group.group_id);
    },

    showEditor(trigger = null) {
      this.editorTrigger = trigger || document.activeElement;
      this.bodyOverflowBeforeEditor = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      this.editorOpen = true;
      this.$nextTick(() => {
        (this.$refs.editorInitialFocus || this.$refs.editorDialog)?.focus();
      });
    },

    closeEditor() {
      if (!this.editorOpen) return;
      const trigger = this.editorTrigger;
      this.membersLoadVersion += 1;
      this.membersLoading = false;
      this.membersLoaded = false;
      this.editorOpen = false;
      this.editorError = "";
      document.body.style.overflow = this.bodyOverflowBeforeEditor;
      this.editorTrigger = null;
      this.$nextTick(() => trigger?.focus());
    },

    trapEditorFocus(event) {
      const dialog = this.$refs.editorDialog;
      if (!dialog) return;
      const focusable = [...dialog.querySelectorAll(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      )].filter((element) => element.offsetParent !== null);
      if (!focusable.length) {
        event.preventDefault();
        dialog.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (!dialog.contains(document.activeElement)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      } else if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    },

    async loadMembers(groupId) {
      const loadVersion = this.membersLoadVersion + 1;
      this.membersLoadVersion = loadVersion;
      this.membersLoading = true;
      this.membersLoaded = false;
      this.selectedIds = new Set();
      try {
        const swimmersLoaded = await this.loadSwimmers();
        if (loadVersion !== this.membersLoadVersion || Number(groupId) !== Number(this.editingGroupId)) {
          return;
        }
        if (!swimmersLoaded) {
          this.editorError = "Members cannot be edited until the swimmer roster loads.";
          return;
        }
        const data = await SwimLib.fetchJson(SwimLib.clubUrl(`/manage/groups/${groupId}/members`));
        if (loadVersion !== this.membersLoadVersion || Number(groupId) !== Number(this.editingGroupId)) {
          return;
        }
        this.selectedIds = new Set((data?.swimmer_ids || []).map(Number));
        this.membersLoaded = true;
      } catch (err) {
        if (loadVersion === this.membersLoadVersion) {
          this.editorError = "We couldn't load this group's swimmers. Close the editor and try again.";
        }
      } finally {
        if (loadVersion === this.membersLoadVersion) {
          this.membersLoading = false;
        }
      }
    },

    get filteredSwimmers() {
      const needle = this.searchText.trim().toLowerCase();
      const gender = this.filterGender;
      const ageGroup = this.filterAgeGroup;
      const membership = this.filterMembership;
      return this.swimmers.filter((s) => {
        if (gender && s.gender !== gender) return false;
        if (ageGroup && s.age_group !== ageGroup) return false;
        if (needle && !(s.name || "").toLowerCase().includes(needle)) return false;
        if (membership === "members" && !this.selectedIds.has(s.swimmer_id)) return false;
        if (membership === "non_members" && this.selectedIds.has(s.swimmer_id)) return false;
        return true;
      });
    },

    get allFilteredSelected() {
      const filtered = this.filteredSwimmers;
      if (!filtered.length) return false;
      return filtered.every((s) => this.selectedIds.has(s.swimmer_id));
    },

    toggleOne(swimmerId, checked) {
      const next = new Set(this.selectedIds);
      if (checked) next.add(swimmerId);
      else next.delete(swimmerId);
      this.selectedIds = next;
    },

    toggleSelectAllFiltered(checked) {
      const next = new Set(this.selectedIds);
      for (const s of this.filteredSwimmers) {
        if (checked) next.add(s.swimmer_id);
        else next.delete(s.swimmer_id);
      }
      this.selectedIds = next;
    },

    clearSelection() {
      this.selectedIds = new Set();
    },

    async saveMeta() {
      this.editorError = "";
      const body = {
        csrf_token: this.csrf(),
        name: this.editorName.trim(),
        description: this.editorDescription.trim(),
      };
      if (!body.name) {
        this.editorError = "Name is required.";
        return;
      }
      try {
        if (this.editorMode === "create") {
          const resp = await fetch(SwimLib.clubUrl("/manage/groups"), {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRF-Token": this.csrf() },
            body: JSON.stringify(body),
          });
          const payload = await this._readJsonOrError(resp);
          if (!resp.ok) {
            this.editorError = payload?.error || `HTTP ${resp.status}`;
            return;
          }
          this.editingGroupId = payload.group_id;
          this.editorMode = "edit";
          this.message = `Created "${body.name}".`;
          await this.refreshGroups();
          await this.loadMembers(this.editingGroupId);
        } else {
          const resp = await fetch(SwimLib.clubUrl(`/manage/groups/${this.editingGroupId}`), {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRF-Token": this.csrf() },
            body: JSON.stringify(body),
          });
          const payload = await this._readJsonOrError(resp);
          if (!resp.ok) {
            this.editorError = payload?.error || `HTTP ${resp.status}`;
            return;
          }
          this.message = "Group details saved.";
          await this.refreshGroups();
        }
      } catch (err) {
        this.editorError = "The group could not be saved. Check its name and try again.";
      }
    },

    async _readJsonOrError(resp) {
      // Some auth/redirect paths reply with HTML; fall back to a synthetic
      // error object instead of throwing a confusing JSON parse error.
      const contentType = (resp.headers.get("content-type") || "").toLowerCase();
      if (!contentType.includes("application/json")) {
        return { error: `Server returned ${resp.status} ${resp.statusText || ""}`.trim() };
      }
      try {
        return await resp.json();
      } catch (_err) {
        return { error: `Could not parse response (HTTP ${resp.status}).` };
      }
    },

    async saveMembers() {
      if (!this.editingGroupId || this.membersLoading || !this.membersLoaded || this.savingMembers) return;
      this.savingMembers = true;
      this.editorError = "";
      try {
        const resp = await fetch(SwimLib.clubUrl(`/manage/groups/${this.editingGroupId}/members`), {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": this.csrf() },
          body: JSON.stringify({
            csrf_token: this.csrf(),
            swimmer_ids: Array.from(this.selectedIds),
          }),
        });
        const payload = await this._readJsonOrError(resp);
        if (!resp.ok) {
          this.editorError = payload?.error || `HTTP ${resp.status}`;
          return;
        }
        this.message = `Saved ${payload.member_count} member${payload.member_count === 1 ? "" : "s"}.`;
        await this.refreshGroups();
      } catch (err) {
        this.editorError = "The swimmer list could not be saved. Try again in a moment.";
      } finally {
        this.savingMembers = false;
      }
    },

    async confirmDelete(group) {
      if (!confirm(`Delete group "${group.name}"? Memberships are removed; swimmers themselves are not affected.`)) return;
      try {
        const resp = await fetch(SwimLib.clubUrl(`/manage/groups/${group.group_id}/delete`), {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": this.csrf() },
          body: JSON.stringify({ csrf_token: this.csrf() }),
        });
        const payload = await this._readJsonOrError(resp);
        if (!resp.ok) {
          this.error = payload?.error || `HTTP ${resp.status}`;
          return;
        }
        this.message = `Deleted "${group.name}".`;
        await this.refreshGroups();
      } catch (err) {
        this.error = "The group could not be deleted. Refresh the page and try again.";
      }
    },

    formatDate(value) {
      if (!value) return "—";
      try {
        const d = new Date(value);
        return Number.isNaN(d.valueOf()) ? value : d.toLocaleString();
      } catch (_) {
        return value;
      }
    },
  }));
});
