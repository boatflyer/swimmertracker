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

After signing in, **Home** shows the active season, default course, roster size, meet status, one important recommended next task, and direct shortcuts. Missing results, incomplete swimmer identity, and pending coach approval can appear there; optional meet-entry marking does not. The dashboard season changes on August 1; HY3 and planned-meet season attribution still changes on September 1.

### Home, season setup, and the roster lifecycle

Beginning August 1, Home shows the next **YYYY-YYYY Short Course** season; during the long-course portion of the year it uses the matching **YYYY-YYYY Long Course** season. Season settings stay visible in their own box. Choose Short Course or Long Course, then select either the upload or copy card; the dot in the upper-left corner marks the active choice. SCY and SCM share the Short Course roster, while LCM uses the Long Course roster. Copy options use full labels such as **2025-2026 Short Course**. Copying opens the large roster preview in a popup, where search, gender, and identity filters help review removals and additions before choosing **Save and continue**. The year and course type are locked after the first save; editing later changes active members and additions through the same filtered popup preview.

An unconfigured season is empty. The date-based season label does not copy every known swimmer into a new roster, and manual additions remain unavailable until setup is complete. Historical rosters are reconstructed from saved results, planned entries, and retained HY3 swimmer records when no authoritative roster is available. FMC's 2025-2026 Long Course roster keeps all 284 swimmers from its official April 2026 workbook, including College swimmers. Swimmers older than 18 use the separate **>18** age group and are not assigned youth motivational standards or Illinois age-group cuts.

Every active roster row must include **First Name, Last Name, DOB, Gender, and USA Swimming ID**. Setting up a new season creates a separate membership snapshot: leaving someone out of the new roster never removes or archives them from the source season. Copy review retains everyone initially, lets you uncheck swimmers only for the new target roster, and accepts repeatable additions with the same five required identity fields. **Upload roster correction** on Edit season is authoritative for the already configured current roster and automatically restores archived swimmers whose stored identity and USA Swimming ID match the corrected file. The safe CSV/XLSX limits and file formats are unchanged.

Archiving preserves the swimmer's identity, results, entries, aliases, and meet history. Archived swimmers disappear from normal coach, parent, meet-entry, spreadsheet, relay, analysis, search, and export views. A club owner can open **Archive**, inspect preserved meet/results history, and restore a swimmer manually. A corrected full-roster upload can also restore an exact archived match; manual additions still require an owner to restore the identity first. HY3 may still create an incomplete provisional profile when an automated result lacks complete identity data; finish that profile from the roster workflow.

Home offers setup only while the new season is unconfigured. Use **Set up current season** or **Edit current season** from Roster or Manage Club afterward. Owners also see the Archive link from Roster and Manage Club.

### 1. Team Results — individual and group times

- **Sidebar**: every swimmer in the selected Short/Long Course roster, including swimmers with no recorded results, ordered by last name and filterable by name, gender, and one or more age groups. Changing Season refreshes both the swimmer list and the selected swimmer's results.
- The selected seasonal roster stays in last-name order, including eligible swimmers who do not yet have a recorded swim. Swimmer names are normal links, so keyboard activation, copying, and opening in a new tab all reach the same swimmer.
- **Click a swimmer**: their full history loads on the right — every meet, every event, every time.
- **Filters** (top of detail panel):
  - *Event Search* — type "100 Free" to narrow down.
  - *Season* — choose a combined **YYYY-YYYY Short/Long Course** season, matching Roster and Group Times. Meet dates determine the Short/Long Course season, while each result still shows its actual SCY, SCM, or LCM course. **All seasons** applies immediately on the first selection.
  - *Meet* — open the checkbox dropdown to choose one or more meets from the selected season. It closes when you click elsewhere or press Escape.
  - *Personal Bests* — check to show the fastest time per event and course within the current filters. PBs are calculated from the stored times rather than depending on a file flag.
- Age groups use championship eligibility on the applicable meet's first day. Results uses the current or next championship cycle; Group Times, Relay Builder, exports, and family links use the selected season and course. A swimmer may appear in more than one staggered championship group. If no date of birth is available, the imported age is used internally; the date of birth itself is never returned by the swimmer APIs.
- **Colored pills** on each time = USA Swimming standard tier (B, BB, A, AA, AAA, AAAA). National tiers remain visible alongside Illinois qualifier badges instead of being replaced by them.
- **↓ 2.3s** next to a time = how much they dropped from the previous swim in that event.

Switch to **Group Times** for the spreadsheet view:

