window.SwimIcons = Object.freeze({
  render(name, size = "control", className = "") {
    if (!/^[a-z][a-z-]*$/.test(name) || !["control", "compact", "decorative"].includes(size)) {
      throw new Error("Choose a registered icon and size role.");
    }
    const source = document.querySelector('meta[name="swimresults-icons"]').content;
    const escape = value => String(value).replace(/[&<>"']/g, character => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[character]));
    return `<svg class="ui-icon ui-icon-${size} ${escape(className)}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="${escape(source)}#${name}"></use></svg>`;
  },
});
