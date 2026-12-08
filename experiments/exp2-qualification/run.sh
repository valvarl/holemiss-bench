#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
BACKEND=${BACKEND:-mock}
OUT=${OUT:-runs/exp2}
exec python3 -m holemiss_bench qualify \
  --config experiments/exp2-qualification/config.yaml \
  --backend "$BACKEND" --out "$OUT" "$@"
