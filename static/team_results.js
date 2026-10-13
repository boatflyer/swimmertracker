document.addEventListener("DOMContentLoaded", () => {
  const views = new Set(["swimmers", "group-sheet"]);
  const cache = new Map();
  let appMain = null;
  let loadController = null;
  let viewRequestId = 0;
  let refreshFrame = null;

  function viewFromPath(pathname) {
    return pathname.includes("/team-results/group-sheet") || pathname.endsWith("/spreadsheet")
      ? "group-sheet"
      : "swimmers";
  }

  function saveLastView(view) {
    try {
      window.localStorage.setItem("swimresults.teamResultsView", view);
    } catch {
      return;
    }
  }

  function updateNavigation(view) {
    const prefix = document.querySelector('meta[name="swimresults-club-prefix"]')?.content || "";
    document.querySelectorAll("[data-team-results-nav]").forEach((link) => {
      link.href = `${prefix}/team-results/${view}`;
    });
    document.querySelectorAll(".team-results-tabs").forEach((tabs) => {
      tabs.dataset.activeView = view;
      tabs.querySelectorAll("[data-team-results-view]").forEach((link) => {
        const active = link.dataset.teamResultsView === view;
        link.classList.toggle("active", active);
        link.setAttribute("aria-current", active ? "page" : "false");
      });
    });
  }

  function pageMetadata(documentNode, root, url) {
    return {
      root,
      initialUrl: url,
      title: documentNode.title,
      bodyClass: documentNode.body.className,
      htmlClass: documentNode.documentElement.className,
      initialized: false,
    };
  }

  async function loadView(view, url) {
    loadController?.abort();
    const controller = new AbortController();
    loadController = controller;
    const response = await fetch(url, {
      headers: { Accept: "text/html", "X-Requested-With": "fetch" },
      signal: controller.signal,
    });
    SwimLib.requireCurrentBuild(response);
    if (!response.ok) throw new Error("The requested Team Results view could not be loaded.");
    const documentNode = new DOMParser().parseFromString(await response.text(), "text/html");
    const sourceRoot = documentNode.querySelector(`[data-team-results-page="${view}"]`);
    if (!sourceRoot || !appMain) throw new Error("The requested Team Results view was incomplete.");
    const bootstrap = window.SwimBootstrap?.prepare(documentNode, response.url || url, controller.signal);
    await SwimLib.loadPageAssets(documentNode, controller.signal);
    const root = document.importNode(sourceRoot, true);
    window.SwimBootstrap?.attach(root, bootstrap);
    root.hidden = true;
    appMain.append(root);
    const entry = pageMetadata(documentNode, root, response.url || url);
    cache.set(view, entry);
    return entry;
  }

  function applyPageMetadata(entry) {
    document.title = entry.title;
    document.body.className = entry.bodyClass;
    document.documentElement.className = entry.htmlClass;
  }

  function refreshViewContext(entry) {
    if (refreshFrame !== null) window.cancelAnimationFrame(refreshFrame);
    refreshFrame = window.requestAnimationFrame(() => {
      refreshFrame = null;
      if (!entry.root.isConnected) return;
      const data = window.Alpine?.$data ? window.Alpine.$data(entry.root) : null;
      if (typeof data?.updateShareContext === "function") data.updateShareContext();
      if (typeof data?.renderStandardsBand === "function") data.renderStandardsBand();
      if (typeof data?.renderTable === "function") data.renderTable();
      if (typeof data?.setImmersiveMode === "function") data.setImmersiveMode(false);
      window.dispatchEvent(new Event("resize"));
    });
  }

  async function animateOut(root) {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    await root.animate(
      [
        { opacity: 1, transform: "translateX(0)" },
        { opacity: 0, transform: "translateX(-10px)" },
      ],
      { duration: 130, easing: "ease-in", fill: "forwards" },
    ).finished;
  }

  function animateIn(root) {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    root.animate(
      [
        { opacity: 0, transform: "translateX(10px)" },
        { opacity: 1, transform: "translateX(0)" },
      ],
      { duration: 180, easing: "cubic-bezier(.2,.7,.3,1)" },
    );
  }

  async function showView(view, requestedUrl, { pushHistory = true } = {}) {
    if (!views.has(view) || !appMain) return;
    const requestId = ++viewRequestId;
    const currentRoot = appMain.querySelector("[data-team-results-page]:not([hidden])");
    const currentView = currentRoot?.dataset.teamResultsPage || viewFromPath(location.pathname);
    if (currentView === view && currentRoot) {
      const currentData = window.Alpine?.$data ? window.Alpine.$data(currentRoot) : null;
      if (typeof currentData?.applyNavigationUrl === "function") {
        await currentData.applyNavigationUrl(requestedUrl);
      }
      if (pushHistory) history.pushState({ teamResultsView: view }, "", requestedUrl);
      refreshViewContext(cache.get(view) || { root: currentRoot });
      return;
    }

    const targetEntry = cache.get(view) || await loadView(view, requestedUrl);
    if (requestId !== viewRequestId || !targetEntry.root.isConnected) return;
    const targetUrl = requestedUrl;

    updateNavigation(view);
    await animateOut(currentRoot);
    if (requestId !== viewRequestId) return;
    if (currentRoot) {
      currentRoot.hidden = true;
      currentRoot.getAnimations().forEach((animation) => animation.cancel());
    }

    applyPageMetadata(targetEntry);
    if (pushHistory) history.pushState({ teamResultsView: view }, "", targetUrl);
    const firstInitialization = !targetEntry.initialized;
    if (!targetEntry.initialized && window.Alpine?.initTree) {
      window.Alpine.initTree(targetEntry.root);
      targetEntry.initialized = true;
    }
    const targetData = window.Alpine?.$data ? window.Alpine.$data(targetEntry.root) : null;
    if (firstInitialization && targetData?.initialization
        && new URL(targetEntry.initialUrl, location.href).href === new URL(targetUrl, location.href).href) {
      await targetData.initialization;
    } else if (typeof targetData?.applyNavigationUrl === "function") {
      await targetData.applyNavigationUrl(targetUrl);
    }
    if (requestId !== viewRequestId || !targetEntry.root.isConnected) return;
    targetEntry.root.hidden = false;
    refreshViewContext(targetEntry);
    animateIn(targetEntry.root);
    saveLastView(view);
  }

  function lastSavedView() {
    let lastView = "swimmers";
    try {
      lastView = window.localStorage.getItem("swimresults.teamResultsView") || lastView;
    } catch {
      lastView = "swimmers";
    }
    if (!views.has(lastView)) lastView = "swimmers";
    return lastView;
  }

  function initializeWorkspace() {
    loadController?.abort();
    loadController = null;
    viewRequestId += 1;
    if (refreshFrame !== null) {
      window.cancelAnimationFrame(refreshFrame);
      refreshFrame = null;
    }
    appMain = document.querySelector(".app-main");
    cache.clear();
    const initialRoot = appMain?.querySelector("[data-team-results-page]");
    if (!initialRoot) {
      updateNavigation(lastSavedView());
      return;
    }

    const initialView = initialRoot.dataset.teamResultsPage || viewFromPath(location.pathname);
    cache.set(initialView, {
      root: initialRoot,
      title: document.title,
      bodyClass: document.body.className,
      htmlClass: document.documentElement.className,
      initialized: true,
    });
    updateNavigation(initialView);
    saveLastView(initialView);
  }

  window.SwimTeamResultsWorkspace = {
    canHandle(pathname) {
      const targetView = viewFromPath(pathname);
      const isTeamResultsPath = pathname.includes("/team-results/") || pathname.endsWith("/spreadsheet");
      return isTeamResultsPath && views.has(targetView) && Boolean(appMain?.querySelector("[data-team-results-page]"));
    },
  };

  initializeWorkspace();
  document.addEventListener("swimresults:navigation", initializeWorkspace);

  document.addEventListener("click", (event) => {
    if (!(event.target instanceof Element)) return;
    const link = event.target.closest("a[data-team-results-view]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const view = link.dataset.teamResultsView || "swimmers";
    if (!views.has(view)) return;
    const allowed = document.dispatchEvent(new CustomEvent("swimresults:before-navigation", {
      cancelable: true,
      detail: { url: link.href },
    }));
    if (!allowed) {
      event.preventDefault();
      return;
    }
    event.preventDefault();
    showView(view, link.href).catch((error) => {
      if (error?.name === "AbortError") return;
      window.location.href = link.href;
    });
  });

  window.addEventListener("popstate", () => {
    if (!window.SwimTeamResultsWorkspace.canHandle(location.pathname)) return;
    const view = viewFromPath(location.pathname);
    showView(view, location.href, { pushHistory: false }).catch((error) => {
      if (error?.name !== "AbortError") location.reload();
    });
  });
});
