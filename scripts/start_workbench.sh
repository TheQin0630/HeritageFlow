#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${PORT:-8000}"

cd "$ROOT_DIR"

if [[ "${1:-}" == "--dev" ]]; then
  echo "=== [DEV MODE] 启动后端 API (127.0.0.1:${PORT}) + Vite 前端热更新 (127.0.0.1:5173) ==="
  python3 -m src.api.server --host 127.0.0.1 --port "${PORT}" &
  API_PID=$!
  trap 'kill "$API_PID" 2>/dev/null || true' EXIT
  cd "$ROOT_DIR/web"
  [[ -d node_modules ]] || npm install
  npm run dev
else
  if [[ ! -d "$ROOT_DIR/web/dist" ]]; then
    echo "=== 首次运行，正在构建前端静态产物 (web/dist) ==="
    cd "$ROOT_DIR/web"
    [[ -d node_modules ]] || npm install
    npm run build
    cd "$ROOT_DIR"
  fi
  echo "=== 启动 HeritageFlow 科研工作台：http://127.0.0.1:${PORT} ==="
  python3 -m src.api.server --host 127.0.0.1 --port "${PORT}"
fi
