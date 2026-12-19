#!/usr/bin/env bash
# 后台启动 Pi 采集/配对/推流服务（默认 30 fps、ISP 640）。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

CONFIG="${CONFIG:-configs/pi_stream640_live.yaml}"
PY="${PY:-.venv/bin/python}"
RUN_DIR="${RUN_DIR:-/tmp/pi_service}"
LOG="${LOG:-/tmp/pi_service.log}"
PIDFILE="$RUN_DIR/pi_service.pid"
NICE_LEVEL="${NICE_LEVEL:-10}"

if [ ! -x "$PY" ]; then echo "找不到可执行 Python: $PY" >&2; exit 2; fi
if [ ! -f "$CONFIG" ]; then echo "找不到配置 $CONFIG" >&2; exit 2; fi
mkdir -p "$RUN_DIR"
if [ -f "$PIDFILE" ]; then
  pid="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    echo "Pi 服务已在运行（pid=$pid）；先运行 scripts/stop_service.sh" >&2
    exit 1
  fi
fi
if ! nice -n "$NICE_LEVEL" true >/dev/null 2>&1; then
  echo "[start] 无法使用 nice -n $NICE_LEVEL，改为默认优先级" >&2
  NICE_LEVEL=0
fi
nohup nice -n "$NICE_LEVEL" "$PY" -m pi.service --config "$CONFIG" >"$LOG" 2>&1 &
pid=$!
echo "$pid" >"$PIDFILE"
sleep 1
if ! kill -0 "$pid" 2>/dev/null; then
  echo "Pi 服务启动失败，日志末尾：" >&2
  tail -n 20 "$LOG" >&2 || true
  rm -f "$PIDFILE"
  exit 1
fi
echo "[start] pi.service pid=$pid config=$CONFIG"
echo "Log : $LOG"
echo "Stop: $ROOT/scripts/stop_service.sh"