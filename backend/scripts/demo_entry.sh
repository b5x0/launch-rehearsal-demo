#!/bin/sh
# Start the Vertex proxy (127.0.0.1:8787, inside the container) and then the Flask backend.
set -e
cd /app/backend
uv run --no-sync python scripts/vertex_proxy.py &
for i in $(seq 1 40); do
  python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8787/health')" 2>/dev/null && break
  sleep 0.25
done
exec uv run --no-sync python run.py
