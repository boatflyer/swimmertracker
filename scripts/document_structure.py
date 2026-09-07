from html import escape
from pathlib import Path
import sqlite3
import sys
import textwrap
import hashlib

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "src"))
from swimresults.platform.schema import migrate_database
from swimresults.platform.shared_schema import STORAGE
from swimresults.api.registry import QUERY_SPECS, API_PATHS

VALIDATION = 'Source consolidation and C01–C11 cleanup, September 7, 2026: 373 passed, 1 skipped, 150 subtests passed in 326.73 seconds; only two pre-existing import-lifecycle failures remain, both reproduced on the original code. Includes all Chromium workflows, real imports and backend startup/restart. All 89 route rules and nine query contracts are preserved. See SwimResults_release_cleanup_handoff.md for exact failures and measurements. No live migration or deployment.'


def table(headers,rows):
    return '<div class="table-wrap"><table><thead><tr>'+''.join('<th>'+escape(str(h))+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+escape(str(c))+'</td>' for c in row)+'</tr>' for row in rows)+'</tbody></table></div>'


def diagram(title, nodes, edges, height=320):
    marker_id='arrow-'+hashlib.sha256(title.encode()).hexdigest()[:10]
    svg=['<div class="diagram"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 '+str(height)+'" role="img" aria-label="'+escape(title)+'"><title>'+escape(title)+'</title><defs><marker id="'+marker_id+'" markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8" fill="#37687a"/></marker></defs>']
    for start,end,label in edges:
        a,b=nodes[start],nodes[end];x,y=a[0]+105,a[1]+66;xx,yy=b[0]+105,b[1]
        if abs(a[1]-b[1])<30:x,y=a[0]+210,a[1]+33;xx,yy=b[0],b[1]+33
        svg.append(f'<path d="M{x},{y} C{x},{(y+yy)/2} {xx},{(y+yy)/2} {xx},{yy}" fill="none" stroke="#37687a" stroke-width="2" marker-end="url(#{marker_id})"/>')
        if label:svg.append(f'<text x="{(x+xx)/2}" y="{(y+yy)/2-8}" text-anchor="middle" class="edge">{escape(label)}</text>')
    for x,y,label in nodes:
        svg.append(f'<rect x="{x}" y="{y}" width="210" height="66" rx="12" fill="#eaf5f3" stroke="#77aea7"/>')
        for i,line in enumerate(textwrap.wrap(label,25)):
            svg.append(f'<text x="{x+105}" y="{y+27+i*21}" text-anchor="middle">{escape(line)}</text>')
    svg.append('</svg><p class="diagram-caption">'+escape(title)+'</p></div>')
    return ''.join(svg)


def flow(title, labels):
    return diagram(title,[(20+i*240,28,label) for i,label in enumerate(labels)],[(i,i+1,'') for i in range(len(labels)-1)],130)


