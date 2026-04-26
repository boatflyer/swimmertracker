#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

REMOTE_HOST="${REMOTE_HOST:-deploy-host}"
REMOTE_USER="${REMOTE_USER:-}"
REMOTE_DIR="${REMOTE_DIR:-~/projects/swimresults}"
SSH_TARGET="${REMOTE_USER:+${REMOTE_USER}@}${REMOTE_HOST}"

RSYNC_DELETE=0
if [[ "${1:-}" == "--delete" ]]; then
  RSYNC_DELETE=1
  shift
fi

if [[ $# -gt 0 ]]; then
  REMOTE_DIR="$1"
  shift
fi

if [[ $# -gt 0 ]]; then
  echo "Usage: $(basename "$0") [--delete] [remote-dir]" >&2
  echo "Environment overrides: REMOTE_HOST, REMOTE_USER, REMOTE_DIR" >&2
  exit 2
fi

RSYNC_ARGS=(
  -avz
  --progress
  --exclude=.git/
  --exclude=.venv/
  --exclude=.python-version
  --exclude=__pycache__/
  --exclude=.pytest_cache/
  --exclude=.mypy_cache/
  --exclude=.ruff_cache/
  --exclude=.cache/
  --exclude=.idea/
  --exclude=.vscode/
  --exclude=.DS_Store
  --exclude=.coverage
  # Skip the SQLite WAL sidecars — they're transient, only useful with the
  # exact `.sqlite` they describe, and copying them mid-write risks corruption.
  --exclude=results/*.sqlite-*
  --exclude=tests/
  --exclude=htmlcov/
  --exclude=.tox/
  --exclude=dist/
  --exclude=build/
  --exclude=*.pyc
  --exclude=*.pyo
  --exclude=*.swp
  --exclude=*~
)

if [[ $RSYNC_DELETE -eq 1 ]]; then
  RSYNC_ARGS+=(--delete)
fi

# Flush each local SQLite DB's WAL into the main file before rsync so the
# `.sqlite` snapshot we copy is self-consistent. Without this, a copy taken
# mid-write may be missing committed pages still pending in the WAL.
if compgen -G "${ROOT_DIR}/results/*.sqlite" > /dev/null; then
  for db in "${ROOT_DIR}"/results/*.sqlite; do
    if command -v sqlite3 > /dev/null 2>&1; then
      sqlite3 "$db" "PRAGMA wal_checkpoint(TRUNCATE);" > /dev/null || \
        echo "warning: wal_checkpoint failed for $db (continuing)" >&2
    fi
  done
fi

echo "Syncing ${ROOT_DIR}/ to ${SSH_TARGET}:${REMOTE_DIR}"
echo "WARNING: this overwrites the remote DB. Stop the swimresults service first or you'll corrupt it."
ssh "$SSH_TARGET" "mkdir -p \"$REMOTE_DIR\""
rsync "${RSYNC_ARGS[@]}" "${ROOT_DIR}/" "${SSH_TARGET}:${REMOTE_DIR}/"

echo "Done."
