# Multi-club model

One Flask process and one writable SQLite file serve every club. Isolation comes from explicit club URLs, session binding, stable namespace-prefixed tables, private namespace upload directories, and integration tests.

## Club identity

Each global `clubs` row contains three different kinds of identity:

| Field | Can change? | Used for |
| --- | --- | --- |
| `display_name` | Yes | Visible club branding |
| `slug` | Yes | `/club/<slug>/...`, `coach_accounts.club_slug` |
| `namespace_slug` | No through the UI | `club_<namespace>__*` tables and upload directory |

It also stores accepted `team_codes`, allowed `coach_email_domains`, and the one `is_default` flag.

Changing a public slug updates club account rows but deliberately does not rename data tables or upload storage. Existing bookmarks and share URLs containing the old slug stop working; newly rendered URLs use the new slug.

## Bootstrap and persisted configuration

At app creation, environment settings provide bootstrap club definitions. `seed_clubs()` inserts only missing rows. The runtime registry is then rebuilt from the persisted `clubs` table, which becomes authoritative.

Without explicit bootstrap variables the app seeds FMC and RISE. Useful environment inputs are:

```text
SWIMRESULTS_DEFAULT_TENANT=fmc
SWIMRESULTS_DEFAULT_TENANT_LABEL=FMC Swim
SWIMRESULTS_CLUBS=fmc:FMC Swim,rise:Rise Aquatic Club
SWIMRESULTS_COACH_EMAIL_DOMAINS=fmcaquatic.com:fmc,riseaquaticclub.com:rise
```

Owner club create/edit/delete operations refresh `TENANT_REGISTRY` and `COACH_EMAIL_DOMAIN_MAP` immediately; a process restart is not required.

## Routing

`infra.club_routing.TenantRoutes` registers normal domain rules as `/club/<club_slug><rule>`. The URL-value preprocessor removes `club_slug` from the view arguments and records a normalized value in the request environment. `infra.request_db.current_tenant()` resolves that value against the runtime registry and returns 404 for an unknown explicit slug.

Canonical route families:

- `/` — public club chooser or authenticated landing redirect.
- `/club/<slug>/...` — tenant auth, pages, APIs, uploads, share access, and help.
- `/admin/...` — global owner console and diagnostics.
- `/health`, `/robots.txt` — public operational endpoints.
- `/logout` and `/club/<slug>/logout` — deliberate dual route.

There are no bare tenant page/API aliases. A request such as `/api/swimmers` is not registered, even when the session contains a club. Browser code constructs tenant requests with `SwimLib.clubUrl()` using the current page's meta-rendered prefix, preventing one tab from silently following another tab's session club.

Host/subdomain resolution exists as a fallback when no explicit slug is present, but tenant endpoints still require an explicit club URL through the auth chokepoint. Do not make implicit session or host state the authority for a tenant mutation.

## Data isolation

Persistent tenant tables are named, for example:

```text
club_fmc__swimmers
club_fmc__results
club_fmc__planned_meets
club_fmc__share_links

club_rise__swimmers
club_rise__results
club_rise__planned_meets
club_rise__share_links
```

`get_results_db()` opens a new request connection with the selected `namespace_slug`. `install_club_namespace()` materializes any missing tenant tables and installs connection-local temp views/triggers for all base names. Repository SQL remains `SELECT ... FROM swimmers`, while SQLite directs it to that one namespace.

Global unprefixed tables are:

- `schema_version`
- `roster_data_migration_markers`
- `clubs`
- `coach_accounts`
- `coach_email_verifications`
- `coach_password_resets`
- `audit_logs`

Because `coach_accounts` is global, every club-level account query/write must include `club_slug`.

Uploaded meet files use `results/hy3_uploads/<namespace_slug>/`. Renaming a public slug therefore does not strand retained imports.

## Session isolation

Coach sessions store `tenant_slug`. A normal coach/admin session is valid only when it matches the current club. A request under a different club is unauthenticated/forbidden without destroying the valid original-club session.

Global owner sessions use `auth_role=admin` and can open any configured club plus `/admin/`. Database-backed owner privileges are refreshed from the account table; file-backed bootstrap owners are refreshed against the current bootstrap owner list.

Family sessions store the tenant slug, share-link ID, scope, and allowed filters. Each protected request reloads the tenant share-link row and checks expiry/revocation before authorizing the endpoint. A family session cannot cross clubs or open coach mutations.

## Signup and account ownership

Signup happens on a club URL and accepts only domains configured on that club. Accounts are unique by `(email, club_slug)`, so the same address may exist independently in multiple clubs when domain rules permit it.

After email verification an inactive account can sign in read-only. A club admin/owner may approve it and assign view/share/upload/meet permissions plus optional gender/age scope. Global owners can manage clubs and inspect all club account queues.

## Club lifecycle

### Create

Owner-only creation validates:

- slug length/normalization and uniqueness;
- display name;
- 2–12 character alphanumeric team codes;
- valid, non-conflicting email domains.

The new `namespace_slug` starts equal to the normalized slug. Tenant tables are created lazily on the first tenant connection; they start empty.

### Edit

Owners may change slug, display name, team codes, and signup domains. `namespace_slug` and primary-club status are not editable. A slug change updates `coach_accounts.club_slug` in the same transaction.

### Delete

Deletion is owner-only, POST-only, CSRF-protected, requires exact display-name confirmation, and refuses the primary club. It removes the club row, matching coach accounts, and their verification/reset tokens.

It intentionally retains tenant-prefixed data tables, share-link rows, uploads, and audit history for recovery. Because the deleted registry no longer exposes that namespace, restoring a club should use the original namespace configuration from backup/operations rather than assuming an arbitrary new slug reconnects it.

## Adding tenant-owned data

For a new table or column:

1. Decide whether it is genuinely tenant-owned; global control data should not be hidden behind aliases.
2. Add the next migration.
3. Add/update the `TableSpec` in `infra/club_namespace.py`, including every selected column and the real primary key.
4. Add indexes and any default data materialization.
5. Use the base table name only inside the domain repository.
6. Add tests proving the same operation produces independent FMC and RISE rows and that bare APIs remain unavailable.

Never build table names from request input inside a repository. Namespace interpolation is centralized and normalized in infrastructure.
