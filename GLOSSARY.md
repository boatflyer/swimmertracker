# Swimresults

Coaches manage seasonal rosters and review swimmers' results against the standards applied by their club.

## Language

**Seasonal roster**:
The club's saved swimmer membership for one season year and either Short Course or Long Course. Selecting a seasonal roster determines who is being viewed; it does not restrict those swimmers' result history to that season.

**Result pool course**:
The pool length and unit associated with a swim: short-course yards, short-course meters, or long-course meters. It is independent of the Short Course or Long Course designation of a seasonal roster.

**Applied standards**:
The reference collections and club-owned custom tables a club has selected for evaluating swims. Their age, gender, event, and pool-course scopes determine which achievements apply.

**Achievement**:
A named time threshold in a standards table for a defined age, gender, event, and pool course. An eligible swim achieves the threshold when its time is equal to or faster than the cut.

**Current age**:
A swimmer's numeric birthday age as of the current day in fixed UTC−05:00. It changes on their birthday independently of seasonal group membership.

**Season age assignment**:
The saved set of age groups a swimmer belongs to for one seasonal roster, determined by that season's championship rules. Rejoining the same roster retains this assignment; an intentional correction is a separate decision.

**Competition age**:
A swimmer's age at the date or championship cutoff relevant to a competition or standards comparison. It is distinct from current age and from the age recorded with an imported swim.

**Recorded swim age**:
The historical age supplied with a swim result. Updating current age or a seasonal assignment does not change it.

**Official swim facts**:
The recorded age, swim date, event, actual pool course, elapsed time, and result status of a completed official performance. These facts remain fixed as the swimmer grows older, changes rosters, or new standards are published. Correcting source evidence is distinct from re-evaluating a performance.

**Standards edition**:
A published set of time thresholds with its original age scopes and a defined period of applicability. Annual championship editions and four-year motivational editions have independent periods.

**Historical achievement**:
The threshold achieved by an official swim using its recorded age and the published standards edition in force on its swim date. Later birthdays, roster selections, and new standards editions do not change it. An explicitly applicable club correction can recalculate it without changing the swim facts. An unavailable historical edition means the achievement is unknown, not that a newer edition applies.

**Current comparison**:
An evaluation of a saved time against the club's currently applied benchmarks and selected competition-age context. This comparison can change and is separate from the swim's historical achievement.

**Standards scope**:
The ownership of a standards collection: global collections are shared and read-only to clubs; club collections belong to one club and can be edited there. Both have the same applicable-season rules.

**Applicable seasons**:
The inclusive September–August result seasons in which a standards collection applies. An empty first or last season leaves that side of the range open, regardless of the collection's scope.

**Standards season version**:
A club-owned set of cuts with an inclusive range of September–August result seasons. Versions of the same standards series cannot overlap while applied.

**Standards correction**:
An edit to cuts or their applicability that recalculates classifications for affected seasons while preserving recorded swim facts and the earlier revision.

**Standards revision**:
A retained record of a standards version before or after a correction, application change, deletion, or season split.
