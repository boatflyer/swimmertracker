(() => {
  let navigationController = null;

  function resumeStorageKey(prefix) {
    return `swimresults:${prefix || "club"}:dashboard-action`;
  }

  function pageIsCoach(documentNode) {
    return documentNode.querySelector('meta[name="swimresults-is-coach"]')?.content === "1";
  }

  function clubPrefix(documentNode) {
    return documentNode.querySelector('meta[name="swimresults-club-prefix"]')?.content || "";
  }

  function isDashboardUrl(url, prefix) {
    const normalizedPrefix = String(prefix || "").replace(/\/+$/, "");
    return url.pathname === `${normalizedPrefix}/` || url.pathname === `${normalizedPrefix}/dashboard`;
  }

  function rememberDocument(documentNode, rawUrl) {
    if (!pageIsCoach(documentNode)) return;
    const prefix = clubPrefix(documentNode);
    if (!prefix) return;
    const url = new URL(rawUrl, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith(`${prefix}/`) || isDashboardUrl(url, prefix)) return;
    if (/\/(?:login|logout)$/.test(url.pathname)) return;

    const activeTeamView = documentNode.querySelector("[data-team-results-view].active")?.textContent?.trim();
    const heading = documentNode.querySelector(".app-main h1")?.textContent?.trim();
    const title = String(documentNode.title || "").split("·", 1)[0].trim();
    const action = {
      label: activeTeamView || heading || title || "Previous page",
      detail: "Return to your last working page.",
      href: url.href,
    };
    try {
      localStorage.setItem(resumeStorageKey(prefix), JSON.stringify(action));
    } catch {
      return;
    }
  }

  window.SwimResume = { rememberDocument };

  function isModifiedClick(event) {
    return event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
  }

  function shouldHandleLink(link, event) {
    if (event.defaultPrevented || isModifiedClick(event)) return false;
    if (link.hasAttribute("download") || link.dataset.noDynamic !== undefined) return false;
    if (link.matches("[data-team-results-view]")) return false;
    if (link.target && link.target.toLowerCase() !== "_self") return false;
    if (!link.href || link.origin !== location.origin) return false;
    if (link.pathname.endsWith("/logout") || /(^|\/)static\//.test(link.pathname)) return false;
    if (link.hash && link.pathname === location.pathname && link.search === location.search) return false;
    return true;
  }

  function markPendingLink(link) {
    if (!link.dataset.pendingLabel) return () => {};
    const originalText = link.textContent;
    link.dataset.pending = "true";
    link.setAttribute("aria-busy", "true");
    link.classList.add("is-pending");
    link.textContent = link.dataset.pendingLabel;
    return () => {
      if (!link.isConnected) return;
      link.dataset.pending = "false";
      link.removeAttribute("aria-busy");
      link.classList.remove("is-pending");
      link.textContent = originalText;
    };
  }

  function shouldHandleForm(form) {
    if (form.dataset.noDynamic !== undefined) return false;
    const target = form.getAttribute("target") || "";
    if (target && target.toLowerCase() !== "_self") return false;
    if ((form.getAttribute("method") || "get").toLowerCase() === "dialog") return false;
    const action = new URL(form.getAttribute("action") || location.href, location.href);
    return action.origin === location.origin;
  }

  function requestForForm(form, submitter) {
    const method = (form.getAttribute("method") || "get").toUpperCase();
    const data = submitter ? new FormData(form, submitter) : new FormData(form);
    const url = new URL(form.getAttribute("action") || location.href, location.href);
    if (method === "GET") {
      url.search = new URLSearchParams(data).toString();
      return { url, options: { method: "GET" } };
    }
    return { url, options: { method, body: data } };
  }

  function contentDispositionFilename(header) {
    const utf8Match = header.match(/filename\*=UTF-8''([^;]+)/i);
    if (utf8Match) {
      try {
        return decodeURIComponent(utf8Match[1].replace(/^"|"$/g, ""));
      } catch {
        return utf8Match[1].replace(/^"|"$/g, "");
      }
    }
    const plainMatch = header.match(/filename="?([^";]+)"?/i);
    return plainMatch ? plainMatch[1] : "swimresults-download";
  }

  async function downloadResponse(response) {
    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = contentDispositionFilename(response.headers.get("Content-Disposition") || "");
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  }

  function updateDocumentMetadata(nextDocument) {
    document.title = nextDocument.title || document.title;
    document.documentElement.className = nextDocument.documentElement.className;
    document.body.className = nextDocument.body.className;

    for (const name of [
      "swimresults-csrf-token",
      "swimresults-club-name",
      "swimresults-club-short-name",
      "swimresults-club-prefix",
      "swimresults-is-coach",
    ]) {
      const current = document.querySelector(`meta[name="${name}"]`);
      const next = nextDocument.querySelector(`meta[name="${name}"]`);
      if (current && next) current.content = next.content;
    }

    window.SwimContext = {
      csrfToken: document.querySelector('meta[name="swimresults-csrf-token"]')?.content || "",
      clubName: document.querySelector('meta[name="swimresults-club-name"]')?.content || "",
      clubShortName: document.querySelector('meta[name="swimresults-club-short-name"]')?.content || "",
      clubPrefix: document.querySelector('meta[name="swimresults-club-prefix"]')?.content || "",
      isCoach: document.querySelector('meta[name="swimresults-is-coach"]')?.content === "1",
    };
  }

  function captureScrollState() {
    const main = document.querySelector(".app-main");
    const page = main?.querySelector(".content-page, .admin-page, .help-page, .sheet-root, .results-root");
    return {
      windowY: window.scrollY,
      mainY: main?.scrollTop || 0,
      pageY: page?.scrollTop || 0,
    };
  }

  function restoreScrollState(state) {
    const main = document.querySelector(".app-main");
    const page = main?.querySelector(".content-page, .admin-page, .help-page, .sheet-root, .results-root");
    window.scrollTo(0, state.windowY);
    if (main) main.scrollTop = state.mainY;
    if (page) page.scrollTop = state.pageY;
  }

  function showNavigationError(message) {
    const main = document.querySelector(".app-main");
    if (!main) return;
    let callout = main.querySelector("[data-navigation-error]");
    if (!callout) {
      callout = document.createElement("div");
      callout.className = "callout app-navigation-error";
      callout.dataset.navigationError = "";
      callout.setAttribute("role", "alert");
      main.prepend(callout);
    }
    callout.textContent = message;
  }

  function resetPendingForm(form) {
    if (!form.isConnected) return;
    form.dataset.pending = "false";
    form.removeAttribute("aria-busy");
    for (const button of form.querySelectorAll("button, input[type=submit]")) button.disabled = false;
  }

  function animateShell(shell) {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    shell.animate(
      [
        { opacity: 0.72, transform: "translateY(3px)" },
        { opacity: 1, transform: "translateY(0)" },
      ],
      { duration: 160, easing: "cubic-bezier(.2,.7,.3,1)" },
    );
  }

  function replaceShell(nextDocument, responseUrl, { historyMode, preserveScroll }) {
    const currentShell = document.querySelector(".app-shell");
    const nextShell = nextDocument.querySelector(".app-shell");
    if (!currentShell || !nextShell) {
      throw new Error("That page needs to open normally.");
    }

    const scrollState = preserveScroll ? captureScrollState() : null;
    if (window.Alpine?.destroyTree) window.Alpine.destroyTree(currentShell);
    const replacement = document.importNode(nextShell, true);
    currentShell.replaceWith(replacement);
    updateDocumentMetadata(nextDocument);
    if (window.Alpine?.initTree) window.Alpine.initTree(replacement);

    const target = new URL(responseUrl, location.href);
    const targetPath = `${target.pathname}${target.search}${target.hash}`;
    if (historyMode === "push") history.pushState({ appNavigation: true }, "", targetPath);
    if (historyMode === "replace") history.replaceState({ appNavigation: true }, "", targetPath);
    rememberDocument(document, target.href);

    if (scrollState) {
      window.requestAnimationFrame(() => restoreScrollState(scrollState));
    } else if (target.hash) {
      window.requestAnimationFrame(() => document.getElementById(target.hash.slice(1))?.scrollIntoView());
    } else {
      window.scrollTo(0, 0);
      replacement.querySelector(".app-main")?.scrollTo(0, 0);
    }

    animateShell(replacement);
    document.dispatchEvent(new CustomEvent("swimresults:navigation", { detail: { url: target.href } }));
  }

  async function fetchPage(url, options, { historyMode = "push", preserveScroll = false, signal } = {}) {
    document.documentElement.classList.add("app-navigating");
    try {
      const response = await fetch(url, {
        ...options,
        signal,
        headers: {
          Accept: "text/html,application/xhtml+xml",
          "X-Requested-With": "fetch",
          ...(options?.headers || {}),
        },
      });
      const disposition = response.headers.get("Content-Disposition") || "";
      const contentType = response.headers.get("Content-Type") || "";
      if (/attachment/i.test(disposition) || (!contentType.includes("text/html") && !contentType.includes("application/xhtml+xml"))) {
        if (!response.ok) throw new Error("The download could not be prepared. Please check your choices and try again.");
        await downloadResponse(response);
        return { downloaded: true };
      }

      const nextDocument = new DOMParser().parseFromString(await response.text(), "text/html");
      if (!nextDocument.querySelector(".app-shell")) {
        const responseMessage = (nextDocument.body.textContent || "").trim().replace(/\s+/g, " ");
        if (!response.ok && responseMessage) throw new Error(responseMessage.slice(0, 300));
        throw new Error("That page needs to open normally.");
      }
      const requestMethod = String(options?.method || "GET").toUpperCase();
      const effectiveHistoryMode = requestMethod !== "GET" && !response.redirected ? "none" : historyMode;
      replaceShell(nextDocument, response.url || String(url), { historyMode: effectiveHistoryMode, preserveScroll });
      return { downloaded: false };
    } finally {
      document.documentElement.classList.remove("app-navigating");
    }
  }

  document.addEventListener("click", (event) => {
    if (!(event.target instanceof Element)) return;
    const link = event.target.closest("a[href]");
    if (link?.dataset.pending === "true") {
      event.preventDefault();
      return;
    }
    if (!link || !shouldHandleLink(link, event)) return;
    const destination = new URL(link.href);
    if (isDashboardUrl(destination, window.SwimContext?.clubPrefix || "")) {
      rememberDocument(document, location.href);
    }
    event.preventDefault();

    const restoreLink = markPendingLink(link);
    navigationController?.abort();
    const controller = new AbortController();
    navigationController = controller;
    fetchPage(link.href, { method: "GET" }, { historyMode: "push", signal: controller.signal })
      .catch((error) => {
        if (error?.name === "AbortError") return;
        window.location.href = link.href;
      })
      .finally(() => {
        restoreLink();
        if (navigationController === controller) navigationController = null;
      });
  });

  document.addEventListener("submit", (event) => {
    if (event.defaultPrevented || !(event.target instanceof HTMLFormElement)) return;
    const form = event.target;
    if (!shouldHandleForm(form)) return;
    event.preventDefault();

    const request = requestForForm(form, event.submitter);
    const currentUrl = new URL(location.href);
    const preserveScroll = request.url.pathname === currentUrl.pathname;
    fetchPage(request.url, request.options, {
      historyMode: request.options.method === "GET" ? "push" : "replace",
      preserveScroll,
    })
      .then((result) => {
        if (result?.downloaded) resetPendingForm(form);
      })
      .catch((error) => {
        resetPendingForm(form);
        showNavigationError(error instanceof Error ? error.message : "That change could not be saved. Please try again.");
      });
  });

  window.addEventListener("popstate", () => {
    if (window.SwimTeamResultsWorkspace?.canHandle(location.pathname)) return;
    navigationController?.abort();
    const controller = new AbortController();
    navigationController = controller;
    fetchPage(location.href, { method: "GET" }, { historyMode: "none", signal: controller.signal })
      .catch((error) => {
        if (error?.name !== "AbortError") window.location.reload();
      })
      .finally(() => {
        if (navigationController === controller) navigationController = null;
      });
  });

  window.addEventListener("DOMContentLoaded", () => rememberDocument(document, location.href));
  window.addEventListener("pagehide", () => rememberDocument(document, location.href));
})();
