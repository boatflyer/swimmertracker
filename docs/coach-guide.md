# Coach Guide

A quick reference for using the FMC Swim Results app. For everything else, there's a full **Help** page inside the app (sidebar → Help).

---

## Logging in

- Go to your club's URL (e.g. `www.example.invalid/club/fmc/login`).
- Enter your coach email + password. Your session stays logged in for the day.
- **New here?** Sign up at `/club/<your-club>/signup`. New accounts land **inactive** — an admin has to approve you before you can sign in. You'll see a "pending approval" message after submitting the form. Ask your admin to approve you on their `/club/<slug>/manage` page.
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

- Pick **Season + Gender + Age Group + Course**; the grid renders automatically.
- *Course* toggles between Short course (Y) and Long course (M). Columns, standards reference, and Illinois cuts all switch with the course.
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

- **Quickest way**: open the page you want to share (Results or a specific Spreadsheet group), click the **share icon** in the top-right, pick an expiration, click **Create Link**, then **Copy Link** + **Done**.
- **Scoped sharing**: if you're on a specific Spreadsheet group (e.g. 11-12 Girls), the link can be scoped to just that group — parents only see their own age group's data.
- **Manage Links page** (sidebar): every link you've made, with the live URL, last-used timestamps, and a **Revoke** button. You can re-copy the URL later from this page — no need to keep a separate copy.
- **Expirations**: Never (default) / 24h / 7d / 30d.
- Parents never see a login screen — the link logs them in automatically with read-only access.

---

## Importing meet results (HY3 files)

When a new meet finishes and you get the HY3 file from the meet host:

1. **Upload** (top nav) → select the `.hy3` file → click **Upload And Import**.
2. The app parses and imports automatically, filtering to your club's team code. Swimmer profiles are auto-created from USA Swimming IDs in the file.
3. You'll see a confirmation that profiles have been imported.
4. The new results are immediately visible in Results, Spreadsheet, and Relays.

The same file can be re-uploaded safely — existing rows for that meet are replaced cleanly.

If you want to inspect the underlying member data without doing a fresh import:

- **Test** (i.e. HY3 Member Profiles) lets you browse the parsed members and raw D1 records from each imported file.

---

## Exporting club results (admins and owners)

1. Open **Manage** and find **Data Export**.
2. Choose the season and course.
3. Select **Download XLSX** for a workbook with one tab per gender and exact age, or **Download CSV ZIP** for one CSV file per equivalent tab.

Each athlete starts with a **Previous Best** row followed by the selected season's meet rows. Previous Best is the athlete's fastest event time from the latest earlier season that contains results in the selected course. For example, a short-course export skips a newer long-course-only season when finding the comparison season.

Exports contain club-wide swimmer data and are available only to club admins and owners.

---

## Admin diagnostics and club setup

Admins and owners can open **Admin → Diagnostics** to review runtime/database health, per-club record counts, major activity, and recorded application crashes. Each entry includes a request ID, timestamp, actor, club, IP address, and action summary; passwords, share tokens, and request bodies are not logged.

Owners can also create clubs or edit a club's name, public URL slug, HY3 team codes, and allowed coach email domains. A slug change keeps the club's existing swimmer/results tables in a stable internal namespace, so the data does not need to be copied or renamed.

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
