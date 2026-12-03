#!/usr/bin/env bash
# Service launcher for OpenAIVideoFactory Local Editor UI (start | stop | restart | status | logs).
# Confines PID files, logs, caches, models, and tools inside the project directory.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${FACTORY_UI_PORT:-8740}"
OUTPUT_DIR="${FACTORY_OUTPUT_DIR:-}"
OPEN_BROWSER=0
FOLLOW_LOGS=0

RUN_DIR="$ROOT/.cache/run"
LOG_DIR="$ROOT/.cache/logs"
PID_FILE="$RUN_DIR/factory-ui.pid"
LOG_FILE="$LOG_DIR/factory-ui.log"

usage() {
  cat <<'EOF'
Usage: ./factory-ui.sh <command> [options]

Commands:
  start      Start OpenAIVideoFactory local editor UI in the background
  stop       Gracefully stop OpenAIVideoFactory local editor UI
  restart    Restart OpenAIVideoFactory local editor UI (stop then start)
  status     Show running status, PID, URL, and log path
  logs       Print recent logs (pass -f / --follow to stream)

Options:
  -p, --port <port>      Bind port (default: 8740 or $FACTORY_UI_PORT)
  --output-dir <dir>     Override output directory (default: ./output/hex2077)
  --open                 Automatically open the Web UI in default browser after start
  -f, --follow           Stream logs continuously (for `logs` command)
  -h, --help             Show this help message
EOF
}

if [[ $# -lt 1 ]]; then
  usage
  exit 1
fi

CMD="$1"
shift

case "$CMD" in
  -h|--help|help)
    usage
    exit 0
    ;;
  start|stop|restart|status|logs)
    ;;
  *)
    echo "Unknown command: $CMD" >&2
    usage >&2
    exit 2
    ;;
esac

while [[ $# -gt 0 ]]; do
  case "$1" in
    -p|--port)
      PORT="${2:?Missing value for --port}"
      shift 2
      ;;
    --output-dir)
      OUTPUT_DIR="${2:?Missing value for --output-dir}"
      shift 2
      ;;
    --open)
      OPEN_BROWSER=1
      shift
      ;;
    -f|--follow)
      FOLLOW_LOGS=1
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

URL="http://127.0.0.1:${PORT}"

