document.addEventListener("alpine:init", () => {
  Alpine.data("passwordReveal", () => ({ visible: false }));
});