- Pick a full **YYYY-YYYY Short/Long Course season + Gender + one or more Age Groups**; age selections are combined, so choosing 11 and 12 shows both groups. The underlying SCY, SCM, or LCM course stays tied to the season choice.
- Group Times omits unusual course/date mismatches, such as an SCY meet held during the Long Course portion of the competition calendar. Those swims remain available in Individual Times under the date-based Long Course season.
- If staggered championship dates place a swimmer in two selected groups, their standards color uses the older applicable championship age so the result stays consistent regardless of selection order.
- Each swimmer starts with a *Previous Best* row: their fastest result in each event from the immediately preceding season in the same course. If they did not swim that event in the preceding season, the cell stays blank rather than falling back farther.
- Meet rows show only the fastest result from that meet. The inspector history keeps every round and its full name.
- A double rule separates each swimmer, matching the printed/exported workbook layout.
- **Bold time** = qualifies for Illinois Age Group Championships.
- **Italic time** = qualifies for Illinois Regionals. A time that also qualifies for Age Groups is bold only, without the lower Regional indicator.
- For ages 15–18, SCY shows the matching winter cuts, LCM shows the matching summer cuts, and SCM shows both winter and summer Regionals/Championships with season labels.
- **Click any result cell** to open the inspector — it pushes the full Group Times workspace left on desktop and opens as a bottom sheet on mobile. It shows the meet, exact time, next standard, and full round history.
- Moving between Individual Times and Group Times carries the selected season/course plus compatible gender and age filters even when the destination view is already cached. On phones, Individual Times uses stacked result cards so meet, time, round, and place do not depend on horizontal scrolling.
- **"Show standards"** button above the grid opens a reference row with the exact qualifying times per event.
- **Arrow keys** navigate cells once the grid is focused.
- Switching between **Swimmers** and **Group Times** does not reload the page. Your selected swimmer, filters, generated sheet, inspector, and scroll position remain where you left them.
- The last valid season, gender, and age group are restored the next time you open Group Times for that club. Cached navigation waits for the sheet choices to load before restoring them, so switching views cannot leave Gender blank or the sheet loading indefinitely.

Open **More → Relay Builder · Experimental** for lineup suggestions:

- Pick a combined Short/Long Course Season + Gender + Age Group + Relay Type (200/400/800 Free or 200/400 Medley).
- The app solves for the fastest possible lineup using each swimmer's best times.
- For medley: it picks the best assignment of swimmers to Back / Breast / Fly / Free.
- **Alternates** below the main card show other available combinations when the roster or coaching plan changes.
- Projected lead-off times use the recorded flat start; the other three legs use the relay-start adjustment.
- Relay Builder restores the last season, gender, age group, and relay event used for that club, and uses membership from that selected seasonal roster.

### 2. More → Family Access — give parents read-only access

- **Quickest way**: open the page you want to share (Individual Times or a specific Group Times selection), click the **share icon** in the top-right, confirm the displayed roster/filter scope, pick an expiration, click **Create Link**, then **Copy Link** + **Done**. Selecting one swimmer does not create a swimmer-only link; the scope message says whether the full or filtered roster will be shared.
- **Scoped sharing**: if you're on a specific Spreadsheet group (e.g. 11-12 Girls), the link can be scoped to just that group — parents only see their own age group's data.
- **Family Access page**: create access directly by naming the family or purpose—the label field suggests **Parents** by default—choosing swimmer results or a group-sheet scope, and setting an expiration. The same page lists every link with Copy, Preview, and Revoke controls.
- **Expirations**: 24 hours / 7 days (default) / 30 days / no expiration.
- Parents never see a login screen — the link logs them in automatically with read-only access.

---

## Planning a meet and adding results

Open **Meets** before entries are due:

