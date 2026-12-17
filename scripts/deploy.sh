#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REMOTE_HOST="${REMOTE_HOST:-}"
REMOTE_USER="${REMOTE_USER:-}"
REMOTE_DIR="${REMOTE_DIR:-~/projects/swimresults}"
SERVICE_NAME="${SERVICE_NAME:-swimresults-web}"
LOCAL_HEALTH_URL="${LOCAL_HEALTH_URL:-http://127.0.0.1:5000/health}"
PUBLIC_HEALTH_URL="${PUBLIC_HEALTH_URL:-}"
SSH_CONNECT_TIMEOUT="${SSH_CONNECT_TIMEOUT:-10}"
RSYNC_TIMEOUT="${RSYNC_TIMEOUT:-90}"
RSYNC_RETRIES="${RSYNC_RETRIES:-3}"
REMOTE_MIN_FREE_KB="${REMOTE_MIN_FREE_KB:-262144}"
SSH_TARGET="${REMOTE_USER:+${REMOTE_USER}@}${REMOTE_HOST}"
DEPLOY=0
ALLOW_INTENDED_DATA_CHANGES=0
REFRESH_STANDARDS=0

usage() {
  echo "Usage: $(basename "$0") [--deploy] [--refresh-standards] [--allow-intended-data-changes] [remote-dir]"
  echo "  --deploy  Perform an offline, backed-up deployment. All pending migrations run automatically."
  echo "  --allow-intended-data-changes  Skip protected row-count comparisons for reviewed data migrations. Requires --deploy."
  echo "  --refresh-standards  Install the staged standards reference offline. Requires --deploy."
  echo "Environment: REMOTE_HOST REMOTE_USER REMOTE_DIR SERVICE_NAME LOCAL_HEALTH_URL PUBLIC_HEALTH_URL"
  echo "             SSH_CONNECT_TIMEOUT RSYNC_TIMEOUT RSYNC_RETRIES REMOTE_MIN_FREE_KB"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --deploy)
      DEPLOY=1
      shift
      ;;
    --allow-intended-data-changes)
      ALLOW_INTENDED_DATA_CHANGES=1
      shift
      ;;
    --refresh-standards)
      REFRESH_STANDARDS=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --*)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
    *)
      REMOTE_DIR="$1"
      shift
      ;;
  esac
done

if [[ $DEPLOY -ne 1 && ( $ALLOW_INTENDED_DATA_CHANGES -eq 1 || $REFRESH_STANDARDS -eq 1 ) ]]; then
  echo "--allow-intended-data-changes and --refresh-standards require --deploy." >&2
  exit 2
fi

if [[ -z "$REMOTE_HOST" || -z "$PUBLIC_HEALTH_URL" ]]; then
  echo "Set REMOTE_HOST and PUBLIC_HEALTH_URL in your deployment environment." >&2
  exit 2
fi

if [[ $ALLOW_INTENDED_DATA_CHANGES -eq 1 ]]; then
  echo "WARNING: deployment will skip protected table row-count comparisons for this reviewed migration." >&2
fi

for value_name in SSH_CONNECT_TIMEOUT RSYNC_TIMEOUT RSYNC_RETRIES REMOTE_MIN_FREE_KB; do
  value="${!value_name}"
  if [[ ! "$value" =~ ^[1-9][0-9]*$ ]]; then
    echo "$value_name must be a positive integer." >&2
    exit 2
  fi
done

for required_command in git rsync ssh; do
  if ! command -v "$required_command" >/dev/null 2>&1; then
    echo "$required_command is required for deployment." >&2
    exit 1
  fi
done

if [[ -z "$REMOTE_DIR" || "$REMOTE_DIR" == "/" ]]; then
  echo "REMOTE_DIR must identify a project directory, not the filesystem root." >&2
  exit 2
fi

ssh_args=(
  ssh
  -o BatchMode=yes
  -o "ConnectTimeout=$SSH_CONNECT_TIMEOUT"
  -o ServerAliveInterval=15
  -o ServerAliveCountMax=3
)
rsync_remote_shell="ssh -o BatchMode=yes -o ConnectTimeout=$SSH_CONNECT_TIMEOUT -o ServerAliveInterval=15 -o ServerAliveCountMax=3"

