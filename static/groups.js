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

    selectedIds: new Set(),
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

    clubPrefix() {
      // The page lives at /club/<slug>/manage. Capture the club prefix so
      // every fetch goes through the tenant-aware route (a bare /manage/...
      // URL trips the auth middleware and redirects to the login page).
      const match = window.location.pathname.match(/^\/club\/[^/]+/);
      return match ? match[0] : "";
    },

    url(path) {
      return `${this.clubPrefix()}${path}`;
    },

    csrf() {
      const meta = document.querySelector('meta[name="csrf-token"]');
      if (meta && meta.getAttribute("content")) {
        return meta.getAttribute("content");
      }
      const input = document.querySelector('input[name="csrf_token"]');
      return input ? input.value : "";
    },

    async loadSwimmers() {
      if (this.swimmersLoaded) return;
      try {
        const data = await SwimLib.fetchJson(this.url("/api/swimmers"));
        this.swimmers = Array.isArray(data?.swimmers) ? data.swimmers : [];
        this.swimmersLoaded = true;
      } catch (err) {
        this.error = `Failed to load swimmers: ${err.message}`;
      }
    },

    async refreshGroups() {
      try {
        const data = await SwimLib.fetchJson(this.url("/manage/groups"));
        this.groups = Array.isArray(data?.groups) ? data.groups : [];
      } catch (err) {
        this.error = `Failed to refresh groups: ${err.message}`;
      }
    },

    openCreate() {
      this.editorMode = "create";
      this.editingGroupId = null;
      this.editorName = "";
      this.editorDescription = "";
      this.selectedIds = new Set();
      this.editorError = "";
      this.editorOpen = true;
    },

    openEdit(group) {
      this.editorMode = "edit";
      this.editingGroupId = group.group_id;
      this.editorName = group.name || "";
      this.editorDescription = group.description || "";
      this.editorError = "";
      this.editorOpen = true;
      this.loadMembers(group.group_id);
    },

    openMembers(group) {
      this.openEdit(group);
    },

    closeEditor() {
      this.editorOpen = false;
      this.editorError = "";
    },

    async loadMembers(groupId) {
      this.selectedIds = new Set();
      try {
        await this.loadSwimmers();
        const data = await SwimLib.fetchJson(this.url(`/manage/groups/${groupId}/members`));
        this.selectedIds = new Set((data?.swimmer_ids || []).map(Number));
      } catch (err) {
        this.editorError = `Failed to load members: ${err.message}`;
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
          const resp = await fetch(this.url("/manage/groups"), {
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
          const resp = await fetch(this.url(`/manage/groups/${this.editingGroupId}`), {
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
        this.editorError = err.message;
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
      if (!this.editingGroupId) return;
      this.savingMembers = true;
      this.editorError = "";
      try {
        const resp = await fetch(this.url(`/manage/groups/${this.editingGroupId}/members`), {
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
        this.editorError = err.message;
      } finally {
        this.savingMembers = false;
      }
    },

    async confirmDelete(group) {
      if (!confirm(`Delete group "${group.name}"? Memberships are removed; swimmers themselves are not affected.`)) return;
      try {
        const resp = await fetch(this.url(`/manage/groups/${group.group_id}/delete`), {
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
        this.error = err.message;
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
