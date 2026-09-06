#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR_DEFAULT="$(cd "${SCRIPT_DIR}/.." && pwd)"

SERVICE_NAME="${SERVICE_NAME:-swimresults-web}"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-5000}"
PROJECT_DIR="${PROJECT_DIR_DEFAULT}"
PROJECT_DIR_EXPLICIT=0
ENABLE_NOW=1
START_NOW=1
SHOW_STATUS=1
TRUST_PROXY_HEADERS=0

is_project_root() {
  local dir="$1"
  [[ -d "$dir" && -f "$dir/app/factory.py" && -f "$dir/pyproject.toml" ]]
}

usage() {
  cat <<'USAGE'
Install a user-level systemd service for Swimresults.

Usage:
  scripts/install_systemd_service.sh [options]

Options:
  --service-name NAME   Service unit name without .service (default: swimresults-web)
  --project-dir PATH    Project root path (default: repo root)
  --host HOST           Bind host (default: 127.0.0.1)
  --port PORT           Bind port (default: 5000)
  --trust-proxy-headers Trust X-Forwarded-For from a private reverse proxy
  --no-enable           Do not enable service at boot/login
  --no-start            Do not start/restart service now
  --no-status           Do not print service status after install
  -h, --help            Show this help message

Environment overrides:
  SERVICE_NAME HOST PORT UV_BIN

Notes:
  - This installs a user service in ~/.config/systemd/user.
  - If uv is not in PATH for non-interactive sessions, this script auto-falls back to ~/.local/bin/uv.
  - Optional runtime secrets can be placed in ~/.config/swimresults.env (EnvironmentFile).
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --service-name)
      SERVICE_NAME="$2"
      shift 2
      ;;
    --project-dir)
      PROJECT_DIR="$2"
      PROJECT_DIR_EXPLICIT=1
      shift 2
      ;;
    --host)
      HOST="$2"
      shift 2
      ;;
    --port)
      PORT="$2"
      shift 2
      ;;
    --trust-proxy-headers)
      TRUST_PROXY_HEADERS=1
      shift
      ;;
    --no-enable)
      ENABLE_NOW=0
      shift
      ;;
    --no-start)
      START_NOW=0
      shift
      ;;
    --no-status)
      SHOW_STATUS=0
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if ! command -v systemctl >/dev/null 2>&1; then
  echo "systemctl is required but was not found." >&2
  exit 1
fi

if [[ -d "$PROJECT_DIR" ]]; then
  PROJECT_DIR="$(cd "$PROJECT_DIR" && pwd)"
fi

if ! is_project_root "$PROJECT_DIR"; then
  if [[ $PROJECT_DIR_EXPLICIT -eq 1 ]]; then
    echo "Invalid project directory: $PROJECT_DIR" >&2
    echo "Expected files: app/factory.py and pyproject.toml" >&2
    exit 1
  fi

  for candidate in "$PWD" "$HOME/swimresults" "$HOME/projects/swimresults"; do
    if is_project_root "$candidate"; then
      PROJECT_DIR="$(cd "$candidate" && pwd)"
      break
    fi
  done
fi

if ! is_project_root "$PROJECT_DIR"; then
  echo "Could not determine Swimresults project root." >&2
  echo "Run with --project-dir /absolute/path/to/swimresults" >&2
  exit 1
fi

UV_BIN="${UV_BIN:-}"
if [[ -z "$UV_BIN" ]]; then
  UV_BIN="$(command -v uv || true)"
fi
if [[ -z "$UV_BIN" && -x "$HOME/.local/bin/uv" ]]; then
  UV_BIN="$HOME/.local/bin/uv"
fi
if [[ -z "$UV_BIN" ]]; then
  echo "Could not find uv. Install uv or set UV_BIN explicitly." >&2
  exit 1
fi

