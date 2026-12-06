#!/bin/sh
# (Re)create the local backend container: Flask on 127.0.0.1:5001 + Vertex proxy inside the container.
# Source folders are mounted so code edits need only a container restart, not a rebuild.
set -e
cd "$(dirname "$0")/.."
B="$PWD/backend"
mkdir -p "$B/uploads" "$B/logs" "$B/runs" "$B/.hf-cache"
docker rm -f -v lr-backend >/dev/null 2>&1 || true
docker run -d --name lr-backend --env-file .env \
  -v "$B/app:/app/backend/app" -v "$B/scripts:/app/backend/scripts" -v "$B/tests:/app/backend/tests" \
  -v "$B/logs:/app/backend/logs" -v "$B/uploads:/app/backend/uploads" -v "$B/runs:/app/backend/runs" \
  -v "$B/.hf-cache:/root/.cache/huggingface" \
  -p 127.0.0.1:5001:5001 lr-demo:dev sh scripts/demo_entry.sh >/dev/null
for i in $(seq 1 60); do curl -s -o /dev/null localhost:5001/api/validation/trust && break; sleep 1; done
echo "backend up on http://127.0.0.1:5001"
