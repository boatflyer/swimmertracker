# Coach Guide

A quick reference for using Swim Results. For task-by-task instructions inside the website, open **Help** from the navigation.

---

## Logging in

- Go to your club's URL (e.g. `www.example.invalid/club/fmc/login`).
- Enter your coach email + password. Your session stays logged in for the day.
- **New here?** Choose your club, sign up from its login page, and verify the email message. Verification grants read-only access; an admin then reviews the request before granting sharing or upload permissions. Unverified signups do not appear in the approval queue.
- New passwords must be 8–128 characters. Signup is limited to five submissions per hour from one client, so wait before retrying if the rate-limit message appears.
- Forgot your password? Choose **Forgot password?** on the sign-in page. The one-time email link expires after one hour.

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
- Each swimmer starts with a *Season Best* row (their fastest time in each event during the selected season) plus one row per meet.
- A double rule separates each swimmer, matching the printed/exported workbook layout.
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

1. **Upload** (top nav) → select up to 20 `.hy3` files → click **Upload And Import**.
2. The app parses and imports automatically, filtering to your club's team code. Swimmer profiles are auto-created from USA Swimming IDs in the file.
3. You'll see a confirmation that profiles have been imported.
4. The new results are immediately visible in Results, Spreadsheet, and Relays.

The same file can be re-uploaded safely — existing rows for that meet are replaced cleanly.

Uploads and imported HY3 records stay with the club even if an owner later changes the short name used in the club's web address.

The full HTTP request is limited to 25 MB by default. Each club can retain up to 2,000 uploaded HY3 files or 512 MB of source files; reaching either limit blocks new uploads until an operator removes old files. Upload submissions are limited to 30/hour per client. While an upload is running, the button changes to **Importing…** and duplicate submissions are blocked.

If you want to inspect the underlying member data without doing a fresh import:

- **Test** (i.e. HY3 Member Profiles) lets you browse parsed members and raw D1 records. Search by swimmer name/ID, narrow to a source file, then choose the swimmer whose records you want to review.

---

## Importing a club roster (admins and owners)

Open **Manage → Roster Import** and upload a `.csv` or `.xlsx` file. A roster can contain up to 10,000 data rows. XLSX workbooks must be unencrypted and are rejected if their expanded archive is larger than 32 MB or has an unsafe archive structure/compression ratio.

The Import button shows **Importing…** and prevents an accidental second submission while the first request is pending.

---

## Managing custom groups (admins and owners)

Open **Manage → Groups**, then choose **New Group** or **Edit**. The editor opens as a modal: keyboard focus stays inside it, Escape closes it, and focus returns to the button that opened it. For membership changes, filter swimmers by name, gender, age group, or current membership; saving remains disabled until the roster and existing members finish loading.

---

## Exporting club results (admins and owners)

1. Open **Manage** and find **Data Export**.
2. Choose the season and course.
3. Select **Download XLSX** for a workbook with one tab per gender and exact age, or **Download CSV ZIP** for one CSV file per equivalent tab.

The selected download button changes to **Preparing…** and duplicate submissions are blocked while the export is generated.

Each athlete starts with a **Previous Best** row followed by the selected season's meet rows. Previous Best is the athlete's fastest event time from the latest earlier season that contains results in the selected course. For example, a short-course export skips a newer long-course-only season when finding the comparison season.

Exports contain club-wide swimmer data and are available only to club admins and owners.

---

## Admin diagnostics and club setup

Only global owners can open **Admin → Diagnostics** to review runtime/database health, per-club record counts, major activity, and recorded application crashes. Each entry includes a request ID, timestamp, actor, club, IP address, and action summary. Passwords, share tokens, concrete bearer-token paths, and request bodies are not logged.

Club admins use **Manage** for accounts, rosters, groups, and exports in their own club. Owners can also create clubs or edit a club's name, short web address, HY3 team codes, and allowed coach email domains. Changing the web address keeps the club's existing swimmer/results/HY3 data, but old bookmarks and shared links using the previous address stop working.

Owners may delete a non-primary club after typing the full club name. Deletion removes the club from the website and deletes its coach accounts; meet results, HY3 data, and uploaded source data are retained for operator recovery. The primary club cannot be deleted.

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
- At tablet widths up to 1040px, navigation moves into the menu drawer so links do not clip.
- The spreadsheet goes into **immersive mode** when you scroll — the top filters hide so more grid is visible. Tap "Exit Immersive" (bottom-right) to get them back.
- Session times out after the share link expires; you'll be bumped to login. Just log in again.
- If something looks wrong (missing swimmer, incorrect standard), ping the admin — data issues are almost always an import problem and are quick to fix.

---

## Where to get more help

- **In-app**: click **Help** in the sidebar — everything above, plus color keys, keyboard shortcuts, and parent-view details.
- **Your admin**: permission changes, a missing swimmer after import, or standards questions.