is_pid_running() {
  local pid="$1"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

is_factory_pid() {
  local pid="$1"
  local cmdline
  cmdline="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  [[ "$cmdline" == *"factory.py"* ]]
}

read_pid_file() {
  if [[ -f "$PID_FILE" ]]; then
    tr -d '[:space:]' < "$PID_FILE"
  fi
}

find_port_factory_pids() {
  if ! command -v lsof >/dev/null 2>&1; then
    return 0
  fi
  local pids
  pids="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null || true)"
  for pid in $pids; do
    if is_factory_pid "$pid"; then
      echo "$pid"
    fi
  done
}

find_running_pid() {
  local pid
  pid="$(read_pid_file || true)"
  if [[ -n "$pid" ]] && is_pid_running "$pid" && is_factory_pid "$pid"; then
    echo "$pid"
    return 0
  fi
  local port_pids
  port_pids="$(find_port_factory_pids || true)"
  if [[ -n "$port_pids" ]]; then
    echo "$port_pids" | head -n 1
    return 0
  fi
  return 1
}

check_health() {
  curl -fsS --max-time 2 "${URL}/api/library" >/dev/null 2>&1
}

LAUNCHED_PID=""

launch_ui() {
  local extra_args=(ui --port "$PORT")
  if [[ -n "$OUTPUT_DIR" ]]; then
    extra_args+=(--output-dir "$OUTPUT_DIR")
  fi
  nohup "$ROOT/factory" "${extra_args[@]}" >>"$LOG_FILE" 2>&1 < /dev/null &
  LAUNCHED_PID="$!"
}

do_start() {
  mkdir -p "$RUN_DIR" "$LOG_DIR"

  local existing_pid
  if existing_pid="$(find_running_pid)"; then
    echo "OpenAIVideoFactory UI is already running (PID: $existing_pid) at $URL"
    if [[ "$OPEN_BROWSER" -eq 1 ]] && command -v open >/dev/null 2>&1; then
      open "$URL"
    fi
    return 0
  fi

  if command -v lsof >/dev/null 2>&1; then
    local busy_pid
    busy_pid="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -n 1 || true)"
    if [[ -n "$busy_pid" ]]; then
      echo "Error: Port $PORT is already in use by another process (PID: $busy_pid)." >&2
      ps -p "$busy_pid" -o pid=,command= >&2 || true
      echo "Use --port <other_port> or stop that process first." >&2
      return 1
    fi
  fi

  rm -f "$PID_FILE"
  if [[ -f "$LOG_FILE" ]]; then
    local log_size
    log_size=$(stat -f%z "$LOG_FILE" 2>/dev/null || echo 0)
    if [[ "$log_size" -ge 10485760 ]]; then
      rm -f "${LOG_FILE}.2"
      [[ -f "${LOG_FILE}.1" ]] && mv "${LOG_FILE}.1" "${LOG_FILE}.2"
      mv "$LOG_FILE" "${LOG_FILE}.1"
    fi
  fi
  printf "\n=== [%s] Starting OpenAIVideoFactory UI on %s ===\n" "$(date '+%Y-%m-%d %H:%M:%S')" "$URL" >>"$LOG_FILE"

  launch_ui
  local pid="$LAUNCHED_PID"
  echo "$pid" >"$PID_FILE"

  local waited=0
  local max_wait=40 # 40 * 0.25s = 10s
  while [[ $waited -lt $max_wait ]]; do
    if ! is_pid_running "$pid"; then
      echo "Error: OpenAIVideoFactory UI failed to start. Recent logs:" >&2
      tail -n 30 "$LOG_FILE" >&2 || true
      rm -f "$PID_FILE"
      return 1
    fi
    if check_health; then
      echo "OpenAIVideoFactory UI started (PID: $pid)"
      echo "  URL:  $URL"
      echo "  Logs: $LOG_FILE"
      if [[ "$OPEN_BROWSER" -eq 1 ]] && command -v open >/dev/null 2>&1; then
        open "$URL"
      fi
      return 0
    fi
    sleep 0.25
    waited=$((waited + 1))
  done

  echo "Warning: Process (PID: $pid) started, but health check timed out on $URL." >&2
  echo "Inspect logs with: ./factory-ui.sh logs" >&2
  return 1
}

do_stop() {
  local targets=()
  local pid_from_file
  pid_from_file="$(read_pid_file || true)"
  if [[ -n "$pid_from_file" ]] && is_pid_running "$pid_from_file" && is_factory_pid "$pid_from_file"; then
    targets+=("$pid_from_file")
  fi

  local port_pid
  while IFS= read -r port_pid; do
    [[ -z "$port_pid" ]] && continue
    local already=0
    for existing in "${targets[@]:-}"; do
      [[ "$existing" == "$port_pid" ]] && already=1
    done
    [[ "$already" -eq 0 ]] && targets+=("$port_pid")
  done < <(find_port_factory_pids)

  if [[ ${#targets[@]} -eq 0 ]]; then
    rm -f "$PID_FILE"
    echo "OpenAIVideoFactory UI is not running."
    return 0
  fi

  for pid in "${targets[@]}"; do
    echo "Stopping OpenAIVideoFactory UI (PID: $pid)..."
    kill -TERM "$pid" 2>/dev/null || true
  done

  local waited=0
  local max_wait=25
  while [[ $waited -lt $max_wait ]]; do
    local still_alive=0
    for pid in "${targets[@]}"; do
      if is_pid_running "$pid"; then
        still_alive=1
        break
      fi
    done
    [[ "$still_alive" -eq 0 ]] && break
    sleep 0.2
    waited=$((waited + 1))
  done

  for pid in "${targets[@]}"; do
    if is_pid_running "$pid"; then
      echo "Force killing unresponsive process (PID: $pid)..."
      kill -KILL "$pid" 2>/dev/null || true
    fi
  done

  rm -f "$PID_FILE"
  echo "OpenAIVideoFactory UI stopped."
}

do_status() {
  local pid
  if pid="$(find_running_pid)"; then
    local health="starting/unhealthy"
    if check_health; then
      health="healthy"
    fi
    echo "OpenAIVideoFactory UI: RUNNING ($health)"
    echo "  PID:  $pid"
    echo "  URL:  $URL"
    echo "  Logs: $LOG_FILE"
    return 0
  fi
  echo "OpenAIVideoFactory UI: STOPPED"
  return 1
}

do_logs() {
  if [[ ! -f "$LOG_FILE" ]]; then
    echo "No log file yet at $LOG_FILE"
    return 0
  fi
  if [[ "$FOLLOW_LOGS" -eq 1 ]]; then
    tail -n 60 -f "$LOG_FILE"
  else
    tail -n 80 "$LOG_FILE"
  fi
}

case "$CMD" in
  start)
    do_start
    ;;
  stop)
    do_stop
    ;;
  restart)
    do_stop
    do_start
    ;;
  status)
    do_status
    ;;
  logs)
    do_logs
    ;;
esac
