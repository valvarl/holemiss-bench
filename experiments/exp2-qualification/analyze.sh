#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=${1:-"$ROOT/runs/exp2"}
python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps(d,indent=2))" "$OUT/qualification.json"
