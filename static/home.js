(() => {
  const tour = document.querySelector('[data-home-tour]');
  if (!tour) return;
  const tabs = [...tour.querySelectorAll('[role="tab"]')];
  const select = (tab, focus) => {
    for (const other of tabs) {
      const active = other === tab;
      other.setAttribute('aria-selected', String(active));
      other.tabIndex = active ? 0 : -1;
      document.getElementById(other.getAttribute('aria-controls')).hidden = !active;
    }
    if (focus) tab.focus();
  };
  for (const tab of tabs) tab.addEventListener('click', () => select(tab, false));
  tour.querySelector('[role="tablist"]').addEventListener('keydown', event => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step && !['Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const index = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1
      : (tabs.indexOf(document.activeElement) + step + tabs.length) % tabs.length;
    select(tabs[index], true);
  });
  tour.classList.add('is-tabbed');
  select(tabs[0], false);
})();
