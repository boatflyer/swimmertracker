# Coach Guide

A quick reference for using Swim Results. For a short, interactive introduction inside the website, open **Quick Tour** from the navigation.

---

## Logging in

- Go to your club's URL (e.g. `www.example.invalid/club/fmc/login`).
- Enter your coach email + password. Your session stays logged in for the day.
- **New here?** Choose your club, sign up from its login page, and verify the email message. Verification grants read-only access; an admin then reviews the request before granting sharing or upload permissions. Unverified signups do not appear in the approval queue.
- New passwords must be 8–128 characters. Signup is limited to five submissions per hour from one client, so wait before retrying if the rate-limit message appears.
- Forgot your password? Choose **Forgot password?** on the sign-in page. The one-time email link expires after one hour.

---

## The main things you'll use

After signing in, **Home** shows one recommended next task, recent meets, and three direct shortcuts. Most work starts from a meet: plan it, record attendance, add results, then use those results with swimmers, groups, relays, or families.

### 1. Team Results — individual and group times

- **Sidebar**: every swimmer in the system, filterable by name, gender, and one or more age groups.
- **Click a swimmer**: their full history loads on the right — every meet, every event, every time.
- **Filters** (top of detail panel):
  - *Event Search* — type "100 Free" to narrow down.
  - *Course* — SCY, LCM, SCM.
  - *Season* — limit to a given swim season.
  - *Personal Bests* — check to show only best-ever times per event.
- **Colored pills** on each time = USA Swimming standard tier (B, BB, A, AA, AAA, AAAA).
- **↓ 2.3s** next to a time = how much they dropped from the previous swim in that event.

Switch to **Group Times** for the spreadsheet view:

- Pick **Season + Gender + one or more Age Groups + Course**; age selections are combined, so choosing 11 and 12 shows both groups.
- *Course* toggles between Short course (Y) and Long course (M). Columns, standards reference, and Illinois cuts all switch with the course.
- Each swimmer starts with a *Season Best* row (their fastest time in each event during the selected season) plus one row per meet.
- A double rule separates each swimmer, matching the printed/exported workbook layout.
- **Bold time** = qualifies for Illinois Age Group Championships.
- **Italic time** = qualifies for Illinois Regionals.
- For ages 15–18, the standards band and inspector show the official **Winter Championships**, **Winter Regionals**, **Summer Championships**, and **Summer Regionals** cuts.
- **Click any cell** to open the inspector on the right — shows the meet, the exact time, how close to the next standard, and a mini-history.
- **"Show standards"** button above the grid opens a reference row with the exact qualifying times per event.
- **Arrow keys** navigate cells once the grid is focused.
- Switching between **Swimmers** and **Group Times** does not reload the page. Your selected swimmer, filters, generated sheet, inspector, and scroll position remain where you left them.
- The last valid season, gender, age group, and course are restored the next time you open Group Times for that club.

Open **More → Relay Builder · Experimental** for lineup suggestions:

- Pick Season + Gender + Age Group + Course + Relay Type (200/400/800 Free or 200/400 Medley).
- The app solves for the fastest possible lineup using each swimmer's best times.
- For medley: it picks the best assignment of swimmers to Back / Breast / Fly / Free.
- **Alternates** below the main card show other available combinations when attendance or coaching plans change.
- Projected lead-off times use the recorded flat start; the other three legs use the relay-start adjustment.
- Relay Builder restores the last season, gender, age group, course, and relay event used for that club.

### 2. More → Family Access — give parents read-only access

- **Quickest way**: open the page you want to share (Results or a specific Spreadsheet group), click the **share icon** in the top-right, pick an expiration, click **Create Link**, then **Copy Link** + **Done**.
- **Scoped sharing**: if you're on a specific Spreadsheet group (e.g. 11-12 Girls), the link can be scoped to just that group — parents only see their own age group's data.
- **Family Access page**: create access directly by naming the family or purpose, choosing swimmer results or a group-sheet scope, and setting an expiration. The same page lists every link with Copy, Preview, and Revoke controls.
- **Expirations**: 24 hours / 7 days (default) / 30 days / no expiration.
- Parents never see a login screen — the link logs them in automatically with read-only access.

---

## Planning a meet and adding results

Open **Meets** before entries are due:

1. Open the **Create meet** menu and choose either **Plan manually** or **From HY3 results**. Manual create and edit forms open in focused popup dialogs.
2. Open the meet. Every active roster swimmer is listed and defaults to **No**; mark only attending swimmers **Yes**. Search and filter by gender, multiple coaching age bands, group, or attendance. The swimmer rows scroll inside the attendance panel while the controls and Save action remain reachable.
3. Open **Team Results → Group Times** and choose **Edit meet entries** at the top. Select the meet, configure its event program in the popup, choose **Edit entries**, then mark entered events with an **X**. Non-attending rows stay gray and disabled.
4. After the meet, return to that workspace and choose **Add results**.
5. Drop in the `.hy3` file or a `.zip` containing HY3 files, then choose **Continue**. A batch may contain up to 20 extracted HY3 files in total.
6. For club-only files, review only unresolved club swimmers. For external or multi-team files, existing club swimmers are matched automatically and other-team swimmers are ignored without a review table. Then choose **Add results**.

Starting from the meet carries its context into the upload, so there is no separate “connect results to” choice. To create an unplanned meet from a result file, open **Meets**, choose **Create meet → From HY3 results**, and upload the file. An exact same-name/date meet is reused instead of duplicated.

The same file can be re-uploaded safely — existing rows for that meet are replaced cleanly.

Uploads and imported HY3 records stay with the club even if an owner later changes the short name used in the club's web address.

