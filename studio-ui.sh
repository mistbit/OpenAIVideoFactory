#!/usr/bin/env bash
# Service launcher for News Video Studio Local Editor UI.
# Supports: start | stop | restart | status | logs | open | doctor
# Confines PID files, logs, caches, models, and tools inside the project directory.
set -euo pipefail

SCRIPT_SOURCE="${BASH_SOURCE[0]}"
while [[ -L "$SCRIPT_SOURCE" ]]; do
  LINK_DIR="$(cd "$(dirname "$SCRIPT_SOURCE")" && pwd)"
  SCRIPT_TARGET="$(readlink "$SCRIPT_SOURCE")"
  if [[ "$SCRIPT_TARGET" == /* ]]; then
    SCRIPT_SOURCE="$SCRIPT_TARGET"
  else
    SCRIPT_SOURCE="$LINK_DIR/$SCRIPT_TARGET"
  fi
done
ROOT="$(cd "$(dirname "$SCRIPT_SOURCE")" && pwd)"

read_dotenv_var() {
  local key="$1"
  [[ -f "$ROOT/.env" ]] || return 0
  local val
  val="$(grep -E "^(export[[:space:]]+)?${key}=" "$ROOT/.env" 2>/dev/null | tail -n 1 | sed -E 's/^(export[[:space:]]+)?[^=]+=//' || true)"
  if [[ "$val" =~ ^\'(.*)\'$ ]]; then
    val="${BASH_REMATCH[1]}"
  elif [[ "$val" =~ ^\"(.*)\"$ ]]; then
    val="${BASH_REMATCH[1]}"
  fi
  printf '%s' "$val"
}

ENV_HOST="${STUDIO_UI_HOST:-$(read_dotenv_var STUDIO_UI_HOST)}"
HOST="${ENV_HOST:-}"
ENV_PORT="${STUDIO_UI_PORT:-$(read_dotenv_var STUDIO_UI_PORT)}"
PORT="${ENV_PORT:-8740}"
ENV_OUT="${STUDIO_OUTPUT_DIR:-$(read_dotenv_var STUDIO_OUTPUT_DIR)}"
if [[ -n "$ENV_OUT" ]]; then
  [[ "$ENV_OUT" == /* ]] || ENV_OUT="$ROOT/$ENV_OUT"
  if [[ "$(basename "$ENV_OUT")" == "hex2077" ]]; then
    OUTPUT_DIR="$ENV_OUT"
  else
    OUTPUT_DIR="$ENV_OUT/hex2077"
  fi
else
  OUTPUT_DIR="$ROOT/output/hex2077"
fi
ENV_CACHE="${STUDIO_CACHE_DIR:-$(read_dotenv_var STUDIO_CACHE_DIR)}"
if [[ -n "$ENV_CACHE" ]]; then
  [[ "$ENV_CACHE" == /* ]] || ENV_CACHE="$ROOT/$ENV_CACHE"
  CACHE_DIR="$ENV_CACHE"
else
  CACHE_DIR="$ROOT/.cache"
fi

OPEN_BROWSER=0
FOLLOW_LOGS=0
WORKER_LOGS=0
INCLUDE_WORKER=0

RUN_DIR="$CACHE_DIR/run"
LOG_DIR="$CACHE_DIR/logs"
PID_FILE="$RUN_DIR/studio-ui.pid"
LOG_FILE="$LOG_DIR/studio-ui.log"

usage() {
  cat <<'EOF'
Usage: ./studio-ui.sh <command> [options]

Commands:
  start      后台启动本地新闻编辑室（自动健康检查）
  stop       优雅停止本地新闻编辑室（加 --all 同时停止后台任务 Worker）
  restart    重启本地新闻编辑室（加 --all 同时重启/释放常驻 Worker）
  status     查看编辑室与后台任务 Worker 的运行状态、PID、地址与日志路径
  logs       查看最近日志（-f 实时追踪，--worker 查看后台制作任务日志）
  open       在浏览器中打开编辑室（若未启动则自动先启动）
  doctor     检查运行环境、端口占用与服务健康状态

Options:
  --host <addr>          指定监听地址（默认: 127.0.0.1 或 $STUDIO_UI_HOST）
  -p, --port <port>      指定监听端口（默认: 8740 或 $STUDIO_UI_PORT）
  --output-dir <dir>     指定输出目录（默认: ./output/hex2077）
  --open                 启动或重启成功后自动在默认浏览器打开
  --all                  用于 stop / restart，同时停止后台常驻 Worker
  -f, --follow           用于 logs，持续追踪日志输出
  --worker               用于 logs，查看后台任务 Worker 日志
  -h, --help             显示帮助信息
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
  start|stop|restart|status|logs|open|doctor)
    ;;
  *)
    echo "未知命令: $CMD" >&2
    usage >&2
    exit 2
    ;;
esac

while [[ $# -gt 0 ]]; do
  case "$1" in
    --host)
      HOST="${2:?--host 缺少监听地址}"
      shift 2
      ;;
    -p|--port)
      PORT="${2:?--port 缺少端口号}"
      shift 2
      ;;
    --output-dir)
      OUTPUT_DIR="${2:?--output-dir 缺少路径}"
      shift 2
      ;;
    --open)
      OPEN_BROWSER=1
      shift
      ;;
    --all)
      INCLUDE_WORKER=1
      shift
      ;;
    -f|--follow)
      FOLLOW_LOGS=1
      shift
      ;;
    --worker)
      WORKER_LOGS=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "未知参数: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "$HOST" || "$HOST" == "0.0.0.0" || "$HOST" == "::" ]]; then
  URL="http://127.0.0.1:${PORT}"
else
  URL="http://${HOST}:${PORT}"
fi
WORKER_PID_FILE="$OUTPUT_DIR/.tasks/worker.pid"
WORKER_LOG_FILE="$OUTPUT_DIR/.tasks/worker.log"

is_pid_running() {
  local pid="$1"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

is_studio_pid() {
  local pid="$1"
  local cmdline
  cmdline="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  [[ "$cmdline" == *"studio_cli.py"* ]]
}

is_worker_pid() {
  local pid="$1"
  local cmdline
  cmdline="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  [[ "$cmdline" == *"pipeline_tasks.py"* ]]
}

read_pid() {
  local file="$1"
  if [[ -f "$file" ]]; then
    tr -d '[:space:]' < "$file"
  fi
}

find_port_studio_pids() {
  if ! command -v lsof >/dev/null 2>&1; then
    return 0
  fi
  local pids
  pids="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null || true)"
  for pid in $pids; do
    if is_studio_pid "$pid"; then
      echo "$pid"
    fi
  done
}

find_running_pid() {
  local pid
  pid="$(read_pid "$PID_FILE" || true)"
  if [[ -n "$pid" ]] && is_pid_running "$pid" && is_studio_pid "$pid"; then
    echo "$pid"
    return 0
  fi
  local port_pids
  port_pids="$(find_port_studio_pids || true)"
  if [[ -n "$port_pids" ]]; then
    echo "$port_pids" | head -n 1
    return 0
  fi
  return 1
}

find_worker_pids() {
  local seen=""
  local out_base
  out_base="$(dirname "$OUTPUT_DIR")"
  local pid_file
  for pid_file in "$WORKER_PID_FILE" "$out_base"/*/.tasks/worker.pid "$ROOT"/output/*/.tasks/worker.pid; do
    [[ -f "$pid_file" ]] || continue
    local pid
    pid="$(read_pid "$pid_file" || true)"
    if [[ -n "$pid" ]] && is_pid_running "$pid" && is_worker_pid "$pid"; then
      if [[ " $seen " != *" $pid "* ]]; then
        seen="$seen $pid"
        echo "${pid}:${pid_file}"
      fi
    fi
  done
}

check_health() {
  curl -fsS --max-time 2 "${URL}/api/library" >/dev/null 2>&1
}

open_url() {
  if command -v open >/dev/null 2>&1; then
    open "$URL"
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL"
  else
    echo "请在浏览器中手动打开: $URL"
  fi
}

LAUNCHED_PID=""

launch_ui() {
  local extra_args=(ui --port "$PORT" --output-dir "$OUTPUT_DIR")
  if [[ -n "$HOST" ]]; then
    extra_args+=(--host "$HOST")
  fi
  nohup "$ROOT/studio" "${extra_args[@]}" >>"$LOG_FILE" 2>&1 < /dev/null &
  LAUNCHED_PID="$!"
}

do_start() {
  mkdir -p "$RUN_DIR" "$LOG_DIR"

  local existing_pid
  if existing_pid="$(find_running_pid)"; then
    echo "News Video Studio 编辑室已在运行中 (PID: $existing_pid) -> $URL"
    if [[ "$OPEN_BROWSER" -eq 1 ]]; then
      open_url
    fi
    return 0
  fi

  if command -v lsof >/dev/null 2>&1; then
    local busy_pid
    busy_pid="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -n 1 || true)"
    if [[ -n "$busy_pid" ]]; then
      echo "错误: 端口 $PORT 已被其他进程占用 (PID: $busy_pid)。" >&2
      ps -p "$busy_pid" -o pid=,command= >&2 || true
      echo "请使用 --port <其他端口> 或先停止该进程。" >&2
      return 1
    fi
  fi

  rm -f "$PID_FILE"
  if [[ -f "$LOG_FILE" ]]; then
    local log_size
    log_size=$(stat -f%z "$LOG_FILE" 2>/dev/null || stat -c%s "$LOG_FILE" 2>/dev/null || echo 0)
    if [[ "$log_size" -ge 10485760 ]]; then
      rm -f "${LOG_FILE}.2"
      [[ -f "${LOG_FILE}.1" ]] && mv "${LOG_FILE}.1" "${LOG_FILE}.2"
      mv "$LOG_FILE" "${LOG_FILE}.1"
    fi
  fi
  printf "\n=== [%s] Starting News Video Studio UI on %s ===\n" "$(date '+%Y-%m-%d %H:%M:%S')" "$URL" >>"$LOG_FILE"

  launch_ui
  local pid="$LAUNCHED_PID"
  echo "$pid" >"$PID_FILE"

  local waited=0
  local max_wait=40 # 40 * 0.25s = 10s
  while [[ $waited -lt $max_wait ]]; do
    if ! is_pid_running "$pid"; then
      echo "错误: News Video Studio 编辑室启动失败，最近日志如下:" >&2
      tail -n 30 "$LOG_FILE" >&2 || true
      rm -f "$PID_FILE"
      return 1
    fi
    if check_health; then
      echo "News Video Studio 编辑室已启动 (PID: $pid)"
      echo "  访问地址: $URL"
      echo "  服务日志: $LOG_FILE"
      if [[ "$OPEN_BROWSER" -eq 1 ]]; then
        open_url
      fi
      return 0
    fi
    sleep 0.25
    waited=$((waited + 1))
  done

  echo "警告: 进程已启动 (PID: $pid)，但健康检查在 $URL 超时。" >&2
  echo "请执行 ./studio-ui.sh logs 查看详情。" >&2
  return 1
}

stop_pids() {
  local label="$1"
  shift
  local targets=("$@")
  for pid in "${targets[@]}"; do
    echo "正在停止 ${label} (PID: $pid)..."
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
      echo "进程未响应，强制结束 (PID: $pid)..."
      kill -KILL "$pid" 2>/dev/null || true
    fi
  done
}

do_stop() {
  local targets=()
  local pid_from_file
  pid_from_file="$(read_pid "$PID_FILE" || true)"
  if [[ -n "$pid_from_file" ]] && is_pid_running "$pid_from_file" && is_studio_pid "$pid_from_file"; then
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
  done < <(find_port_studio_pids)

  if [[ ${#targets[@]} -eq 0 ]]; then
    rm -f "$PID_FILE"
    echo "News Video Studio 编辑室未在运行。"
  else
    stop_pids "News Video Studio 编辑室" "${targets[@]}"
    rm -f "$PID_FILE"
    echo "News Video Studio 编辑室已停止。"
  fi

  local worker_entries=()
  local entry
  while IFS= read -r entry; do
    [[ -n "$entry" ]] && worker_entries+=("$entry")
  done < <(find_worker_pids)

  if [[ ${#worker_entries[@]} -gt 0 ]]; then
    if [[ "$INCLUDE_WORKER" -eq 1 ]]; then
      local w_pids=()
      for entry in "${worker_entries[@]}"; do
        w_pids+=("${entry%%:*}")
      done
      stop_pids "后台任务 Worker" "${w_pids[@]}"
      for entry in "${worker_entries[@]}"; do
        rm -f "${entry#*:}"
      done
      echo "后台任务 Worker 已停止。"
    else
      echo "提示: 仍有后台任务 Worker 运行中。如需一并停止，请执行 ./studio-ui.sh stop --all"
    fi
  fi
}

do_status() {
  local pid
  local running=0
  if pid="$(find_running_pid)"; then
    running=1
    local health="starting/unhealthy"
    if check_health; then
      health="healthy"
    fi
    echo "News Video Studio 编辑室: RUNNING ($health)"
    echo "  PID:      $pid"
    echo "  访问地址: $URL"
    echo "  服务日志: $LOG_FILE"
  else
    echo "News Video Studio 编辑室: STOPPED"
  fi

  local worker_entries=()
  local entry
  while IFS= read -r entry; do
    [[ -n "$entry" ]] && worker_entries+=("$entry")
  done < <(find_worker_pids)

  if [[ ${#worker_entries[@]} -gt 0 ]]; then
    for entry in "${worker_entries[@]}"; do
      local w_pid="${entry%%:*}"
      local w_file="${entry#*:}"
      local w_log="${w_file%.pid}.log"
      echo "后台任务 Worker: RUNNING (PID: $w_pid)"
      echo "  任务日志: $w_log"
    done
  else
    echo "后台任务 Worker: IDLE / STOPPED"
  fi

  [[ "$running" -eq 1 ]]
}

do_logs() {
  local target="$LOG_FILE"
  if [[ "$WORKER_LOGS" -eq 1 ]]; then
    target="$WORKER_LOG_FILE"
  fi
  if [[ ! -f "$target" ]]; then
    echo "暂无日志文件: $target"
    return 0
  fi
  if [[ "$FOLLOW_LOGS" -eq 1 ]]; then
    tail -n 60 -f "$target"
  else
    tail -n 80 "$target"
  fi
}

do_open() {
  if ! find_running_pid >/dev/null; then
    OPEN_BROWSER=1
    do_start
  else
    open_url
  fi
}

do_doctor() {
  echo "=== News Video Studio 环境自检 ==="
  echo "项目目录: $ROOT"
  echo "输出目录: $OUTPUT_DIR"
  if [[ -f "$ROOT/.env" ]]; then
    echo "[OK] .env 配置文件存在"
  else
    echo "[WARN] 缺少 .env（可从 .env.example 复制）"
  fi
  if [[ -x "$ROOT/.tools/playwright-cli/node_modules/.bin/playwright-cli" ]]; then
    echo "[OK] 隔离版 Playwright CLI 已安装"
  else
    echo "[WARN] 未检测到项目内 Playwright CLI"
  fi
  if [[ -d "/Applications/Google Chrome.app" ]] || command -v google-chrome >/dev/null 2>&1 || command -v chromium >/dev/null 2>&1 || command -v chromium-browser >/dev/null 2>&1; then
    echo "[OK] Chrome / Chromium 可用"
  else
    echo "[WARN] 未检测到 Google Chrome / Chromium"
  fi
  do_status || true
  if check_health; then
    echo "=== 在线依赖状态 (/api/environment) ==="
    local ovd="${OPENVIVIDDUB_DIR:-$(dirname "$ROOT")/OpenVividDub}"
    local py="${STUDIO_PYTHON:-}"
    if [[ -z "$py" ]]; then
      if [[ -x "$ROOT/.venv/bin/python" ]]; then
        py="$ROOT/.venv/bin/python"
      else
        py="$ovd/.venv/bin/python"
      fi
    fi
    if [[ -x "$py" ]]; then
      curl -fsS --max-time 3 "${URL}/api/environment" | "$py" -c "
import sys, json
for r in json.load(sys.stdin):
    tag = 'OK' if r['ready'] else ('OPT' if r.get('optional') else 'MISSING')
    print(f'  [{tag}] {r[\"label\"]}')
"
    fi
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
  open)
    do_open
    ;;
  doctor)
    do_doctor
    ;;
esac
