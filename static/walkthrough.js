document.addEventListener("alpine:init", () => {
  Alpine.data("quickTour", (stepCount) => ({
    step: 0,
    stepCount,

    goTo(index) {
      this.step = Math.max(0, Math.min(this.stepCount - 1, index));
    },

    previous() {
      this.goTo(this.step - 1);
    },

    next() {
      this.step = this.step === this.stepCount - 1 ? 0 : this.step + 1;
    },

    stepLabel(index) {
      const coachLabels = ["Roster", "Plan", "Import", "Review", "Share"];
      const parentLabels = ["Find", "Read", "Standards"];
      return (this.stepCount === 5 ? coachLabels : parentLabels)[index] || "";
    },
  }));
});
