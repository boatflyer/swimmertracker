#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

REMOTE_HOST="${REMOTE_HOST:-deploy-host}"
REMOTE_USER="${REMOTE_USER:-}"
REMOTE_DIR="${REMOTE_DIR:-~/projects/swimresults}"
SSH_TARGET="${REMOTE_USER:+${REMOTE_USER}@}${REMOTE_HOST}"

RSYNC_DELETE=0
DEPLOY=0
SERVICE_NAME="${SERVICE_NAME:-swimresults-web}"
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:5000/health}"
POSITIONAL=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --delete)
      RSYNC_DELETE=1
      shift
      ;;
    --deploy)
      DEPLOY=1
      shift
      ;;
    -h|--help)
      echo "Usage: $(basename "$0") [--delete] [--deploy] [remote-dir]"
      echo "  --deploy  Sync the locked environment, restart the service, and verify /health."
      echo "Environment overrides: REMOTE_HOST, REMOTE_USER, REMOTE_DIR, SERVICE_NAME, HEALTH_URL"
      exit 0
      ;;
    --*)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
    *)
      POSITIONAL+=("$1")
      shift
      ;;
  esac
done

if [[ ${#POSITIONAL[@]} -gt 1 ]]; then
  echo "Usage: $(basename "$0") [--delete] [--deploy] [remote-dir]" >&2
  exit 2
fi
if [[ ${#POSITIONAL[@]} -eq 1 ]]; then
  REMOTE_DIR="${POSITIONAL[0]}"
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
  # Do not sync local databases to remote.
  --exclude=results/*.sqlite
  --exclude=results/*.sqlite-*
  --exclude=results/hy3_uploads/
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

echo "Syncing ${ROOT_DIR}/ to ${SSH_TARGET}:${REMOTE_DIR}"
ssh "$SSH_TARGET" bash -s -- "$REMOTE_DIR" <<'REMOTE_MKDIR'
set -euo pipefail
remote_dir="$1"
if [[ "$remote_dir" == "~/"* ]]; then
  remote_dir="$HOME/${remote_dir:2}"
fi
mkdir -p "$remote_dir"
REMOTE_MKDIR
rsync "${RSYNC_ARGS[@]}" "${ROOT_DIR}/" "${SSH_TARGET}:${REMOTE_DIR}/"

if [[ $DEPLOY -eq 0 ]]; then
  echo "Code sync complete. Run with --deploy to synchronize dependencies and restart the service."
  exit 0
fi

ssh "$SSH_TARGET" bash -s -- "$REMOTE_DIR" "$SERVICE_NAME" "$HEALTH_URL" <<'REMOTE_SCRIPT'
set -euo pipefail

project_dir="$1"
service_name="$2"
health_url="$3"
if [[ "$project_dir" == "~/"* ]]; then
  project_dir="$HOME/${project_dir:2}"
fi

uv_bin="$(command -v uv || true)"
if [[ -z "$uv_bin" && -x "$HOME/.local/bin/uv" ]]; then
  uv_bin="$HOME/.local/bin/uv"
fi
if [[ -z "$uv_bin" ]]; then
  echo "uv was not found on the remote host." >&2
  exit 1
fi

cd "$project_dir"
"$uv_bin" sync --frozen --reinstall-package swimresults
systemctl --user reset-failed "${service_name}.service" || true
systemctl --user restart "${service_name}.service"

healthy=0
for _attempt in {1..30}; do
  if curl -fsS "$health_url" >/dev/null; then
    healthy=1
    break
  fi
  sleep 1
done

if [[ $healthy -ne 1 ]]; then
  systemctl --user --no-pager --full status "${service_name}.service" || true
  journalctl --user -u "${service_name}.service" -n 80 --no-pager || true
  exit 1
fi

curl -fsS "$health_url"
echo
systemctl --user --no-pager --full status "${service_name}.service"
REMOTE_SCRIPT

echo "Deploy complete."
