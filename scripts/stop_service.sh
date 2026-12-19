#!/usr/bin/env bash
# 停止 Pi 采集/推流服务（优先按 PID 文件，兜底按进程名）。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_DIR="${RUN_DIR:-/tmp/pi_service}"
PIDFILE="$RUN_DIR/pi_service.pid"

pids=""
if [ -f "$PIDFILE" ]; then
  pid="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then pids="$pids $pid"; fi
fi
pat="$(ps -axo pid=,command= | awk '/python.*-m pi[.]service/ {print $1}' || true)"
if [ -n "$pat" ]; then pids="$pids $pat"; fi
pids="$(echo $pids)"
if [ -z "$pids" ]; then
  echo "没有运行中的 Pi 服务"
  rm -f "$PIDFILE" 2>/dev/null || true
  exit 0
fi
for pid in $pids; do kill -TERM "$pid" 2>/dev/null || true; done
sleep 1
for pid in $pids; do kill -KILL "$pid" 2>/dev/null || true; done
rm -f "$PIDFILE" 2>/dev/null || true
echo "已停止 Pi 服务"