document.addEventListener("alpine:init", () => {
  Alpine.data("appNav", () => ({
    mobileOpen: false,
    collapsed: false,
    mobileTrigger: null,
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
      if (event.key === "Escape" && this.mobileOpen) {
        event.preventDefault();
        this.closeMobile();
      }
    },

    isMobile() {
      return window.matchMedia("(max-width: 1040px)").matches;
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

    openMobile(trigger = null) {
      if (!this.isMobile()) {
        return;
      }
      this.mobileTrigger = trigger;
      this.mobileOpen = true;
      this.$nextTick(() => {
        const firstLink = document.querySelector("#mobile-navigation a, #mobile-navigation button");
        firstLink?.focus();
      });
    },

    closeMobile() {
      const shouldRestoreFocus = this.mobileOpen;
      this.mobileOpen = false;
      if (shouldRestoreFocus) {
        this.$nextTick(() => this.mobileTrigger?.focus());
      }
    },

    trapFocus(event) {
      const drawer = document.getElementById("mobile-navigation");
      if (!drawer) {
        return;
      }
      const focusable = [...drawer.querySelectorAll("a[href], button:not([disabled])")];
      if (!focusable.length) {
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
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
