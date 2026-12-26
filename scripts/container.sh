#!/usr/bin/env bash
# Runs the API and the interface together; if either stops, the container stops and is restarted.
set -u
cd /app/backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8100 &
cd /app/frontend && BACKEND_ORIGIN=http://127.0.0.1:8100 node node_modules/next/dist/bin/next start -H 0.0.0.0 -p 3100 &
trap 'kill $(jobs -p) 2>/dev/null' TERM INT
wait -n
status=$?
kill $(jobs -p) 2>/dev/null
exit "$status"
