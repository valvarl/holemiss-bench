#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
BACKEND=${BACKEND:-mock}
OUT=${OUT:-runs/exp1}
exec python3 -m holemiss_bench run \
  --config experiments/exp1-slo-campaign/config.yaml \
  --backend "$BACKEND" --out "$OUT" "$@"