1. Use the left side of the page to choose a combined season such as **2026-2027 Short Course** or **2026-2027 Long Course**, or search by meet name or location. Within each year, Short Course is listed before Long Course. The meet date determines which season contains the meet, while the row keeps the exact SCY, SCM, or LCM course. Both course seasons are offered for every year represented in the meet list, and the selected season is remembered for the club. The **All meets**, **Past meets**, and **Future meets** tabs narrow the table by timing, while each row shows whether results have been added. Click any data-column heading to sort it, then click again to reverse the direction.
2. Choose **Plan future meet** to enter dates and details manually, or **Add past meet** to create the meet while uploading Hy-Tek results. Each choice includes a short description, the **Add a meet** menu at the top provides the same two paths, and manual create and edit forms open in focused popup dialogs.
3. Open a meet name to review its readiness summary, dates, location, course, entry deadline, entry count, results status, and notes. The larger **Back to meets** control returns to the page you arrived from when possible, with Meets as its fallback. **Edit meet** is in the top action row, and Meet information appears before the uploaded-file list. A past meet missing results also provides an **Upload results** shortcut directly in the table.
4. On a meet, **Add results** is the primary action; after results exist, it changes to **Update results**. Use the bordered **Mark entries** button beside the other top actions when you need the manual entry grid, then click an event cell or press Space/Enter to toggle an **X**. Entry swimmers are ordered by last name and carry external-CSS gender labels. Search by swimmer name, narrow by gender or age, or show only swimmers who already have an entry. Events with imported results are marked automatically. Entry mode initially shows the full permitted roster; its optional filters are remembered for the next visit. The columns follow exactly the meet's stored event program in order; when no custom program exists, the grid uses the full individual-event catalog.
5. Choose **Save and exit** once the entry grid is correct. Save and Cancel return to the meet you started from, and Cancel/navigation warns before discarding changed entries. HY3 entries or results can be loaded through **Add results**.
6. After the meet, return to the meet and choose **Add results** to upload an HY3 or Meet Manager file; use **Update results** for a corrected or expanded file later.
7. Drop in the styled upload area or choose **Browse files**, select an `.hy3`, `.mdb`, or supported `.zip`, then choose **Continue**. The page shows an upload/processing animation until the preview is ready. A batch may contain up to 20 extracted result files in total.
8. Club swimmers are matched automatically when possible. Swimmers marked `UN-0` appear under **Need your decision** the first time, even when the file provides an exact roster suggestion; choose the existing swimmer, create a profile, remember that the swimmer should be ignored, or leave the result out for now. Unrelated teams do not appear in the review. External and school files still recognize exact club matches while hiding unmatched ordinary competitors, but unresolved `UN-0` swimmers remain actionable. Then choose **Add results**.

Starting from the meet carries its context into the upload, so there is no separate “connect results to” choice. To create an unplanned meet from a result file, open **Meets**, choose **Add past meet**, and upload the file. An exact same-name/date meet is reused instead of duplicated. When every valid result in the file uses the same course, the new meet is created with that SCY, SCM, or LCM course; empty and mixed-course files leave it undecided.

A planned meet may be saved without a course while it is still a draft, but a course must be selected before manual entries can be edited. Saving a filtered entry matrix changes only the visible swimmers; existing entries for swimmers outside those gender/age filters are preserved.

The same file can be re-uploaded safely — existing rows for that meet are replaced cleanly.

Each accepted meet adds its eligible club swimmers only to the roster matching that meet's school year and course type. Importing an older meet therefore updates that historical roster without changing the current roster.

Uploaded result files and import records stay with the club even if an owner later changes the short name used in the club's web address.

The full HTTP request is limited to 25 MB by default. Each club can retain up to 2,000 uploaded result files or 512 MB of source files; reaching either limit blocks new uploads until an operator removes old files. Upload submissions are limited to 30/hour per client. While an upload is running, the button changes to **Adding results…** and duplicate submissions are blocked.

The result uploader accepts HY3 files, ZIP bundles containing HY3 files, Meet Manager backup ZIPs, and direct Meet Manager MDB databases. Backup ZIPs must contain exactly one MDB. ZIP archives are limited to 100 entries, 20 result files, 16 MB per expanded HY3 file, 64 MB per MDB, and 64 MB expanded data in total. Encrypted archives, unsafe paths, symbolic links, nested ZIP files, uncommon compression methods, mixed HY3/MDB archives, and suspicious compression ratios are rejected. Other ordinary files inside the ZIP are ignored.

The same exact file triggers a visible duplicate warning. Re-importing is still available when a corrected file arrives or a swimmer match needs to change.

Opening an earlier file immediately shows an **Opening review…** state so repeated clicks are unnecessary. Confirming an import returns to a refresh-safe summary page; refreshing does not resubmit the import.

---

## Maintaining the roster

Open **Roster** to manage the configured current-season swimmer table or select an earlier Short/Long Course roster from the season dropdown. Within each school year, Short Course is listed before Long Course everywhere. Historical rosters are read-only and use the eligibility age saved with that season instead of recalculating against today's cutoff. The remaining filters narrow the table by gender, one or more age groups, name, or USA Swimming ID and are remembered for the club. Swimmers default to last-name/first-name order; click a table heading to reverse or change the sort. Swimmers older than 18 remain visible under **>18**; only swimmers with unknown eligibility age are omitted. All matching swimmers remain in one continuously scrollable table; on the current roster, use its checkbox column to select individual swimmers or every currently filtered swimmer, then choose **Remove Selected** to confirm moving the group to Archive. Clicking a swimmer opens an in-page profile popup without writing that swimmer into the URL, so opening someone in Individual Times does not reopen them when you later visit Roster. The row menu retains the existing edit and archive actions for the current roster.

