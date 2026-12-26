#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

LOG=$(mktemp)

kubectl port-forward \
  --address 127.0.0.1 \
  -n integration \
  svc/integration-aggregator \
  18000:8000 > "$LOG" 2>&1 &

PID=$!

cleanup() {
    kill "$PID" 2>/dev/null || true
    rm -f "$LOG"
}

trap cleanup EXIT

READY=0

for i in $(seq 1 30); do
    if ! kill -0 "$PID" 2>/dev/null; then
        cat "$LOG"
        exit 1
    fi

    if grep -q "Forwarding from 127.0.0.1:18000" "$LOG" &&
       curl -fsS http://127.0.0.1:18000/healthz >/dev/null
    then
        READY=1
        break
    fi

    sleep 1
done

if [ "$READY" -ne 1 ]; then
    echo "Port forwarding failed"
    exit 1
fi

python3 perf/load_test.py
