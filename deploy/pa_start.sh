#!/usr/bin/env bash
# WishWell - PythonAnywhere ASGI 启动脚本
# 由 pa website create/reload 调用，DOMAIN_SOCKET 由 PythonAnywhere 注入。
set -euo pipefail

export WISHWELL_DATA="${WISHWELL_DATA:-$HOME/wishwell-data}"
export WISHWELL_DB="${WISHWELL_DB:-$WISHWELL_DATA/wishwell.db}"
export WISHWELL_ORIGINS="${WISHWELL_ORIGINS:-*}"

cd "$HOME/wishwell/backend"

exec "$HOME/wishwell-venv/bin/uvicorn" app:app \
  --uds "${DOMAIN_SOCKET:?DOMAIN_SOCKET is not set}" \
  --proxy-headers \
  --forwarded-allow-ips='*'
