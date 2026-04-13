document.addEventListener("alpine:init", () => {
  Alpine.data("appNav", () => ({
    mobileOpen: false,
    collapsed: false,
    storageKey: "swimresults.navCollapsed",

    init() {
      this.restoreCollapsedState();
      this.onResize = this.handleResize.bind(this);
      this.onKeydown = this.handleKeydown.bind(this);
      window.addEventListener("resize", this.onResize);
      window.addEventListener("keydown", this.onKeydown);
      this.$watch("mobileOpen", (isOpen) => {
        document.body.style.overflow = isOpen ? "hidden" : "";
      });
    },

    destroy() {
      if (this.onResize) {
        window.removeEventListener("resize", this.onResize);
      }
      if (this.onKeydown) {
        window.removeEventListener("keydown", this.onKeydown);
      }
      document.body.style.overflow = "";
    },

    handleKeydown(event) {
      if (event.key === "Escape") {
        this.closeMobile();
      }
    },

    isMobile() {
      return window.matchMedia("(max-width: 768px)").matches;
    },

    handleResize() {
      if (!this.isMobile()) {
        this.closeMobile();
        this.restoreCollapsedState();
      }
    },

    restoreCollapsedState() {
      if (this.isMobile()) {
        this.collapsed = false;
        return;
      }
      try {
        this.collapsed = window.localStorage.getItem(this.storageKey) === "1";
      } catch (error) {
        this.collapsed = false;
      }
    },

    openMobile() {
      if (!this.isMobile()) {
        return;
      }
      this.mobileOpen = true;
    },

    closeMobile() {
      this.mobileOpen = false;
    },

    toggleCollapse() {
      if (this.isMobile()) {
        return;
      }
      this.collapsed = !this.collapsed;
      try {
        window.localStorage.setItem(this.storageKey, this.collapsed ? "1" : "0");
      } catch (error) {
        /* Ignore localStorage access issues. */
      }
    },
  }));
});
