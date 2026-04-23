# Coach Guide

A quick reference for using the FMC Swim Results app. For everything else, there's a full **Help** page inside the app (sidebar → Help).

---

## Logging in

- Go to your club's URL (e.g. `www.example.invalid`).
- Enter your coach email + password. Your session stays logged in for the day.
- The test account's email is `example@example.com` and the password is `1234`.
- Forgot your password? Let the admin know — password reset is not self-serve yet.

---

## The four things you'll use most

### 1. Results — browse any swimmer's history

- **Sidebar**: every swimmer in the system, filterable by name, gender, and age group.
- **Click a swimmer**: their full history loads on the right — every meet, every event, every time.
- **Filters** (top of detail panel):
  - *Event Search* — type "100 Free" to narrow down.
  - *Course* — SCY, LCM, SCM.
  - *Season* — limit to a given swim season.
  - *Personal Bests* — check to show only best-ever times per event.
- **Colored pills** on each time = USA Swimming standard tier (B, BB, A, AA, AAA, AAAA).
- **↓ 2.3s** next to a time = how much they dropped from the previous swim in that event.

### 2. Spreadsheet — group at-a-glance

- Pick **Season + Gender + Age Group**; the grid renders automatically.
- Each swimmer gets a *Season Best* row (their fastest across all meets) plus one row per meet they swam at.
- **Bold time** = qualifies for Illinois Age Group Championships.
- **Italic time** = qualifies for Illinois Regionals.
- **Click any cell** to open the inspector on the right — shows the meet, the exact time, how close to the next standard, and a mini-history.
- **"Show standards"** button above the grid opens a reference row with the exact qualifying times per event.
- **Arrow keys** navigate cells once the grid is focused.

### 3. Relays — optimal lineup suggestions

- Pick Season + Gender + Age Group + Relay Type (200/400 Free or 200/400 Medley).
- The app solves for the fastest possible lineup using each swimmer's best times.
- For medley: it picks the best assignment of swimmers to Back / Breast / Fly / Free.
- **Alternates** below the main card show the next-best combos — useful if someone's sick or you want to rest a swimmer.
- Times shown are projected totals based on season-best splits.

### 4. Manage Links — give parents read-only access

- **Quickest way**: open the page you want to share (Results or a specific Spreadsheet group), click the **share icon (↗)** in the top-right, pick an expiration, copy the link.
- **Scoped sharing**: if you're on a specific Spreadsheet group (e.g. 11-12 Girls), the link can be scoped to just that group — parents only see their own age group's data.
- **Manage Links page** (sidebar): every link you've ever made, with usage counts and a **Revoke** button if you want to kill one.
- **Expirations**: 24h / 7d / 30d / never. Set an optional max-uses too.
- Parents never see a login screen — the link logs them in automatically with read-only access.

---

## Importing meet results (HY3 files)

When a new meet finishes and you get the HY3 file from the meet host:

1. **Upload HY3** (sidebar) → drag the `.hy3` file (or a `.zip` of several) in → Submit.
2. The app parses and imports automatically, filtering out non-FMC swimmers.
3. You'll see a summary: *N rows imported, M filtered out*.
4. The new results are immediately visible in Results, Spreadsheet, and Relays.

If you want to inspect the file first without committing:

- **HY3 Sandbox** (sidebar) lets you browse the parsed file — members, events, raw records — so you can spot weird data before importing.

---

## Common tasks / recipes

- **"Which girls in 13-14 made the Regional cut in 100 Back?"**
  → Spreadsheet → 25-26 / F / 13-14 → find the 100 BK column → italic times = Regional qualified.

- **"I need a relay lineup for 11-12 Boys 200 Medley."**
  → Relays → 25-26 / M / 11-12 / 200 Medley. Card shows the optimal 4 swimmers.

- **"Show Alex's parents only Alex's age group."**
  → Spreadsheet → load Alex's group → share icon → *Scope: this group only* → copy the link to them.

- **"I made a bad share link."**
  → Manage Links → find the link → **Revoke**. Takes effect immediately.

- **"Did the import work?"**
  → Results → search the swimmer → their latest meet should be at the top of the results list.

---

## Tips

- **On mobile**, the Results detail replaces the roster — use the **Back to roster** button.
- The spreadsheet goes into **immersive mode** when you scroll — the top filters hide so more grid is visible. Tap "Exit Immersive" (bottom-right) to get them back.
- Session times out after the share link expires; you'll be bumped to login. Just log in again.
- If something looks wrong (missing swimmer, incorrect standard), ping the admin — data issues are almost always an import problem and are quick to fix.

---

## Where to get more help

- **In-app**: click **Help** in the sidebar — everything above, plus color keys, keyboard shortcuts, and parent-view details.
- **Your admin**: anything a coach can't self-serve (password reset, new swimmer not showing up, standards questions).