Until the current Short/Long Course roster is configured, **Individual Times**, **Group Times**, Relay Builder, Analysis, and exports use the latest earlier stored roster. The Roster page itself remains empty for the unconfigured season. This fallback limits the swimmer choices without deleting older results: opening an eligible swimmer in Individual Times still shows that swimmer's retained history. HY3 review can still match any non-archived known identity so an older or unaffiliated swimmer is not duplicated when a meet adds them to its proper season roster.

Archiving preserves the swimmer's stored results, meet entries, aliases, and meet history; it does not permanently delete anything. Archive access remains owner-only, and a bulk removal is all-or-nothing so a partial roster change is not saved if any selected swimmer is invalid. Manual creation and regular roster imports require First Name, Last Name, DOB, Gender, and USA Swimming ID.

Use **Edit current season** to upload a corrected `.csv` or `.xlsx` roster. A roster can contain up to 10,000 data rows. XLSX workbooks must be unencrypted and are rejected if their expanded archive is larger than 32 MB or has an unsafe archive structure/compression ratio.

Rows without a USA Swimming ID are rejected by manual creation and regular roster imports. HY3-created provisional profiles are the automated-ingest exception and are marked as needing identity review until completed.

Meet planning is a separate coach permission. A club administrator can grant it without granting upload or sharing access. Creating a meet, editing entries, and reviewing a result file update within the current screen; the browser does not need to reload the complete website for each step.

---

## Exporting results and entries

In **Group Times**, choose **Export** before or after generating a sheet, select the season to export, then select any combination of age groups and genders in the popup. Excel creates one worksheet per selected exact age and gender, while CSV creates a ZIP with one CSV tab file per selected group. Both genders can be included in the same export, and each tab contains only that group's standards, cuts, swimmers, and attended meets.

In meet-entry mode, the same **Export** menu exports the authoritative meet event order for the visible gender/age filters. XLSX and CSV use **X** for saved entries.

The selected download button changes to **Preparing…** and duplicate submissions are blocked while the export is generated.

Each athlete starts with a **Previous Best** row followed by the selected season's meets whose event program allows the visible age group. HY3 and Meet Manager imports supply the event age ranges; manual and older meets without that data fall back to saved entries/results. XLSX reapplies eligibility independently for every exact-age-and-gender tab. Saved entries appear as **X** marks, result cells contain only the meet's fastest time, and a retained planned meet says **Not attending** in CSV for an athlete who did not enter it.

---

## Admin diagnostics and club setup

Only global owners can open **Admin → Diagnostics** to review runtime/database health, per-club record counts, major activity, and recorded application crashes. While the page is visible, the browser sends an uncached ping every two seconds and shows the latest browser-to-server round trip plus a rolling average of the last 15 pings; app CPU and resident memory update in the same response. App CPU is the processor time used by the web-app process between samples, expressed against one CPU core: `100%` means one core was fully occupied during that interval, and multiple busy threads can exceed `100%`. The card also shows the raw CPU milliseconds, interval length, and update time so small idle values remain visible. Polling stops when the page is hidden or closed, and the server process sampler is not created until Diagnostics is opened. Each entry includes a request ID, timestamp, actor, club, IP address, and action summary. Passwords, share tokens, concrete bearer-token paths, and request bodies are not logged.

Navigation and normal form actions throughout the coach and owner areas update the current screen instead of reloading the whole website. This includes Admin, Diagnostics filters, club setup, Manage, Family Access, Meets, and Import. Browser Back and Forward continue to work. File exports still download normally, and logging out intentionally ends the current page session.

Club admins use **Manage** for accounts and roster access in their own club. Owners can also create clubs or edit a club's name, short web address, HY3 team codes, and allowed coach email domains. Changing the web address keeps the club's existing swimmer/results/HY3 data, but old bookmarks and shared links using the previous address stop working.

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

- **On mobile**, the Results detail replaces the roster — use the **Swimmer list** button.
- At tablet widths up to 1040px, navigation moves into the menu drawer so links do not clip.
- The spreadsheet goes into **immersive mode** when you scroll — the top filters hide so more grid is visible. Tap "Exit Immersive" (bottom-right) to get them back.
- Session times out after the share link expires; you'll be bumped to login. Just log in again.
- If something looks wrong (missing swimmer, incorrect standard), ping the admin — data issues are almost always an import problem and are quick to fix.

---

## Where to get more help

- **In-app**: open **Quick Tour** for the shortest path through the tasks available to your account. Families get a separate three-step tour for finding and reading results.
- **Your admin**: permission changes, a missing swimmer after import, or standards questions.
