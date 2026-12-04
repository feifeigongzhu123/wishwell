#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/backend"

PORT="${PORT:-8000}"
mkdir -p ../data

if ! python3 -c "import fastapi, uvicorn, cryptography" >/dev/null 2>&1; then
  echo "Installing dependencies..."
  python3 -m pip install -r ../requirements.txt
fi

echo
echo "  WishWell"
echo "  Frontend: http://127.0.0.1:${PORT}/"
echo "  Admin:    http://127.0.0.1:${PORT}/admin"
echo "  Admin token file: ../data/admin-token.txt"
echo "  Press Ctrl+C to stop."
echo
exec python3 -m uvicorn app:app --host 127.0.0.1 --port "${PORT}"
