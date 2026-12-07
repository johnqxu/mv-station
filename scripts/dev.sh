#!/usr/bin/env bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT/backend"
FRONTEND_DIR="$ROOT/frontend"

if [[ ! -d "$BACKEND_DIR/.venv" ]]; then
  echo "未找到后端虚拟环境，正在使用 python3.12 创建..."
  /opt/homebrew/bin/python3.12 -m venv "$BACKEND_DIR/.venv"
  "$BACKEND_DIR/.venv/bin/pip" install -e "$BACKEND_DIR[dev]"
fi

if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
  echo "未找到前端依赖，正在运行 pnpm install..."
  (cd "$FRONTEND_DIR" && pnpm install)
fi

"$BACKEND_DIR/.venv/bin/mvstudio" init

cleanup() {
  echo ""
  echo "正在停止 MV 导演台前后端服务..."
  kill "${BACKEND_PID:-}" "${FRONTEND_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "启动后端 API: http://127.0.0.1:8765 (局域网 0.0.0.0:8765)"
(cd "$BACKEND_DIR" && .venv/bin/uvicorn mv_studio.api.app:app --host 0.0.0.0 --port 8765 --reload) &
BACKEND_PID=$!

echo "启动前端导演台: http://127.0.0.1:5173 (局域网 0.0.0.0:5173)"
(cd "$FRONTEND_DIR" && pnpm dev --host 0.0.0.0 --port 5173) &
FRONTEND_PID=$!

wait
