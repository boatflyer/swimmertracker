(() => {
  const pages = new WeakMap();

  function pageData(root) {
    try {
      const data = JSON.parse(root.querySelector("#results-page-data")?.textContent || "{}");
      return data && typeof data === "object" ? data : {};
    } catch {
      return {};
    }
  }

  function selection(value, { rosterSeasonOptions = [], defaultRosterSeasonKey = "", meetPageIds = {} } = {}) {
    const params = new URL(value, location.href).searchParams;
    const requestedRosterKey = params.get("roster_key") || "";
    const validRosterKeys = new Set((Array.isArray(rosterSeasonOptions) ? rosterSeasonOptions : []).map((option) => String(option.value)));
    const contextMeetId = /^\d+$/.test(params.get("planned_meet_id") || "") ? params.get("planned_meet_id") : "";
    const meetIds = [...new Set(params.getAll("meet_id"))];
    return {
      gender: params.get("gender") || "",
      ageGroupsSelected: [...new Set(params.getAll("age_group"))],
      rosterSeasonKey: validRosterKeys.has(requestedRosterKey) ? requestedRosterKey : String(defaultRosterSeasonKey || ""),
      selectedId: Number(params.get("swimmer_id") || 0),
      resultSeasonKey: params.get("result_season_key") || "",
      selectedMeetIds: meetIds,
      contextMeetId,
      contextMeetPublicId: /^[a-f0-9]{32}$/.test(params.get("meet_page_id") || "") ? params.get("meet_page_id") : meetPageIds[contextMeetId] || "",
      contextMeetIds: contextMeetId ? meetIds : [],
      pbOnly: false,
    };
  }

  function swimmerQuery(state, prefix = SwimContext.clubPrefix) {
    const params = new URLSearchParams({ gender: state.gender, roster_key: state.rosterSeasonKey });
    for (const ageGroup of state.ageGroupsSelected) params.append("age_group", ageGroup);
    for (const meetId of state.contextMeetIds) params.append("meet_id", meetId);
    return `${prefix}/api/v1/athletes?${params.toString()}`;
  }

  function detailQuery(state, prefix = SwimContext.clubPrefix) {
    const params = new URLSearchParams({
      roster_key: state.rosterSeasonKey,
      season_key: state.resultSeasonKey,
      pb_only: state.pbOnly ? "1" : "",
    });
    for (const ageGroup of state.ageGroupsSelected) params.append("age_group", ageGroup);
    return `${prefix}/api/v1/athletes/${state.selectedId}?${params.toString()}`;
  }

  function prepare(page, value, signal) {
    const root = page.matches?.(".results-root") ? page : page.querySelector(".results-root");
    if (!root || signal?.aborted) return null;
    if (pages.has(root)) return pages.get(root);
    const data = pageData(root);
    const prefix = root.ownerDocument.querySelector('meta[name="swimresults-club-prefix"]')?.content || "";
    if (!prefix || !new URL(value, location.href).pathname.startsWith(`${prefix}/`)) return null;
    const state = selection(value, {
      rosterSeasonOptions: data.roster_seasons,
      defaultRosterSeasonKey: data.default_roster_season_key,
      meetPageIds: data.context_meet?.public_id ? { [data.context_meet.id]: data.context_meet.public_id } : {},
    });
    const scope = { url: String(value), requests: new Map(), controllers: new Set() };
    pages.set(root, scope);
    const urls = [swimmerQuery(state, prefix)];
    if (state.selectedId) urls.push(detailQuery(state, prefix));
    for (const url of urls) {
      const controller = new AbortController();
      scope.controllers.add(controller);
      const cancel = () => controller.abort();
      signal?.addEventListener("abort", cancel, { once: true });
      const promise = SwimLib.fetchJson(url, { signal: controller.signal, priority: "high" })
        .then(data => ({ data }), error => ({ error }))
        .finally(() => {
          scope.controllers.delete(controller);
          signal?.removeEventListener("abort", cancel);
        });
      scope.requests.set(url, { controller, promise });
    }
    return scope;
  }

  function attach(page, scope) {
    const root = page.matches?.(".results-root") ? page : page.querySelector(".results-root");
    if (root && scope) pages.set(root, scope);
  }

  async function request(root, url, options = {}) {
    const scope = pages.get(root);
    const pending = scope?.requests.get(url);
    if (!pending) return SwimLib.fetchJson(url, options);
    scope.requests.delete(url);
    const cancel = () => pending.controller.abort();
    if (options.signal?.aborted) cancel();
    options.signal?.addEventListener("abort", cancel, { once: true });
    try {
      const outcome = await pending.promise;
      if (options.signal?.aborted) throw new DOMException("Request cancelled", "AbortError");
      if (outcome.error) throw outcome.error;
      return outcome.data;
    } finally {
      options.signal?.removeEventListener("abort", cancel);
    }
  }

  function discard(root) {
    const scope = pages.get(root);
    if (!scope) return;
    for (const controller of scope.controllers) controller.abort();
    scope.requests.clear();
    pages.delete(root);
  }

  window.SwimBootstrap = { pageData, selection, swimmerQuery, detailQuery, prepare, attach, request, discard };
  prepare(document, location.href);
})();