SERVER_BIN="$PROJECT_DIR/.venv/bin/serve-swimresults-web"
if [[ ! -x "$SERVER_BIN" ]]; then
  echo "Server entrypoint not found at $SERVER_BIN" >&2
  echo "Run 'uv sync' in $PROJECT_DIR before installing the service." >&2
  exit 1
fi

if ! systemctl --user show-environment >/dev/null 2>&1; then
  echo "Could not reach user systemd bus. Start a user session and retry." >&2
  echo "Tip: if this is a headless box, enable lingering: sudo loginctl enable-linger $USER" >&2
  exit 1
fi

UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT_PATH="${UNIT_DIR}/${SERVICE_NAME}.service"
WORKER_UNIT_PATH="${UNIT_DIR}/${SERVICE_NAME}-imports.service"
mkdir -p "$UNIT_DIR"

for sensitive_file in "$PROJECT_DIR/.env" "$PROJECT_DIR/mylogin.txt" "${XDG_CONFIG_HOME:-$HOME/.config}/swimresults.env"; do
  if [[ -f "$sensitive_file" ]]; then
    chmod 600 "$sensitive_file"
  fi
done
if [[ -d "$PROJECT_DIR/results" ]]; then
  find "$PROJECT_DIR/results" -maxdepth 1 -type f \( -name '*.sqlite' -o -name '*.sqlite-*' \) -exec chmod 600 {} +
fi
if [[ -d "$PROJECT_DIR/results/hy3_uploads" ]]; then
  find "$PROJECT_DIR/results/hy3_uploads" -type d -exec chmod 700 {} +
  find "$PROJECT_DIR/results/hy3_uploads" -type f -exec chmod 600 {} +
fi

cat > "$UNIT_PATH" <<EOF
[Unit]
Description=Swimresults Web App
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=60
StartLimitBurst=10

[Service]
Type=notify
NotifyAccess=all
WatchdogSec=30s
WorkingDirectory=$PROJECT_DIR
UMask=0077
Environment=PYTHONUNBUFFERED=1
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
Environment=SWIMRESULTS_TRUST_PROXY_HEADERS=$TRUST_PROXY_HEADERS
EnvironmentFile=-%h/.config/swimresults.env
ExecStart=$SERVER_BIN --host $HOST --port $PORT
Restart=always
RestartSec=3
TimeoutStartSec=60
TimeoutStopSec=30
MemoryMax=768M

[Install]
WantedBy=default.target
EOF

cat > "$WORKER_UNIT_PATH" <<EOF
[Unit]
Description=Swimresults Result Import Worker
After=network-online.target
StartLimitIntervalSec=60
StartLimitBurst=10

[Service]
Type=simple
WorkingDirectory=$PROJECT_DIR
UMask=0077
Environment=PYTHONUNBUFFERED=1
EnvironmentFile=-%h/.config/swimresults.env
ExecStart=$PROJECT_DIR/.venv/bin/swimresults-import-worker --db $PROJECT_DIR/results/swimresults.sqlite
Restart=always
RestartSec=3
TimeoutStopSec=30
MemoryMax=768M

[Install]
WantedBy=default.target
EOF
chmod 600 "$WORKER_UNIT_PATH"
chmod 600 "$UNIT_PATH"

echo "Wrote: $UNIT_PATH"

systemctl --user daemon-reload

if [[ $ENABLE_NOW -eq 1 ]]; then
  systemctl --user enable "${SERVICE_NAME}.service" "${SERVICE_NAME}-imports.service"
fi

if [[ $START_NOW -eq 1 ]]; then
  systemctl --user restart "${SERVICE_NAME}.service" "${SERVICE_NAME}-imports.service"
fi

if [[ $SHOW_STATUS -eq 1 ]]; then
  echo
  systemctl --user --no-pager --full status "${SERVICE_NAME}.service" || true
  echo
  echo "Follow logs with:"
  echo "  journalctl --user -u ${SERVICE_NAME}.service -f"
fi
