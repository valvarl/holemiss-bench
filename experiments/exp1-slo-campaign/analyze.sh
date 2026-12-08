#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=${1:-"$ROOT/runs/exp1"}
exec python3 -m holemiss_bench analyze "$OUT"
