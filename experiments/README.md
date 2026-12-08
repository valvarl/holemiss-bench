# Experiments

| Directory | Protocol | Default run |
| --- | --- | --- |
| `exp1-slo-campaign` | Serving impact: TTFT, joint SLO, goodput, healthy overhead | 88 cells / 440 windows |
| `exp2-qualification` | Correctness/evidence: clean read, retained missing span, ambiguous fallback, disjoint spans | 4 scenarios × 500 requests |
| `exp3-break-even` | Tail-distance break-even for one 128-token hole | 3 contexts × 7 distances × 2 arms × 5 windows |

All commands assume the repository root and an installed package:

```bash
pip install -e ".[dev]"
```

Each experiment directory has `config.yaml`, `run.sh` and `analyze.sh`. The
`config.yaml` defaults are the closest match to the collected campaign; pass
`--backend mock` for a CPU-only pipeline smoke.
