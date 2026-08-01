# Multi-Club Model

Last updated: 2026-08-01

Swim Results serves multiple clubs from one Flask application. Each public page is under `/club/<club-web-address>/...`; for example, `/club/fmc/spreadsheet`.

## Club identity

Each row in the global `clubs` table has:

- `display_name` — the name coaches and families see;
- `slug` — the short name used in the public web address;
- `namespace_slug` — the stable internal name used by database tables and uploaded-file directories;
- `team_codes` — Hy-Tek codes accepted during import;
- `coach_email_domains` — email domains allowed to sign up for that club;
- `is_default` — marks the primary club.

Owners can change the display name or public web address. The internal namespace does not change, so swimmer, result, share-link, group, HY3, and uploaded-file data stays in place. Old bookmarks and share links containing the previous public address stop working.

## Data isolation

Tenant data lives in prefixed tables such as:

```text
club_fmc__swimmers
club_fmc__results
club_fmc__share_links
club_rise__swimmers
club_rise__results
club_rise__share_links
```

`infra/club_namespace.py` installs temporary views and triggers so domain repositories can use the base table names while the active request is routed to the correct tenant tables.

Only the configured primary club may bootstrap old unprefixed data. A newly created non-primary club always starts with empty tenant tables.

Global control tables are not prefixed:

- `clubs`
- `coach_accounts`
- `coach_email_verifications`
- `coach_password_resets`
- `audit_logs`
- `schema_version`

Every club-level account operation must filter `coach_accounts` by `club_slug`.

## Routing and sessions

`ClubPathPrefixMiddleware` resolves the club before Flask dispatch. Frontend requests use the prefix rendered into the current browser tab through `SwimLib.clubUrl()`; do not send tenant API requests to bare `/api/...` paths.

Coach sessions include `tenant_slug`. A coach cannot use the same session to access another club's protected pages. Global owner sessions can inspect all clubs through the Admin Console.

Parent sessions are created by a tenant-scoped share link and cannot cross into another club.

## Creating and editing clubs

Owners use the Admin Console to create a club. Creation:

1. validates the public web address, team codes, and email domains;
2. creates empty result and HY3 namespaces without copying another club's data;
3. stores the global club row;
4. refreshes the in-memory tenant registry immediately.

Editing the public web address updates matching `coach_accounts.club_slug` rows in the same transaction. The stable namespace remains unchanged.

## Deleting clubs

Only an owner can delete a club, and the form requires the exact display name plus a CSRF token. The primary club cannot be deleted.

Deletion removes:

- the `clubs` row;
- coach accounts assigned to the club;
- those accounts' email-verification and password-reset tokens.

Deletion retains:

- tenant-prefixed swimmer, result, group, share-link, and HY3 tables;
- uploaded HY3 source files;
- audit history.

This makes an accidental deletion recoverable. Recreating the club with its original web address reconnects the same namespace only when that address matches the retained namespace; otherwise an operator should restore the configuration directly from backup.

## Signup and email

Coach signup is club-specific and limited to the email domains configured for that club. The account starts inactive and unverified.

After the coach follows the verification email:

- the account can sign in with read-only access;
- the request appears on the club's Manage page;
- an administrator can approve broader permissions.

Unverified accounts are not shown in approval queues and cannot be approved through the endpoint directly.

Password resets are also club-specific. The app stores only a hash of the one-time token, expires it after one hour, and does not reveal whether the requested email has an eligible account.

## Adding tenant tables

When a new tenant-owned table or column is added:

1. add the schema migration;
2. update the corresponding `TableSpec` and column list in `infra/club_namespace.py`;
3. use the base table name in the domain repository;
4. add integration coverage proving FMC and RISE rows do not cross.
