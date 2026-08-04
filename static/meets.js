document.addEventListener("alpine:init", () => {
  Alpine.data("meetListPage", () => ({
    init() {
      if (document.querySelector(".meets-page .callout[role='alert']")) {
        this.$nextTick(() => this.$refs.createDialog?.showModal());
      }
    },
  }));

  Alpine.data("meetRoster", () => ({
    swimmers: [],
    search: "",
    gender: "",
    ageGroupsSelected: [],
    group: "",
    attendanceFilter: "",
    init() {
      const data = document.getElementById("meet-roster-swimmers");
      try {
        const parsed = JSON.parse(data?.textContent || "[]");
        this.swimmers = Array.isArray(parsed) ? parsed : [];
      } catch (error) {
        this.swimmers = [];
      }
      if (window.location.hash === "#edit-meet") {
        this.$nextTick(() => this.$refs.editDialog?.showModal());
      }
    },

    get ageGroups() {
      const order = ["9 & under", "10", "11", "12", "13", "14", "15-16", "17-18", "Unknown age"];
      const found = new Set(this.swimmers.map((swimmer) => swimmer.age_group));
      return order.filter((group) => found.has(group));
    },

    get groups() {
      return [...new Set(this.swimmers.flatMap((swimmer) => swimmer.groups || []))].sort();
    },

    get filteredSwimmers() {
      return this.swimmers.filter((swimmer) => this.matches(swimmer));
    },

    get attendingCount() {
      return this.swimmers.filter((swimmer) => swimmer.attendance_status === "attending").length;
    },

    get notAttendingCount() {
      return this.swimmers.length - this.attendingCount;
    },

    setAttendance(swimmer, status, event) {
      if (status === "not_attending" && swimmer.has_entries && !window.confirm(`Mark ${swimmer.name} No and clear their saved meet entries?`)) {
        event.target.checked = false;
        event.target.closest(".attendance-choice")?.querySelector('input[value="attending"]')?.click();
        return;
      }
      swimmer.attendance_status = status;
      if (status === "not_attending") swimmer.has_entries = 0;
    },

    matches(swimmer) {
      const query = this.search.trim().toLocaleLowerCase();
      return (!query || swimmer.name.toLocaleLowerCase().includes(query))
        && (!this.gender || swimmer.gender === this.gender)
        && (!this.ageGroupsSelected.length || this.ageGroupsSelected.includes(swimmer.age_group))
        && (!this.group || (swimmer.groups || []).includes(this.group))
        && (!this.attendanceFilter || swimmer.attendance_status === this.attendanceFilter);
    },

    markFiltered(status) {
      const swimmers = this.filteredSwimmers;
      if (status === "not_attending" && swimmers.some((swimmer) => swimmer.has_entries)) {
        if (!window.confirm("Mark the shown swimmers No and clear any saved meet entries?")) return;
      }
      for (const swimmer of swimmers) {
        swimmer.attendance_status = status;
        if (status === "not_attending") swimmer.has_entries = 0;
      }
    },

    meta(swimmer) {
      const gender = swimmer.gender === "F" ? "Female" : swimmer.gender === "M" ? "Male" : "Gender not set";
      return [gender, swimmer.age_group, ...(swimmer.groups || [])].filter(Boolean).join(" · ");
    },
  }));
});
