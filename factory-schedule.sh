#!/usr/bin/env bash
# Manage a daily macOS launchd job to prepare (or produce) today's Hex2077 AI news edition.
# All logs, caches, and outputs stay inside the project directory.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHANNEL="ai"
HOUR=9
MINUTE=30
MODE="prepare" # prepare | daily

usage() {
  cat <<'EOF'
Usage: ./factory-schedule.sh <command> [options]

Commands:
  install     Install and load the daily macOS launchd job
  uninstall   Unload and remove the daily macOS launchd job
  status      Check whether the daily job is installed and loaded
  run-now     Trigger the scheduled job once immediately

Options:
  --channel <id>    Channel ID: ai (default) | hardtech | dev | auto
  --hour <0-23>     Hour to run daily in local time (default: 9)
  --minute <0-59>   Minute to run daily (default: 30)
  --mode <mode>     prepare (draft + screenshots only, default) | daily (Bilibili, YouTube and Douyin MP4s)
  -h, --help        Show this help message
EOF
}

if [[ $# -lt 1 ]]; then
  usage
  exit 1
fi

CMD="$1"
shift

while [[ $# -gt 0 ]]; do
  case "$1" in
    --channel)
      CHANNEL="${2:?Missing value for --channel}"
      shift 2
      ;;
    --hour)
      HOUR="${2:?Missing value for --hour}"
      shift 2
      ;;
    --minute)
      MINUTE="${2:?Missing value for --minute}"
      shift 2
      ;;
    --mode)
      MODE="${2:?Missing value for --mode}"
      shift 2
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

case "$CHANNEL" in
  ai)
    LABEL="com.openaivideofactory.daily"
    LOG_FILE="$ROOT/.cache/logs/schedule.log"
    ;;
  hardtech|dev|auto)
    LABEL="com.openaivideofactory.daily.${CHANNEL}"
    LOG_FILE="$ROOT/.cache/logs/schedule-${CHANNEL}.log"
    ;;
  *)
    echo "Invalid --channel: $CHANNEL (use ai, hardtech, dev, or auto)" >&2
    exit 2
    ;;
esac
PLIST="$HOME/Library/LaunchAgents/${LABEL}.plist"

case "$CMD" in
  install)
    mkdir -p "$(dirname "$PLIST")" "$ROOT/.cache/logs"
    if [[ "$CHANNEL" == "ai" ]]; then
      if [[ "$MODE" == "prepare" ]]; then
        ARGS_XML="    <string>$ROOT/factory</string>
    <string>hex</string>
    <string>--prepare</string>"
      elif [[ "$MODE" == "daily" ]]; then
        ARGS_XML="    <string>$ROOT/factory</string>
    <string>hex</string>"
      else
        echo "Invalid --mode: $MODE (use prepare or daily)" >&2
        exit 2
      fi
    else
      if [[ "$MODE" == "prepare" ]]; then
        ARGS_XML="    <string>$ROOT/factory</string>
    <string>edition</string>
    <string>--channel</string>
    <string>${CHANNEL}</string>
    <string>--prepare</string>"
      elif [[ "$MODE" == "daily" ]]; then
        ARGS_XML="    <string>$ROOT/factory</string>
    <string>edition</string>
    <string>--channel</string>
    <string>${CHANNEL}</string>"
      else
        echo "Invalid --mode: $MODE (use prepare or daily)" >&2
        exit 2
      fi
    fi
    cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
${ARGS_XML}
  </array>
  <key>WorkingDirectory</key>
  <string>${ROOT}</string>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key>
    <integer>${HOUR}</integer>
    <key>Minute</key>
    <integer>${MINUTE}</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>${LOG_FILE}</string>
  <key>StandardErrorPath</key>
  <string>${LOG_FILE}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/opt/node@22/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
</dict>
</plist>
EOF
    launchctl unload "$PLIST" 2>/dev/null || true
    launchctl load "$PLIST"
    printf "Installed daily schedule (%02d:%02d, mode=%s)\n" "$HOUR" "$MINUTE" "$MODE"
    echo "  Plist: $PLIST"
    echo "  Logs:  $LOG_FILE"
    ;;
  uninstall)
    launchctl unload "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Uninstalled daily schedule ($LABEL)."
    ;;
  status)
    if [[ -f "$PLIST" ]]; then
      echo "Schedule plist installed: $PLIST"
      launchctl list | grep "$LABEL" || echo "  (not currently loaded)"
    else
      echo "Daily schedule is not installed."
    fi
    ;;
  run-now)
    mkdir -p "$ROOT/.cache/logs"
    if [[ "$CHANNEL" == "ai" ]]; then
      if [[ "$MODE" == "prepare" ]]; then
        "$ROOT/factory" hex --prepare
      else
        "$ROOT/factory" hex
      fi
    else
      if [[ "$MODE" == "prepare" ]]; then
        "$ROOT/factory" edition --channel "$CHANNEL" --prepare
      else
        "$ROOT/factory" edition --channel "$CHANNEL"
      fi
    fi
    ;;
  *)
    echo "Unknown command: $CMD" >&2
    usage >&2
    exit 2
    ;;
esac