run_rsync() {
  local attempt status
  for ((attempt = 1; attempt <= RSYNC_RETRIES; attempt += 1)); do
    if rsync "$@"; then
      return 0
    else
      status=$?
    fi
    if (( attempt < RSYNC_RETRIES )); then
      echo "rsync failed with status $status; retrying ($((attempt + 1))/$RSYNC_RETRIES)..." >&2
    fi
  done
  echo "rsync failed after $RSYNC_RETRIES attempts." >&2
  return "$status"
}

commit_id="$(git -C "$ROOT_DIR" rev-parse --short HEAD)"
if [[ $DEPLOY -eq 1 ]]; then
  release_id="${commit_id}-$(date -u +%Y%m%dT%H%M%SZ)-$$"
else
  release_id="${commit_id}-preview"
fi
stage_dir="${REMOTE_DIR}.staging-${release_id}"
rsync_args=(
  -az
  --delete-delay
  --partial-dir=.rsync-partial
  --timeout="$RSYNC_TIMEOUT"
  --human-readable
  --info=stats2
  --rsh="$rsync_remote_shell"
  --exclude=.git/
  --exclude=.venv/
  --exclude=.env*
  --exclude=mylogin.txt*
  --exclude=apppassword.txt*
  --exclude=/.private/
  --exclude=/archives/
  --exclude=/docs/hosting.local.md
  --exclude=/docs/*.xlsx
  --exclude=/resources/*.xlsx
  --exclude=/resources/*.hy3
  --exclude=/resources/*.mdb
  --exclude=/resources/*.zip
  --exclude=/resources/*.accdb
  --exclude=.claude/
  --exclude=.gh-cli/
  --exclude=.python-version
  --exclude=__pycache__/
  --exclude=.pytest_cache/
  --exclude=.mypy_cache/
  --exclude=.ruff_cache/
  --exclude=.cache/
  --exclude=.rsync-partial/
  --exclude=.coverage
  --exclude=htmlcov/
  --exclude=.tox/
  --exclude=dist/
  --exclude=build/
  --exclude=/results/
  --include=/resources/standards.sqlite
  --exclude=*.sqlite
  --exclude=*.sqlite-*
  --exclude=/tests/
  --exclude=*.pyc
  --exclude=*.pyo
  --exclude=*.swp
  --exclude=*~
)

"${ssh_args[@]}" "$SSH_TARGET" bash -s -- "$REMOTE_DIR" "$stage_dir" "$DEPLOY" "$REMOTE_MIN_FREE_KB" <<'REMOTE_PREPARE'
set -euo pipefail
project_dir="$1"
stage_dir="$2"
deploy="$3"
minimum_free_kb="$4"
if [[ "$project_dir" == "~/"* ]]; then
  project_dir="$HOME/${project_dir:2}"
fi
if [[ "$stage_dir" == "~/"* ]]; then
  stage_dir="$HOME/${stage_dir:2}"
fi
if [[ -z "$project_dir" || "$project_dir" == "/" || "$stage_dir" != *".staging-"* ]]; then
  echo "Unsafe remote project or staging path." >&2
  exit 1
fi
for required_command in bash rsync python3; do
  command -v "$required_command" >/dev/null || { echo "$required_command was not found on the remote host." >&2; exit 1; }
done
if [[ "$deploy" == "1" ]]; then
  for required_command in curl flock systemctl; do
    command -v "$required_command" >/dev/null || { echo "$required_command was not found on the remote host." >&2; exit 1; }
  done
  [[ -d "$project_dir" ]] || { echo "Remote project directory does not exist: $project_dir" >&2; exit 1; }
  [[ -f "$project_dir/results/swimresults.sqlite" ]] || { echo "Remote database does not exist: $project_dir/results/swimresults.sqlite" >&2; exit 1; }
fi
mkdir -p "$stage_dir"
available_kb="$(df -Pk "$stage_dir" | awk 'NR == 2 {print $4}')"
if [[ ! "$available_kb" =~ ^[0-9]+$ ]] || (( available_kb < minimum_free_kb )); then
  echo "Remote staging filesystem has ${available_kb:-unknown} KB free; ${minimum_free_kb} KB is required." >&2
  exit 1
fi
REMOTE_PREPARE

echo "Staging ${release_id} on ${SSH_TARGET}:${stage_dir}"
run_rsync "${rsync_args[@]}" "$ROOT_DIR/" "$SSH_TARGET:$stage_dir/"

if [[ $DEPLOY -eq 0 ]]; then
  echo "Staging complete. Re-run with --deploy to promote it."
  exit 0
fi

"${ssh_args[@]}" "$SSH_TARGET" bash -s -- \
  "$REMOTE_DIR" "$stage_dir" "$SERVICE_NAME" "$LOCAL_HEALTH_URL" "$PUBLIC_HEALTH_URL" \
  "$ALLOW_INTENDED_DATA_CHANGES" "$REFRESH_STANDARDS" <<'REMOTE_DEPLOY'
set -euo pipefail

project_dir="$1"
stage_dir="$2"
service_name="$3"
local_health_url="$4"
public_health_url="$5"
allow_intended_data_changes="$6"
refresh_standards="$7"
if [[ "$project_dir" == "~/"* ]]; then project_dir="$HOME/${project_dir:2}"; fi
if [[ "$stage_dir" == "~/"* ]]; then stage_dir="$HOME/${stage_dir:2}"; fi
if [[ -z "$project_dir" || "$project_dir" == "/" || "$stage_dir" != *".staging-"* || "$stage_dir" == "$project_dir" ]]; then
  echo "Unsafe remote project or staging path." >&2
  exit 1
fi
if [[ ( "$allow_intended_data_changes" != "0" && "$allow_intended_data_changes" != "1" ) || ( "$refresh_standards" != "0" && "$refresh_standards" != "1" ) ]]; then
  echo "Invalid intended data change override." >&2
  exit 1
fi
if [[ "$allow_intended_data_changes" == "1" ]]; then
  echo "Protected table row-count comparisons are skipped for this deployment." >&2
fi

lock_dir="${XDG_RUNTIME_DIR:-/tmp}"
lock_path="$lock_dir/${USER:-swimresults}-${service_name}.deploy.lock"
exec 9>"$lock_path"
if ! flock -n 9; then
  echo "Another ${service_name} deployment is already running." >&2
  exit 1
fi

uv_bin="$(command -v uv || true)"
if [[ -z "$uv_bin" && -x "$HOME/.local/bin/uv" ]]; then uv_bin="$HOME/.local/bin/uv"; fi
if [[ -z "$uv_bin" ]]; then
  echo "uv was not found on the deployment host." >&2
  exit 1
fi

cd "$stage_dir"
"$uv_bin" sync --frozen --no-dev --reinstall-package swimresults
"$stage_dir/.venv/bin/serve-swimresults-web" --help >/dev/null
"$stage_dir/.venv/bin/swimresults-migrate" --help >/dev/null

timestamp="$(date -u +%Y%m%dT%H%M%SZ)-$$"
backup_dir="$HOME/backups/swimresults/$timestamp"
unit_path="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/${service_name}.service"
worker_unit_path="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/${service_name}-imports.service"
database_path="$project_dir/results/swimresults.sqlite"
mkdir -p "$backup_dir/code" "$backup_dir/legacy"

rollback_active=0
stop_worker_if_active() {
  if systemctl --user is-active --quiet "${service_name}-imports.service" 2>/dev/null; then
    systemctl --user stop "${service_name}-imports.service"
  fi
}
disable_worker_if_present() {
  if [[ -f "$worker_unit_path" ]] \
    || systemctl --user is-active --quiet "${service_name}-imports.service" 2>/dev/null \
    || systemctl --user is-enabled --quiet "${service_name}-imports.service" 2>/dev/null; then
    systemctl --user disable --now "${service_name}-imports.service" >/dev/null 2>&1 || true
  fi
}
rollback() {
  status=$?
  trap - ERR
  if [[ $rollback_active -eq 1 ]]; then
    echo "Deployment failed; restoring $backup_dir" >&2
    stop_worker_if_active
    systemctl --user stop "${service_name}.service" || true
    rsync -a --delete \
      --exclude=/.venv/ --exclude=.env* --exclude=mylogin.txt* --exclude=apppassword.txt* \
      --exclude=/.private/ --exclude=/archives/ --exclude=/docs/hosting.local.md \
      --exclude=/docs/*.xlsx --exclude=/resources/*.xlsx --exclude=/resources/*.hy3 \
      --exclude=/resources/*.mdb --exclude=/resources/*.zip --exclude=/resources/*.accdb --exclude=/results/ \
      "$backup_dir/code/" "$project_dir/"
    if [[ -f "$backup_dir/swimresults.sqlite" ]]; then
      python3 - "$backup_dir/swimresults.sqlite" "$database_path" <<'PY'
import os
import sqlite3
import sys
source = sqlite3.connect(sys.argv[1])
temporary_path = sys.argv[2] + ".rollback"
for suffix in ("", "-wal", "-shm"):
    try:
        os.remove(temporary_path + suffix)
    except FileNotFoundError:
        pass
target = sqlite3.connect(temporary_path)
with target:
    source.backup(target)
source.close()
target.close()
for suffix in ("-wal", "-shm"):
    try:
        os.remove(sys.argv[2] + suffix)
    except FileNotFoundError:
        pass
os.replace(temporary_path, sys.argv[2])
PY
    fi
    if [[ -f "$backup_dir/${service_name}.service" ]]; then
      cp "$backup_dir/${service_name}.service" "$unit_path"
    fi
    for old_db in fmc_swimcloud.sqlite hy3_swimmers.sqlite; do
      if [[ -f "$backup_dir/legacy/$old_db" ]]; then
        mv "$backup_dir/legacy/$old_db" "$project_dir/results/$old_db"
      fi
    done
    cd "$project_dir"
    "$uv_bin" sync --frozen --no-dev --reinstall-package swimresults || true
    if [[ -f "$backup_dir/${service_name}-imports.service" ]]; then
      cp "$backup_dir/${service_name}-imports.service" "$worker_unit_path"
    else
      disable_worker_if_present
      rm -f "$worker_unit_path"
    fi
    systemctl --user daemon-reload || true
    systemctl --user start "${service_name}.service" || true
    if [[ -f "$worker_unit_path" ]]; then systemctl --user start "${service_name}-imports.service" || true; fi
  fi
  exit "$status"
}
trap rollback ERR

stop_worker_if_active
systemctl --user stop "${service_name}.service"
rsync -a \
  --exclude=/.venv/ --exclude=.env* --exclude=mylogin.txt* --exclude=apppassword.txt* \
      --exclude=/.private/ --exclude=/archives/ --exclude=/docs/hosting.local.md \
      --exclude=/docs/*.xlsx --exclude=/resources/*.xlsx --exclude=/resources/*.hy3 \
      --exclude=/resources/*.mdb --exclude=/resources/*.zip --exclude=/resources/*.accdb --exclude=/results/ \
  "$project_dir/" "$backup_dir/code/"
if [[ -f "$unit_path" ]]; then cp "$unit_path" "$backup_dir/${service_name}.service"; fi
if [[ -f "$worker_unit_path" ]]; then cp "$worker_unit_path" "$backup_dir/${service_name}-imports.service"; fi
python3 - "$database_path" "$backup_dir/swimresults.sqlite" <<'PY'
import sqlite3
import sys
source = sqlite3.connect(sys.argv[1])
target = sqlite3.connect(sys.argv[2])
with target:
    source.backup(target)
source.close()
target.close()
PY
rollback_active=1

python3 - "$database_path" "$backup_dir/counts-before.txt" <<'PY'
import sqlite3
import sys
connection = sqlite3.connect(sys.argv[1])
tables = [row[0] for row in connection.execute(
    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT IN ('schema_version','roster_data_migration_markers') ORDER BY name"
)]
with open(sys.argv[2], "w", encoding="utf-8") as output:
    for table in tables:
        count = connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        output.write(f"{table}\t{count}\n")
connection.close()
PY

echo "Applying every pending database migration before promotion."
migration_args=(--db "$database_path")
if [[ "$refresh_standards" == "1" ]]; then
  migration_args+=(--standards "$stage_dir/resources/standards.sqlite")
fi
"$stage_dir/.venv/bin/swimresults-migrate" "${migration_args[@]}"
python3 - "$database_path" "$backup_dir/counts-after.txt" "$stage_dir/migrations/results" "$backup_dir/counts-before.txt" "$allow_intended_data_changes" "$refresh_standards" "$stage_dir/resources/standards.sqlite" <<'PY'
import sqlite3
import sys
import re
from pathlib import Path

connection = sqlite3.connect(sys.argv[1])
allow_intended_data_changes = sys.argv[5] == "1"
refresh_standards = sys.argv[6] == "1"
if refresh_standards:
    connection.execute("ATTACH DATABASE ? AS reference", (sys.argv[7],))
    columns = "family,source,source_url,source_season,age_group,gender,event,course,standard,meet_level,section,time,seconds,applies_from_season,applies_through_season"
    for left, right in (("main", "reference"), ("reference", "main")):
        if connection.execute(f"SELECT {columns} FROM {left}.time_standards EXCEPT SELECT {columns} FROM {right}.time_standards").fetchone():
            raise SystemExit("installed standards differ from the staged reference")
    if connection.execute("SELECT COUNT(*) FROM main.time_standards").fetchone() != connection.execute("SELECT COUNT(*) FROM reference.time_standards").fetchone():
        raise SystemExit("installed standards count differs from the staged reference")
version = connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
migration_dir = Path(sys.argv[3])
pattern = re.compile(r"^\d+\.\d+\.\d+\+(\d{3})_.*\.sql$")
versions = [int(match.group(1)) for path in migration_dir.glob("*.sql") if (match := pattern.match(path.name))]
expected_version = max(versions) if versions else None
if expected_version is None or version != expected_version:
    raise SystemExit(f"unexpected schema version: {version}; expected {expected_version}")
before_counts = {}
with open(sys.argv[4], encoding="utf-8") as source:
    for line in source:
        table, count = line.rstrip("\n").split("\t", 1)
        before_counts[table] = int(count)
with open(sys.argv[2], "w", encoding="utf-8") as output:
    for table, before_count in before_counts.items():
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?", (table,)
        ).fetchone()
        if allow_intended_data_changes:
            if exists is None:
                output.write(f"{table}\tremoved (was {before_count})\n")
                continue
            count = connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            output.write(f"{table}\t{count} (was {before_count})\n")
            continue
        roster_table = table.endswith(("__team_rosters", "__team_roster_members"))
        if exists is None:
            inventory = connection.execute("SELECT original_rows,destination FROM migration_inventory WHERE table_name=?", (table,)).fetchone()
            if inventory is None:
                # Schema 1.10.0 retires this empty obsolete relation; populated removals remain fatal.
                if table == "meet_events" and before_count == 0:
                    output.write(f"{table}\t0\n")
                    continue
                raise SystemExit(f"migration removed protected table without reconciliation: {table}")
            inventory_count = int(inventory[0])
            # Roster migrations may add members from existing results/evidence; losses remain fatal.
            if (roster_table and inventory_count < before_count) or (not roster_table and inventory_count != before_count):
                if roster_table:
                    raise SystemExit(f"migration removed roster data from {table}: {before_count} -> {inventory_count}")
                raise SystemExit(f"migration removed protected table without reconciliation: {table}")
            output.write(f"{table}\t{inventory_count}\n")
            continue
        count = connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        if roster_table:
            if count < before_count:
                official_reconciliation = False
                if table == "club_fmc__team_roster_members" and before_count - count in {4, 8}:
                    marker = connection.execute(
                        """
                        SELECT status
                        FROM roster_data_migration_markers
                        WHERE marker_name = 'official-fmc-2025-2026-long-roster-v4'
                        """
                    ).fetchone()
                    long_count = connection.execute(
                        """
                        SELECT COUNT(*)
                        FROM club_fmc__team_roster_members member
                        JOIN club_fmc__team_rosters roster
                          ON roster.team_roster_id = member.team_roster_id
                        WHERE roster.roster_kind = 'seasonal'
                          AND roster.season_id = 29
                          AND roster.course_type = 'long'
                        """
                    ).fetchone()[0]
                    current_counts = [
                        int(row[0])
                        for row in connection.execute(
                            """
                            SELECT COUNT(member.swimmer_id)
                            FROM club_fmc__team_rosters roster
                            LEFT JOIN club_fmc__team_roster_members member
                              ON member.team_roster_id = roster.team_roster_id
                            WHERE roster.roster_kind = 'seasonal'
                              AND roster.season_id = 30
                              AND roster.course_type = 'short'
                            GROUP BY roster.team_roster_id
                            """
                        ).fetchall()
                    ]
                    expected_removed = 4 * (1 + len(current_counts))
                    official_reconciliation = (
                        before_count - count == expected_removed
                        and
                        marker == ("applied",)
                        and long_count == 276
                        and all(current_count == 276 for current_count in current_counts)
                    )
                if not official_reconciliation:
                    raise SystemExit(f"migration removed roster data from {table}: {before_count} -> {count}")
        elif count != before_count and not (refresh_standards and table == "time_standards"):
            raise SystemExit(f"migration changed protected row count for {table}: {before_count} -> {count}")
        output.write(f"{table}\t{count}\n")
if connection.execute('PRAGMA foreign_key_check').fetchone():
    raise SystemExit('migration has broken foreign keys')
connection.close()
PY

for old_db in fmc_swimcloud.sqlite hy3_swimmers.sqlite; do
  if [[ -f "$project_dir/results/$old_db" ]]; then
    mv "$project_dir/results/$old_db" "$backup_dir/legacy/$old_db"
  fi
done

rsync -a --delete \
  --exclude=/.venv/ --exclude=.env* --exclude=mylogin.txt* --exclude=apppassword.txt* \
      --exclude=/.private/ --exclude=/archives/ --exclude=/docs/hosting.local.md \
      --exclude=/docs/*.xlsx --exclude=/resources/*.xlsx --exclude=/resources/*.hy3 \
      --exclude=/resources/*.mdb --exclude=/resources/*.zip --exclude=/resources/*.accdb \
  --exclude=/results/ \
  --include=/resources/standards.sqlite --exclude=*.sqlite --exclude=*.sqlite-* \
  "$stage_dir/" "$project_dir/"
cd "$project_dir"
"$uv_bin" sync --frozen --no-dev --reinstall-package swimresults
scripts/install_systemd_service.sh \
  --project-dir "$project_dir" --host 127.0.0.1 --port 5000 \
  --trust-proxy-headers --no-start --no-status
systemctl --user reset-failed "${service_name}.service" || true
systemctl --user start "${service_name}.service"

for _attempt in {1..30}; do
  if curl -fsS "$local_health_url" >/dev/null; then break; fi
  sleep 1
done
curl -fsS "$local_health_url"
curl -fsS "$public_health_url"
public_host="$(python3 -c 'from urllib.parse import urlsplit; import sys; print(urlsplit(sys.argv[1]).hostname or "")' "$public_health_url")"
for smoke_path in / /club/fmc/login /club/rise/login; do
  curl -fsS -H "Host: $public_host" -H 'CF-Connecting-IP: 127.0.0.1' \
    "http://127.0.0.1:5000$smoke_path" >/dev/null
done

"$project_dir/.venv/bin/python" - "$project_dir" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "src"))
from swimresults.runtime.factory import create_app
from swimresults.access.admin_login import admin_login_file_emails
app = create_app(Path(sys.argv[1]) / "results/swimresults.sqlite", Path(sys.argv[1]) / "resources/standards.sqlite")
app.config["TESTING"] = True
client = app.test_client()
owner_emails = admin_login_file_emails()
if not owner_emails:
    raise SystemExit("authenticated smoke failed: no bootstrap owner configured")
with client.session_transaction() as session:
    session["auth_role"] = "admin"
    session["admin_email"] = owner_emails[0]
    session["admin_account_role"] = "owner"
    session["admin_auth_source"] = "file"
response = client.get("/admin/")
if response.status_code != 200:
    raise SystemExit(f"authenticated smoke failed: {response.status_code}")
PY

systemctl --user --no-pager --full status "${service_name}.service"
journalctl --user -u "${service_name}.service" -n 40 --no-pager
rollback_active=0
trap - ERR
rm -rf "$stage_dir"
echo "Deployment complete. Backup: $backup_dir"
REMOTE_DEPLOY
