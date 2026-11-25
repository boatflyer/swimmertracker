SwimLib.registerComponents(() => {
  Alpine.data("settingsWorkspace", () => ({
    sections: [],
    section: "season",
    search: "",
    pathname: "",
    localNavigation: null,

    init() {
      this.pathname = location.pathname;
      this.sections = Array.from(this.$root.querySelectorAll("[data-settings-section]"), node => ({
        id: node.dataset.settingsSection,
        label: node.dataset.settingsLabel || node.querySelector("h2").textContent.trim(),
        keywords: node.dataset.settingsKeywords || "",
      }));
      if (this.$root.hasAttribute("data-settings-server")) return;
      this.applyNavigationUrl(location.href);
      this.localNavigation = event => {
        const url = new URL(event.detail.url, location.href);
        if (!this.$root.isConnected || url.pathname !== this.pathname
          || Array.from(url.searchParams.keys()).some(key => key !== "section")) return;
        event.preventDefault();
        this.applyNavigationUrl(url.href);
        const mode = event.detail.historyMode;
        if (mode === "push") history.pushState({appNavigation: true}, "", url.href);
        if (mode === "replace") history.replaceState({appNavigation: true}, "", url.href);
      };
      document.addEventListener("swimresults:local-navigation", this.localNavigation);
    },

    destroy() {
      if (this.localNavigation) {
        document.removeEventListener("swimresults:local-navigation", this.localNavigation);
      }
    },

    applyNavigationUrl(value) {
      const requested = new URL(value, location.href).searchParams.get("section");
      this.section = this.sections.some(item => item.id === requested) ? requested : (this.$root.dataset.settingsDefault || this.sections[0]?.id);
      this.search = "";
    },

    sectionUrl(id) {
      return `${this.pathname}?${new URLSearchParams({section: id})}`;
    },

    get matchingSections() {
      const words = this.search.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
      return this.sections.filter(item => {
        const text = `${item.label} ${item.keywords}`.toLocaleLowerCase();
        return words.every(word => text.includes(word));
      });
    },

    get visibleSection() {
      const matches = this.matchingSections;
      return matches.find(item => item.id === this.section)?.id || matches[0]?.id || null;
    },

    clearSearch() {
      this.search = "";
      this.$refs.searchInput.focus();
    },
  }));
  Alpine.data("brandingEditor", () => ({
    initial: {}, themes: [], displayName: "", shortName: "", themeKey: "warm",
    logoUrl: "", removeLogo: false, reader: null, error: "",
    init() {
      this.initial = JSON.parse(this.$el.querySelector("[data-branding]").textContent);
      this.themes = this.initial.themes;
      this.displayName = this.initial.display_name;
      this.shortName = this.initial.short_name;
      this.themeKey = this.initial.theme_key;
      this.logoUrl = this.initial.logo_url;
    },
    get selectedTheme() { return this.themes.find(item => item.key === this.themeKey) || this.themes[0] || {}; },
    previewLogo(event) {
      this.reader?.abort();
      this.error = "";
      const file = event.target.files[0];
      if (!file) return;
      if (file.size > 1024 * 1024 || !["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
        this.error = "Choose a PNG, JPEG, or WebP logo smaller than 1 MB.";
        event.target.value = "";
        return;
      }
      this.reader = new FileReader();
      this.reader.onload = () => { this.logoUrl = this.reader.result; this.removeLogo = false; };
      this.reader.onerror = () => { this.error = "The logo could not be read."; };
      this.reader.readAsDataURL(file);
    },
    clearLogo() { this.reader?.abort(); this.$refs.logoInput.value = ""; this.logoUrl = ""; this.removeLogo = true; },
    destroy() { this.reader?.abort(); },
  }));

});
