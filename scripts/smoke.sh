#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

python3 - <<'PY' | kubectl exec -i \
  -n integration \
  deployment/integration-aggregator \
  -- python -c "$(cat scripts/smoke.py)"
import json
from pathlib import Path

print(json.dumps({
    "client_secret": Path(
        ".local/dex-client-secret"
    ).read_text().strip(),
    "password": Path(
        ".local/dex-password"
    ).read_text().strip()
}))
PY
