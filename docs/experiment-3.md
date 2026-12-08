# Experiment 3 — break-even and corner cases

## Question

When does recompute become competitive with selective repair? The relevant variable is
not total context alone, but the distance from the earliest missing block to the end of
the cached prefix.

## Design

One 128-token hole at tail distances `128, 256, 512, 1024, 2048, 4096, 8192` tokens
from the end of the prefix, for 32K / 64K / 128K roots, Moderate load, R and HR, five
measured windows. Defaults: 3 contexts × 7 distances × 2 arms × 5 windows = 210 measured
windows.

`ratio = recompute_ttft / repair_ttft`; `ratio <= 1` is the break-even line. The
analysis reports per-context/distances medians and whether repair still wins.

## Commands

```bash
holemiss-bench plan exp3 --config experiments/exp3-break-even/config.yaml
holemiss-bench run exp3 --config experiments/exp3-break-even/config.yaml \
  --backend mock --matrix break_even --limit 4 --out runs/exp3-smoke
holemiss-bench analyze runs/exp3-smoke
```

For a real run, use the same model/runtime as Experiment 1 and `--backend asyncllm`.
Experiment 3 is lower priority than Experiment 1; do not invent a hard-coded recovery
threshold from a preliminary result.
