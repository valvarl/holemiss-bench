#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
BACKEND=${BACKEND:-mock}
OUT=${OUT:-runs/exp3}
exec python3 -m holemiss_bench run \
  --config experiments/exp3-break-even/config.yaml \
  --backend "$BACKEND" --out "$OUT" --matrix break_even "$@"
