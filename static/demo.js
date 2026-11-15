(() => {
  const data = window.SwimDemoData;
  if (!data) return;

  document.addEventListener('alpine:init', () => {
    const register = Alpine.data;
    Alpine.data = function (name, provider) {
      if (name !== 'spreadsheetApp') return register.call(this, name, provider);
      Alpine.data = register;
      return register.call(this, name, (...args) => {
        const component = provider(...args);
        component.keyboardHintStorageKey = 'swimresults.demo.sheetKeyboardHintDismissed';
        return component;
      });
    };
  }, { once: true });

  const STORAGE_KEY = 'swimresults.demo.imported';
  const imports = Object.values(data.imports);
  const files = new Map();
  let state = readState();

  function readState() {
    try {
      const saved = Number(window.sessionStorage.getItem(STORAGE_KEY));
      return Object.hasOwn(data.states, saved) ? saved : 0;
    } catch (_error) {
      return 0;
    }
  }

  function saveState() {
    try { window.sessionStorage.setItem(STORAGE_KEY, String(state)); } catch (_error) { /* storage is optional */ }
  }

  // Snapshots are static JSON assets; identical responses are shared between import states.
  async function load(name, signal) {
    if (!files.has(name)) {
      const pending = fetch(`/demo/assets/data/${name}`).then(response => {
        if (!response.ok) throw new Error('The sample data could not be loaded.');
        return response.json();
      });
      pending.catch(() => files.delete(name));
      files.set(name, pending);
    }
    const value = await files.get(name);
    signal?.throwIfAborted();
    return structuredClone(value);
  }

  const groupsOf = swimmer => (swimmer.current_groups || [swimmer.age_group]).map(String);
  const acceptsGroup = (swimmer, groups) => !groups.length || groups.some(group => groupsOf(swimmer).includes(group));
  const lastNameFirst = name => { const parts = String(name).split(' '); return `${parts.at(-1)} ${name}`; };
  const cutGroup = label => String(label).split(' · ')[1] || '';

  function mergeGroups(payloads, ages) {
    const [first] = payloads;
    const columns = [...first.columns];
    for (const payload of payloads) for (const column of payload.columns) if (!columns.includes(column)) columns.push(column);
    const cutRows = payloads.flatMap(payload => payload.top_cut_rows);
    const cutOrder = [...new Set(cutRows.map(row => cutGroup(row.label)))];
    return {
      ...first,
      columns,
      athletes: payloads.flatMap(payload => payload.athletes)
        .sort((a, b) => lastNameFirst(a.name).localeCompare(lastNameFirst(b.name))),
      top_cut_rows: cutOrder.flatMap(group => cutRows.filter(row => cutGroup(row.label) === group)),
      filters: { ...first.filters, age_group: '', age_groups: ages },
    };
  }

  async function query(url, signal) {
    if (!url.pathname.startsWith('/demo/api/v1/')) throw new Error('Only local demo data is available.');
    const snapshot = data.states[state];
    const path = url.pathname.replace(/\/$/, '');
    const params = url.searchParams;
    const ages = params.getAll('age_group');
    const roster = params.get('roster_key');
    if (roster && roster !== data.rosterKey) throw new Error('That roster is not included in the demo.');

    if (path.endsWith('/api/v1/athletes')) {
      const gender = params.get('gender');
      const search = (params.get('search') || '').toLocaleLowerCase();
      const all = await load(snapshot.roster, signal);
      return { ...all, swimmers: all.swimmers.filter(swimmer =>
        (!gender || swimmer.gender === gender) && acceptsGroup(swimmer, ages)
        && swimmer.name.toLocaleLowerCase().includes(search)) };
    }
    const athlete = path.match(/\/api\/v1\/athletes\/(\d+)$/);
    if (athlete) {
      const sample = snapshot.athletes[athlete[1]];
      const listed = (await load(snapshot.roster, signal)).swimmers.find(swimmer => String(swimmer.swimmer_id) === athlete[1]);
      if (!sample || !listed || !acceptsGroup(listed, ages)) throw new Error('Swimmer not included in this selection.');
      const detail = await load(params.get('pb_only') === '1' ? sample.pb : sample.detail, signal);
      if ((params.get('include') || '').split(',').includes('history') && params.get('event_name')) {
        const histories = await load(sample.histories, signal);
        const key = [params.get('event_name'), params.get('course')].join('|');
        if (histories[key]) detail.history = histories[key];
      }
      return detail;
    }
    if (path.endsWith('/api/v1/reports/group-times/options')) return load(snapshot.options, signal);
    if (path.endsWith('/api/v1/reports/group-times')) {
      const options = await load(snapshot.options, signal);
      const gender = params.get('gender') || '';
      if (!ages.length) throw new Error('Choose an age group.');
      if (params.get('season') !== options.default_season) throw new Error('The demo includes the current season only.');
      const names = ages.map(age => snapshot.groups[`${gender}|${age}`]);
      if (names.some(name => !name)) throw new Error('That group is not included in the demo.');
      const payloads = await Promise.all(names.map(name => load(name, signal)));
      return payloads.length === 1 ? payloads[0] : mergeGroups(payloads, ages);
    }
    if (path.endsWith('/api/v1/standards')) return load(snapshot.standards, signal);
    throw new Error('This feature is not included in the read-only demo.');
  }

  SwimLib.clubUrl = value => {
    const url = new URL(value, location.origin);
    if (url.origin !== location.origin) throw new Error('Only the demo is available.');
    if (url.pathname.startsWith('/team-results/')) {
      url.searchParams.set('view', url.pathname.endsWith('/group-sheet') ? 'group' : 'swimmers');
      return `/demo/?${url.searchParams}`;
    }
    if (url.pathname.startsWith('/api/v1/')) return `/demo${url.pathname}${url.search}`;
    if (url.pathname.startsWith('/demo/')) return `${url.pathname}${url.search}`;
    throw new Error('This feature is not included in the demo.');
  };

  SwimLib.fetchJson = async (value, options = {}) => {
    options.signal?.throwIfAborted();
    const url = new URL(value, location.href);
    if (url.origin !== location.origin) throw new Error('Only sample data is available in this demo.');
    if (options.method && options.method.toUpperCase() !== 'GET') throw new Error('The demo is read-only.');
    return query(url, options.signal);
  };
  SwimLib.apiRequest = async () => { throw new Error('The demo is read-only.'); };

  function currentView() {
    const view = new URL(location.href).searchParams.get('view');
    return view === 'group' ? 'group-sheet' : view === 'meets' ? 'meets' : 'swimmers';
  }

  function renderView() {
    const url = new URL(location.href);
    const view = currentView();
    if (view === 'swimmers' && !url.searchParams.has('swimmer_id')) {
      url.searchParams.set('swimmer_id', String(data.featured));
      history.replaceState(null, '', `${url.pathname}${url.search}`);
    }
    const main = document.querySelector('.app-main');
    const template = document.getElementById(view === 'meets' ? `demo-view-meets-${state}` : `demo-view-${view}`);
    const content = template.content.cloneNode(true);
    const roots = [...content.children];
    document.documentElement.className = template.dataset.htmlClass;
    document.body.className = template.dataset.bodyClass;
    document.title = `SwimmerTracker demo · ${template.dataset.title}`;
    Alpine.mutateDom(() => {
      for (const previous of main.children) Alpine.destroyTree(previous);
      main.replaceChildren(content);
      for (const root of roots) if (root.tagName !== 'SCRIPT') Alpine.initTree(root);
    });
    for (const link of document.querySelectorAll('[data-team-results-view]')) {
      const target = link.dataset.teamResultsView;
      link.href = target === 'group-sheet' ? '/demo/?view=group' : '/demo/';
      link.classList.toggle('active', target === view);
      link.setAttribute('aria-current', target === view ? 'page' : 'false');
    }
    for (const link of document.querySelectorAll('.topnav-link[href^="/demo/"], .drawer-link[href^="/demo/"]')) {
      const active = link.getAttribute('href').includes('view=meets') === (view === 'meets');
      link.classList.toggle('active', active);
      link.setAttribute('aria-current', active ? 'page' : 'false');
    }
    const reset = document.querySelector('[data-demo-reset]');
    if (reset) reset.hidden = state === 0;
  }

  function element(tag, properties = {}, children = []) {
    const node = Object.assign(document.createElement(tag), properties);
    node.append(...children);
    return node;
  }

  function importDialog() {
    let dialog = document.getElementById('demo-import');
    if (!dialog) {
      dialog = element('dialog', { id: 'demo-import', className: 'app-dialog demo-import' });
      dialog.setAttribute('aria-labelledby', 'demo-import-title');
      document.body.append(dialog);
    }
    return dialog;
  }

  function showImport(sample, step) {
    const dialog = importDialog();
    const close = element('button', { type: 'button', className: 'button-secondary', textContent: step === 'done' ? 'Return to meets' : 'Cancel' });
    close.dataset.dialogClose = '';
    const facts = rows => element('dl', { className: 'demo-import-facts' },
      rows.map(([value, label]) => element('div', {}, [element('dt', { textContent: value }), element('dd', { textContent: label })])));
    let title, body, primary;
    if (step === 'file') {
      title = `Upload results for ${sample.name}`;
      const download = element('a', { href: `/demo/assets/files/${sample.filename}`, textContent: 'Download' });
      download.setAttribute('download', sample.filename);
      body = [
        element('div', { className: 'demo-import-file' }, [
          element('div', {}, [
            element('strong', { textContent: sample.filename }),
            element('span', { textContent: `Hy-Tek HY3 · ${Math.round(sample.bytes / 1024)} KB · fabricated` }),
          ]),
          download,
        ]),
        element('p', { className: 'muted', textContent: 'The demo cannot read your own files. This sample result file was imported by the real application when the demo was built; you are replaying that import.' }),
      ];
      primary = element('button', { type: 'button', className: 'button-primary', textContent: 'Upload sample file' });
      primary.addEventListener('click', () => showImport(sample, 'review'));
    } else if (step === 'review') {
      title = sample.name;
      body = [
        element('p', { className: 'dashboard-kicker', textContent: 'Hy-Tek HY3' }),
        element('div', { className: 'import-meet-context' }, [
          element('span', { textContent: 'These results will be added to' }),
          element('strong', { textContent: `${sample.dates} · ${sample.name}` }),
        ]),
        facts([
          [String(sample.results), 'results in the file'],
          [String(sample.swimmers), 'swimmers matched to the roster'],
          [String(sample.decisions), 'need your decision'],
        ]),
      ];
      primary = element('button', { type: 'button', className: 'button-primary', textContent: 'Add results' });
      primary.addEventListener('click', () => {
        state |= 1 << sample.bit;
        saveState();
        renderView();
        showImport(sample, 'done');
      });
    } else {
      title = `Results added to ${sample.name}`;
      body = [facts([
        [String(sample.results), 'results added'],
        [String(sample.swimmers), 'connected to the roster'],
        [String(sample.bests), 'personal bests set'],
      ])];
      primary = element('a', { className: 'button-primary', href: '/demo/', textContent: 'Open Individual Times' });
      primary.addEventListener('click', () => dialog.close());
    }
    const heading = element('h2', { id: 'demo-import-title', textContent: title });
    dialog.replaceChildren(element('div', { className: 'app-dialog-card' }, [
      element('div', { className: 'panel-head' }, [heading]),
      ...body,
      element('div', { className: 'app-dialog-actions' }, [close, primary]),
    ]));
    if (!dialog.open) dialog.showModal();
    primary.focus();
  }

  document.addEventListener('alpine:initialized', renderView, { once: true });
  document.addEventListener('click', event => {
    const upload = event.target.closest?.('[data-demo-import]');
    if (upload) {
      const sample = imports.find(item => item.ids.includes(upload.dataset.demoImport));
      if (sample) showImport(sample, 'file');
      return;
    }
    if (event.target.closest?.('[data-demo-reset]')) {
      state = 0;
      saveState();
      renderView();
      return;
    }
    const link = event.target.closest?.('a[href]');
    if (!link || event.defaultPrevented || event.button !== 0 || link.hasAttribute('download')
        || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const url = new URL(link.href);
    if (url.origin !== location.origin || url.pathname !== '/demo/') return;
    event.preventDefault();
    history.pushState(null, '', `${url.pathname}${url.search}`);
    renderView();
    window.dispatchEvent(new Event('resize'));
  });
  window.addEventListener('popstate', renderView);
})();