def render():
    sections=[]
    def section(id,title,body):sections.append(f'<section id="{id}"><h2>{escape(title)}</h2>{body}</section>')
    section('source', 'Source ownership: 11 groups',
        '<p>Backend code lives under <code>src/swimresults/</code>. See <a href="source-layout.md">the source ownership map</a> for modules and dependency rules. URLs and command names are preserved.</p>'
        + table(['Group', 'Owner'], [
            ['runtime', 'Application composition, server and offline CLI'],
            ['platform', 'SQLite, tenancy, schema and operational infrastructure'],
            ['api', 'Query contracts, authorization boundary and envelopes'],
            ['access', 'Authentication, accounts and family links'],
            ['admin', 'Club/coach management, diagnostics and audit'],
            ['clubs', 'Club configuration and dashboard'],
            ['athletes', 'Profiles, Individual Times, rosters and transfers'],
            ['meets', 'Meet planning, programs, entries and entry exports'],
            ['imports', 'Durable result submissions and format adapters'],
            ['results', 'Group Times, exports, standards and relays'],
            ['shared', 'Cross-group rules and checkout resource paths'],
        ]))
    section('release-cleanup', 'Release cleanup: ownership and local presentation',
        '<p>Roster removal validates every requested member and championship scope inside one writer transaction. Explicit Individual Times roster selection is exact; result filters do not reselect membership. Name/event text filters browser-owned authorized rows locally, with stable row insights and latest-request guards. V1 search inputs, object authorization, family season rules, exports and analysis remain independent contracts.</p>'
        '<p>Historical eligibility is projected with the swimmer row; identity SQL belongs to the profile repository. Read metadata is built before serialization. See <a href="SwimResults_release_cleanup_handoff.md">the release cleanup handoff</a> for validation and limitations.</p>')
    section('api-v1', 'API V1: current implementation',
        '<p>All existing JSON consumers, meet creation/editing and result submissions now use /club/{club_slug}/api/v1. Browser and backend ship together; removed routes have no fallback. Remaining roster, account, transfer and meet-deletion forms are a subsequent API step. Archive/withdrawal and personalized result visibility remain deferred. See <a href="api-v1.md">the complete current contract</a>.</p>'
        + flow('One application boundary for HTTP commands and durable processing', ['Browser JSON / files', 'V1 + authorization', 'Application commands', 'Scoped repositories', 'SQLite + processor'])
        + table(['Protection', 'Behavior'], [
            ['Consistent responses', 'data, error and meta.request_id on every V1 response'],
            ['Idempotency', 'Same principal/club/command/key replays its recorded result; changed input conflicts'],
            ['Revisions', 'Meet and review revisions checked; saved review reads do not rerun matching'],
            ['Review efficiency', '19 snapshots read in 0.047 seconds; 874-athlete matching comparison 23.2 times faster with identical candidates'],
            ['Approval', 'Submission approval comes from persisted decisions/state; no unapproved performance rows'],
            ['Integrated processing', 'Starts with the backend; queued uploads and confirmations resume on server restart'],
            ['Schema 30', 'Command receipts, attempt history and worker heartbeat; canonical facts preserved'],
        ]))
    section('overview','What the project is today', '''<p class="lede">One Flask application, one shared SQLite result database, and backend-owned durable import processing. Jinja renders pages; Alpine and vanilla JavaScript request scoped JSON. There is no frontend build step or independent frontend deployment.</p>'''+
        table(['Question','Current answer'],[
            ['Is it API-driven?','Versioned resource APIs serve reads, meet edits, entries, family links and result submissions. Remaining HTML workflows and downloads are documented in API V1.'],
            ['Are frontend and backend separate?','Separated by responsibilities in the repository, deployed together. Jinja still owns page shells and forms.'],
            ['How are clubs isolated?','Numeric club ownership, request-local scoped views, refreshed session scopes and explicit result grants.'],
            ['What changed in phases 4–6?','Durable parse-once jobs, global canonical facts, shared relationship tables, explicit transfers and generic import ownership.'],
            ['What was preserved?','Club-visible IDs, rosters and ages, populated results, entry/export rules, family scopes, bounded relay solver and saved reviews.'],
            ['Deployment state','Implementation is local. Local schema 29 was rehearsed on a disposable backup to schema 30. Live local and production data were not migrated by this API pass.'],
        ])+diagram('Runtime components and their responsibilities',[(20,20,'Browser: pages + Alpine'),(310,20,'Flask routes + auth'),(610,20,'Registered query gateway'),(930,20,'Domain services'),(300,205,'Private source files'),(610,205,'Durable import worker'),(930,205,'Scoped SQLite views')],[(0,1,''),(1,2,''),(2,3,''),(3,6,''),(1,4,'upload'),(4,5,'read'),(5,6,'atomic save')]))
    section('features','Major user workflows',table(['User task','Entry surface','Rules and effects'],[
        ['Set up a season roster','Dashboard / roster setup','CSV/XLSX or copy a previous roster; preserve saved eligibility age and course season.'],
        ['Plan a meet','Meets and entry sheet','Dates, course, program, seeds and entries are club-owned; empty program means full catalog.'],
        ['Add results','Add Meet Results','Private upload → background reading → saved review → background atomic application.'],
        ['Study a swimmer','Individual Times / analysis dialog','One scoped detail/history contract; PB ties, event/course selection and goals remain available.'],
        ['Compare swimmers','Group Times / exports','Use the same roster and event-age eligibility for pages and CSV/XLSX.'],
        ['Build relays','Experimental relays','Top four candidates per stroke; no expansion beyond 256 medley assignments.'],
        ['Share with families','Family Access','Club-bound read-only token scope, expiry, revocation and selected gender/age/season restrictions.'],
        ['Review unlinked sources','Owner dashboard shortcut','Read-only provenance candidates; no inference that missing links justify deletion.'],
        ['Transfer an athlete','System-owner transfer page','Preview origin/destination roster; explicitly grant existing history or membership only.'],
    ])+flow('Roster setup and historical eligibility remain separate from factual identity',['Identity profile','Season/course roster','Saved eligibility age','Results + exports','Archive / restore']))
    section('reads','Read boundary and API surface',flow('Every browser query passes the same scope boundary',['Club URL','Refreshed session','Query + input checks','Scoped repository','Safe JSON envelope'])+table(['Query','Capability','Inputs','Family scope'],[(API_PATHS[s.name],s.capability,', '.join(sorted(s.inputs)) or 'None',', '.join(sorted(s.family_scopes)) or 'None') for s in QUERY_SPECS.values()])+'''<p>Responses use <code>{data, error, meta: {request_id, effective_scope}}</code>. Unsupported authority parameters are rejected. An invisible object returns 404; disallowed capabilities return 403. Returned nested lists are bounded at 50,000 items; this is a response bound, not a database execution budget. Private DOB, token and raw-record fields are removed from public projection.</p>''')
    section('writes','Mutations and page surfaces',table(['Surface','Method','Behavior'],[
        ['/login','GET / POST','Email-first account lookup; selection never authenticates. Club login still verifies password.'],
        ['/signup','GET','Select a club, then use its domain/verification/approval flow.'],
        ['/club/<slug>/upload/','GET','Presentation shell; files are submitted to the V1 API.'],
        ['/club/<slug>/upload/jobs?ids=…','GET','Saved progress, ready review or completed summaries.'],
        ['/club/<slug>/api/v1/meet-results/submissions/<id>/confirm','POST','Persist decisions and queue atomic application.'],
        ['/club/<slug>/api/v1/meet-results/submissions/<id>/<action>','POST','Retry, cancel or explicitly reprocess; CSRF and upload capability required.'],
        ['/club/<slug>/api/v1/meet-results/submissions','POST','Accept multipart HY3/MDB/ZIP files; return JSON 202, submission IDs and worker readiness.'],
        ['/club/<slug>/upload/review/<filename>','GET','Completed snapshot; existing-version re-review can reuse its private artifact.'],
        ['/admin/athletes/transfers','GET / POST','System-owner preview/confirm with explicit history policy and CSRF.'],
        ['Existing roster/meet/entry/sharing routes','POST / download','Keep their capability, selected-roster, CSRF and export contracts.'],
    ])+flow('Mutation ownership',['Capability + CSRF','Validate intent','BEGIN IMMEDIATE','Owned repository writes','Commit or rollback']))
    section('imports','Durable import lifecycle',diagram('The persisted lifecycle survives navigation and worker restarts',[(20,20,'uploaded'),(260,20,'parsing'),(500,20,'needs_review'),(740,20,'ready'),(980,20,'importing'),(980,205,'completed'),(260,205,'failed / retry'),(500,205,'cancelled')],[(0,1,''),(1,2,''),(2,3,'confirm'),(3,4,''),(4,5,'commit'),(1,6,'failure'),(4,6,'rollback'),(2,7,'cancel')])+table(['Stage','Stored state','User-visible progress'],[
        ['Receive','Private source plus SHA-256/parser-version job identity','Measured uploaded bytes; no fabricated parsing percentage.'],
        ['Read','Versioned ParsedMeetBundle JSON, saved preview, lease token and heartbeat','Reading swim results; internal parser work is indeterminate.'],
        ['Review','Saved matching suggestions and decisions, planned-meet choice','Review one meet pane; add or skip only this meet, then advance.'],
        ['Apply','One transaction for identities, facts, source evidence, roster, links, review and completion','Saving results; safe to leave and return.'],
        ['Complete','Immutable historical import snapshot plus final run ID','Results added, with populated summary and saved review.'],
        ['Recover','Expired lease reclaimed; failed application leaves no partial feature rows','Try again, cancel eligible work, or explicitly review decisions again.'],
    ])+flow('Format adapters share the same parsed and persistence contract',['HY3 / MDB / ZIP','Format adapter','ParsedMeetBundle','Matching decisions','Shared result writer']))
    section('recovery','Crash recovery and idempotency',flow('A worker process crash leaves a recoverable durable record',['Exclusive worker lock','Claim + lease token','Parse outside writer','Atomic apply + finish','Reclaim expired lease'])+'''<p>Jobs are unique by stable namespace, source hash and parser version. A duplicate upload returns its existing job; a new upload restarts a cancelled job. For a completed job, explicit reprocess is required to change decisions or parser version. Completion and feature writes commit together, so a crash cannot leave a committed result with a job still awaiting application. Cancellation invalidates the lease token; a late parser cannot publish its work. Each stage runs in a short-lived child so its heap is released on exit; the backend owns the lock and supervises each child.</p>''')
    section('schema','Database design and visibility',diagram('Shared facts are reached through club-owned relationships and explicit grants',[(20,20,'clubs'),(310,20,'club_athletes'),(610,20,'athletes + identifiers'),(930,20,'result_facts'),(20,205,'rosters + entries'),(310,205,'profiles + periods'),(610,205,'result_sources / grants'),(930,205,'canonical_meets + keys')],[(0,1,''),(1,2,''),(2,3,''),(0,4,''),(1,5,''),(3,6,'visible through'),(3,7,'meet')])+table(['Logical scoped view','Physical storage'],sorted(STORAGE.items()))+'''<p><code>swimmer_id</code> and <code>meet_id</code> remain local to a club. <code>athlete_id</code> and <code>canonical_meet_id</code> are factual identity. Ordinary feature repositories use scoped views; qualified global reads are restricted to owner/control operations. SQLite itself has no native row-level security.</p>''')
    section('transfers','Transfer without copying results',diagram('An explicit historical grant adds visibility without duplicating the athlete or fact',[(20,20,'Origin club membership'),(340,20,'One canonical athlete'),(760,20,'Destination membership'),(20,205,'Origin result sources'),(340,205,'Existing result facts'),(760,205,'Snapshot result grants')],[(0,1,''),(1,2,'owner confirms'),(3,4,''),(4,5,'history choice'),(5,2,'visible results')])+table(['Choice','Destination receives','Origin retains'],[
        ['Membership only','A relation to the same athlete, private profile and selected roster membership; no new history grant','Its saved rosters and visible results'],
        ['Existing history','The same membership plus references to currently visible facts','Its own sources and history; no result copy or deletion'],
        ['Future imports','Visible only through their own source or a later explicit grant','No automatic cross-club sharing'],
    ])+'''<p>The transfer record stores actor, athlete, origin, destination, effective date and policy. Membership periods record effective history. Future-dated transfers are rejected; this implementation does not schedule future membership changes. Private origin paths are replaced by neutral transfer references in destination projections.</p>''')
    section('deletion','Meet deletion and provenance',flow('Deleting a planned meet retracts exact club source contributions',['Planned meet links','Exact source + meet','Remove owned rows','Retained source/grant?','Fact stays protected'])+'''<p>The delete service removes the current club’s linked contributions and planning children, preserving identities and historical rosters. Other sources and explicit grants still reference the canonical fact. The dashboard’s owner-only unlinked-source preview is advisory and performs no cleanup.</p>''')
    section('migration','Migration and rollout roadmap',table(['Phase','Implementation','Acceptance boundary'],[
        ['4 · Durable imports','Private normalized artifact, job uniqueness, lease/heartbeat, backend-owned processor, saved status/review, real upload bytes','Restart/retry/cancel tests and populated browser/import tests'],
        ['5 · Shared schema','Version 29 cutover, club-scoped relations, canonical facts, unified standards, FK/index coverage, private archival inventory','Per-table reconciliation, trusted-identity conflicts, cross-club projections, rollback rehearsal'],
        ['6 · Transfer and cleanup','Owner transfer preview/confirm, explicit grants, generic import modules/evidence fields, global sign-in/signup','No duplicated athlete/result facts; scope, CSRF, source deletion and entry behavior retained'],
    ])+flow('Promotion is an offline, reversible release procedure',['Stop web service','Back up code + SQLite','Migrate + reconcile','Start web service','Smoke tests / rollback'])+'''<p>The cutover inventories every legacy table and extra column. It copies through the runtime constraints, checks row counts and foreign keys, then drops old physical tenant tables with the version-29 ledger update. A failed cutover rolls back to its version-28 input; earlier schema upgrades remain applied. Restore the matching backup and code for a full rollback.</p><p>Local rehearsal: schema 27 → 29, 40 inventoried tables, 6,600 legacy rows, no foreign-key errors. Production was inspected read-only and remains at schema 26.</p>''')
    connection=sqlite3.connect(':memory:');migrate_database(connection)
    tables=[r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    details=[]
    for name in tables:
        columns=[(r[1],r[2], 'Yes' if r[3] else '',r[4] if r[4] is not None else '—',r[5] or '') for r in connection.execute(f'PRAGMA table_info("{name}")')]
        fks=[(r[3],r[2],r[4] or 'primary key',r[6]) for r in connection.execute(f'PRAGMA foreign_key_list("{name}")')]
        details.append('<details><summary>'+escape(name)+' <small>('+str(len(columns))+' columns)</small></summary>'+table(['Column','Type','Required','Default','PK position'],columns)+(table(['Column','References','Target','On delete'],fks) if fks else '')+'</details>')
    connection.close()
    section('catalog','Complete physical schema catalog','<p>Generated from a fresh schema-30 database. Expand a table for its columns and foreign keys. No private data rows are included.</p>'+''.join(details))
    section('validation','Validation and practical limits', '<p>'+escape(VALIDATION)+'</p>'+table(['Topic','Current boundary'],[
        ['Parser progress','Upload bytes and batch completion are measured; internal parsing remains indeterminate.'],
        ['Historical identities','Ambiguous identifiers remain separate and are reported; names alone never merge athletes.'],
        ['Missing provenance','Only surviving evidence can be backfilled; discarded historical source support is not guessed.'],
        ['Retired clubs','Routes/accounts are removed; factual relationships remain archived via retired control records.'],
        ['Operational rollout','No production deploy, migration or service restart was performed in this task.'],
    ]))
    nav=''.join(f'<a href="#{id}">{label}</a>' for id,label in [('overview','Overview'),('features','Features'),('reads','API'),('imports','Imports'),('schema','Data model'),('transfers','Transfers'),('migration','Roadmap'),('catalog','Schema catalog'),('validation','Validation')])
    return '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Swimresults · Structural reform and current architecture</title><style>
:root{font-family:system-ui,sans-serif;color:#173447;background:#f3f6f8;font-size:16px;line-height:1.6}body{margin:0}header{background:#143b50;color:white;padding:48px max(24px,calc((100vw - 1260px)/2))}header p{color:#cce2ea;margin:8px 0}h1{font-size:clamp(28px,4vw,48px);line-height:1.15;max-width:1050px;margin:12px 0}nav{display:flex;gap:18px;flex-wrap:wrap;padding:18px 24px;background:white;border-bottom:1px solid #dce6eb}nav a,a{color:#126b80}main{max-width:1260px;margin:32px auto;padding:0 22px}section{background:white;border:1px solid #dce6eb;border-radius:16px;padding:30px;margin-bottom:26px;scroll-margin-top:20px}h2{font-size:27px;margin:0 0 18px;line-height:1.25}.lede{font-size:20px;max-width:1000px}.table-wrap{overflow:auto;margin:18px 0}table{border-collapse:collapse;width:100%;font-size:14px}th{background:#edf3f6;text-align:left;color:#164158}th,td{padding:12px 14px;border-bottom:1px solid #dde7eb;vertical-align:top}tbody tr:nth-child(even){background:#f8fafb}code{font-size:.9em;background:#edf3f6;padding:2px 5px;border-radius:4px}.diagram{overflow:auto;margin:22px 0;border:1px solid #dfeaea;border-radius:12px;background:#fafdfd}.diagram svg{width:100%;min-width:740px;display:block}.diagram text{font:16px system-ui;fill:#173447}.diagram .edge{font-size:13px}.diagram-caption{font-size:14px;margin:0;padding:12px 18px;border-top:1px solid #dfeaea;color:#365c6d}details{border:1px solid #dce6eb;border-radius:9px;margin:10px 0;padding:12px 16px}summary{cursor:pointer;font-weight:650}small{font-weight:400;color:#587080}footer{padding:24px;text-align:center;color:#567080}@media print{body{background:white}header{padding:18px;background:white;color:#173447}header p{color:#365c6d}nav{display:none}main{padding:0;margin:0}section{break-inside:auto;border:none;padding:12px 0}svg,tr{break-inside:avoid}.diagram svg{min-width:0}details{break-inside:avoid}}
</style></head><body><header><p>SWIMRESULTS · SEPTEMBER 7, 2026 · SCHEMA 30</p><h1>Current architecture and structural reform</h1><p>Components, user flows, API boundaries, canonical data, and the phases 4–6 implementation.</p></header><nav aria-label="Report sections">'''+nav+'</nav><main>'+''.join(sections)+'''</main><footer>Generated by scripts/document_structure.py · See cleanup-roadmap.md, architecture.md, db_schema.md and query-api.md for the active references.</footer></body></html>'''


if __name__=='__main__':
    Path('docs/structural-reform.html').write_text(render())
