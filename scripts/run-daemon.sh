#!/usr/bin/env bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT/backend"
AUTH_ENV="${MV_STUDIO_AUTH_ENV:-$HOME/.config/mv-studio/auth.env}"

if [[ -f "$AUTH_ENV" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$AUTH_ENV"
  set +a
fi

"$BACKEND_DIR/.venv/bin/mvstudio" init

exec "$BACKEND_DIR/.venv/bin/uvicorn" mv_studio.api.app:app \
  --host 127.0.0.1 \
  --port 8765 \
  --proxy-headers \
  --forwarded-allow-ips="127.0.0.1"