The full HTTP request is limited to 25 MB by default. Each club can retain up to 2,000 uploaded HY3 files or 512 MB of source files; reaching either limit blocks new uploads until an operator removes old files. Upload submissions are limited to 30/hour per client. While an upload is running, the button changes to **Adding results…** and duplicate submissions are blocked.

ZIP archives are limited to 100 entries, 20 HY3 files, 16 MB per expanded HY3 file, and 64 MB expanded HY3 data in total. Encrypted archives, symbolic links, nested ZIP files, uncommon compression methods, and suspicious compression ratios are rejected. Other ordinary files inside the ZIP are ignored.

The same exact file triggers a visible duplicate warning. Re-importing is still available when a corrected file arrives or a swimmer match needs to change.

Opening an earlier file immediately shows an **Opening review…** state so repeated clicks are unnecessary. Confirming an import returns to a refresh-safe summary page; refreshing does not resubmit the import.

---

## Maintaining the roster

Open **Roster** to search all swimmers, filter across multiple age groups, add a swimmer manually, or edit identity details. Clicking a swimmer opens an in-page profile popup with identity details and an **Open individual times** action. USA Swimming ID is optional; a later roster or HY3 import can attach the ID to the same swimmer.

Admins and owners can choose **Import roster** on this page and upload a `.csv` or `.xlsx` file. A roster can contain up to 10,000 data rows. XLSX workbooks must be unencrypted and are rejected if their expanded archive is larger than 32 MB or has an unsafe archive structure/compression ratio.

The Import button shows **Importing…** and prevents an accidental second submission while the first request is pending.

Rows without a USA Swimming ID create provisional swimmer profiles instead of disappearing. If a later roster row contains the ID and matches the same swimmer, the importer attaches it to that profile.

Meet planning is a separate coach permission. A club administrator can grant it without granting upload or sharing access. Creating a meet, saving attendance, and reviewing a result file update within the current screen; the browser does not need to reload the complete website for each step.

---

## Exporting results and entries

In **Group Times**, use the single **Export** menu and choose **Excel workbook** or **CSV file**. The download matches the current authorized season, course, gender, selected age bands, event columns, and standards rows.

In meet-entry mode, the same **Export** menu exports the meet's event order. XLSX uses **X** for entries and gray event cells for non-attending swimmers; CSV writes **Not attending** explicitly.

Admins and owners can still create a separate full-club export:

1. Open **Manage** and find **Full club export**.
2. Choose the season and course.
3. Select **Download XLSX** for a workbook with one tab per gender and exact age, or **Download CSV ZIP** for one CSV file per equivalent tab.

The selected download button changes to **Preparing…** and duplicate submissions are blocked while the export is generated.

Each athlete starts with a **Previous Best** row followed by the selected season's meet rows. Previous Best is the athlete's fastest event time from the latest earlier season that contains results in the selected course. For example, a short-course export skips a newer long-course-only season when finding the comparison season.

Exports contain club-wide swimmer data and are available only to club admins and owners.

---

## Admin diagnostics and club setup

Only global owners can open **Admin → Diagnostics** to review runtime/database health, per-club record counts, major activity, and recorded application crashes. Each entry includes a request ID, timestamp, actor, club, IP address, and action summary. Passwords, share tokens, concrete bearer-token paths, and request bodies are not logged.

Navigation and normal form actions throughout the coach and owner areas update the current screen instead of reloading the whole website. This includes Admin, Diagnostics filters, club setup, Manage, Family Access, Meets, and Import. Browser Back and Forward continue to work. File exports still download normally, and logging out intentionally ends the current page session.

Club admins use **Manage** for accounts, rosters, and exports in their own club. Owners can also create clubs or edit a club's name, short web address, HY3 team codes, and allowed coach email domains. Changing the web address keeps the club's existing swimmer/results/HY3 data, but old bookmarks and shared links using the previous address stop working.

Owners may delete a non-primary club after typing the full club name. Deletion removes the club from the website and deletes its coach accounts; meet results, HY3 data, and uploaded source data are retained for operator recovery. The primary club cannot be deleted.

---

## Common tasks / recipes

- **"Which girls in 13-14 made the Regional cut in 100 Back?"**
  → Team Results → Group Times → 25-26 / F / 13-14 → find the 100 BK column → italic times = Regional qualified.

- **"I need a relay lineup for 11-12 Boys 200 Medley."**
  → More → Relay Builder · Experimental → 25-26 / M / 11-12 / 200 Medley. Card shows the optimal 4 swimmers.

- **"Show Alex's parents only Alex's age group."**
  → Team Results → Group Times → load Alex's group → share icon → *Scope: this group only* → copy the link to them.

- **"I made a bad share link."**
  → More → Family Access → find the link → **Revoke**. Takes effect immediately.

- **"Did the import work?"**
  → Meets → open the meet → confirm **Results are ready** → use Team Results to spot-check a swimmer.

---

## Tips

- **On mobile**, the Results detail replaces the roster — use the **Back to roster** button.
- At tablet widths up to 1040px, navigation moves into the menu drawer so links do not clip.
- The spreadsheet goes into **immersive mode** when you scroll — the top filters hide so more grid is visible. Tap "Exit Immersive" (bottom-right) to get them back.
- Session times out after the share link expires; you'll be bumped to login. Just log in again.
- If something looks wrong (missing swimmer, incorrect standard), ping the admin — data issues are almost always an import problem and are quick to fix.

---

## Where to get more help

- **In-app**: open **Quick Tour** for the shortest path through the tasks available to your account. Families get a separate three-step tour for finding and reading results.
- **Your admin**: permission changes, a missing swimmer after import, or standards questions.
