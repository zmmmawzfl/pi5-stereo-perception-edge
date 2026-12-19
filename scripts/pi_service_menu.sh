#!/usr/bin/env bash
# Edge/Pi 交互式服务控制台：启动/停止/重启/状态/日志。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
RUN_DIR="${RUN_DIR:-/tmp/pi_service}"
PIDFILE="$RUN_DIR/pi_service.pid"
LOG="${LOG:-/tmp/pi_service.log}"
CONFIG="${CONFIG:-configs/pi_stream640_live.yaml}"

pause() { printf '\n按回车返回菜单...'; read -r _ || true; }

status_line() {
  if [ -f "$PIDFILE" ]; then
    local pid
    pid="$(cat "$PIDFILE" 2>/dev/null || true)"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      printf '  Pi 服务: RUNNING pid=%s\n' "$pid"
      return
    fi
  fi
  printf '  Pi 服务: STOPPED\n'
}

show_status() {
  status_line
  printf '  配置: %s\n' "$CONFIG"
  printf '  日志: %s\n' "$LOG"
  printf '  推流端口: 5555 (frames) / 5556 (timestamps)\n'
  if command -v ss >/dev/null 2>&1; then
    ss -ltn 2>/dev/null | grep -E ':(5555|5556) ' || true
  fi
}

show_log() {
  if [ -f "$LOG" ]; then tail -n 30 "$LOG"; else printf '还没有日志: %s\n' "$LOG"; fi
}

while true; do
  clear 2>/dev/null || true
  printf '==============================================\n'
  printf '   Stereo Perception / Pi 采集推流控制台\n'
  printf '==============================================\n'
  printf '仓库: %s\n\n' "$ROOT"
  status_line
  printf '\n'
  printf '  1) 启动 Pi 服务\n'
  printf '  2) 停止 Pi 服务\n'
  printf '  3) 重启 Pi 服务\n'
  printf '  4) 查看运行状态\n'
  printf '  5) 查看最近 30 行日志\n'
  printf '  6) 显示配置说明\n'
  printf '  q) 退出菜单（后台服务保持运行）\n\n'
  printf '请选择: '
  read -r choice || exit 0
  case "$choice" in
    1)
      if bash "$ROOT/scripts/start_service.sh"; then printf '\n已启动。\n'; else printf '\n启动失败，请查看日志。\n'; fi
      pause
      ;;
    2)
      bash "$ROOT/scripts/stop_service.sh"
      pause
      ;;
    3)
      bash "$ROOT/scripts/stop_service.sh"
      if bash "$ROOT/scripts/start_service.sh"; then printf '\n已重启。\n'; else printf '\n重启失败，请查看日志。\n'; fi
      pause
      ;;
    4)
      show_status
      pause
      ;;
    5)
      show_log
      pause
      ;;
    6)
      printf '\n脚本: %s/scripts/{start,stop}_service.sh\n' "$ROOT"
      printf '可覆盖环境变量: CONFIG PY LOG RUN_DIR NICE_LEVEL\n'
      printf '默认 PY: .venv/bin/python\n默认 CONFIG: %s\n' "$CONFIG"
      printf 'Mac 端演示：运行 Host 仓库的 tools/nav2_demo_menu.sh\n'
      pause
      ;;
    q|Q)
      exit 0
      ;;
    *)
      printf '无效选择，请输入 1-6 或 q。\n'
      pause
      ;;
  esac
done